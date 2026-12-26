"""Sign up, log in, profile and the test-token endpoint. All under /api."""
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import DUMMY_HASH, check_password, create_token, current_user, hash_password
from app.cities import city_centre, find_city, list_cities
from app.db import get_session
from app.errors import AppError
from app.eta import haversine_km
from app.models import User
from app.rate_limit import RateLimiter
from app.text_checks import SafeText

router = APIRouter(prefix="/api")

# Eval-token calls: 300 per hour per IP.
eval_limiter = RateLimiter(limit=300, window_seconds=3600)
# Failed logins: 10 in 15 minutes for one email, and 10 for one IP.
login_limiter = RateLimiter(limit=10, window_seconds=900)

MAX_KM_FROM_CENTRE = 40

Diet = Literal["veg", "eggetarian", "jain", "nonveg"]
Budget = Annotated[int, Field(gt=0, le=1_000_000)]


def _clean_email(value: str) -> str:
    value = value.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value) or len(value) > 254:
        raise ValueError("not a valid email address")
    return value


def _clean_allergens(values: list[str]) -> list[str]:
    """Lower-case, trim, remove repeats. Unknown names such as 'fish' are kept on purpose."""
    if len(values) > 20:
        raise ValueError("at most 20 allergens")
    cleaned: list[str] = []
    for value in values:
        value = value.strip().lower()
        if not value or len(value) > 40:
            raise ValueError("each allergen must be 1 to 40 characters")
        if value not in cleaned:
            cleaned.append(value)
    return cleaned


Email = Annotated[SafeText, AfterValidator(_clean_email)]
Allergens = Annotated[list[SafeText], AfterValidator(_clean_allergens)]


class SignupBody(BaseModel):
    email: Email
    password: SafeText = Field(min_length=8, max_length=72)


class LoginBody(BaseModel):
    email: SafeText = Field(max_length=254)
    password: SafeText = Field(max_length=200)


class ProfileUpdate(BaseModel):
    """Every field is optional. Only the fields that are sent are changed."""
    address: SafeText | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=60)
    diet: Diet | None = None
    allergens: Allergens | None = None
    budget: Budget | None = None
    lat: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    lng: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)


class EvalProfile(BaseModel):
    diet: Diet
    city: str = Field(max_length=60)
    allergens: Allergens = []
    budget: Budget | None = None


def _profile(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "address": user.address,
        "city": user.city,
        "diet": user.diet,
        "allergens": user.allergens,
        "budget": user.budget,
        "lat": user.lat,
        "lng": user.lng,
    }


def _known_city(session: Session, name: str) -> str:
    city = find_city(session, name)
    if city is None:
        raise AppError("INVALID_INPUT", f"city: we do not deliver there. Cities: {', '.join(list_cities(session))}")
    return city


def _caller_ip(request: Request) -> str:
    """Behind Render's proxy the caller is the first address in X-Forwarded-For.
    A caller can fake that header, so never rely on the IP alone for security."""
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[0].strip() or (request.client.host if request.client else "unknown")


@router.post("/auth/signup", status_code=201)
def signup(body: SignupBody, session: Session = Depends(get_session)):
    if session.scalar(select(User.id).where(User.email == body.email)):
        raise AppError("EMAIL_TAKEN", "An account with this email already exists")
    user = User(email=body.email, password_hash=hash_password(body.password))
    session.add(user)
    try:
        session.commit()
    except IntegrityError:  # two signups with the same email at the same moment
        session.rollback()
        raise AppError("EMAIL_TAKEN", "An account with this email already exists")
    return {"token": create_token(session, user.id)}


@router.post("/auth/login")
def login(body: LoginBody, request: Request, session: Session = Depends(get_session)):
    email = body.email.strip().lower()
    keys = (f"email:{email}", f"ip:{_caller_ip(request)}")
    # The try is counted BEFORE the password check (so parallel tries cannot slip past),
    # and taken back if it succeeds.
    if not login_limiter.allow(*keys):
        raise AppError("RATE_LIMITED", "Too many failed logins. Try again in 15 minutes")
    user = session.scalar(select(User).where(User.email == email))
    # Always run one bcrypt check, so a wrong email and a wrong password look the same.
    password_ok = check_password(body.password, user.password_hash if user and user.password_hash else DUMMY_HASH)
    if user is None or not password_ok:
        raise AppError("UNAUTHORIZED", "Wrong email or password")
    login_limiter.forget(*keys)
    return {"token": create_token(session, user.id)}


@router.get("/me")
def get_me(user: User = Depends(current_user)):
    return _profile(user)


@router.put("/me")
def update_me(body: ProfileUpdate, user: User = Depends(current_user), session: Session = Depends(get_session)):
    sent = body.model_fields_set
    for name in ("city", "diet", "allergens"):
        if name in sent and getattr(body, name) is None:
            raise AppError("INVALID_INPUT", f"{name}: cannot be empty")
    if ("lat" in sent) != ("lng" in sent) or ("lat" in sent and (body.lat is None or body.lng is None)):
        raise AppError("INVALID_INPUT", "lat and lng: send both, or neither")
    if "address" in sent:
        user.address = (body.address or "").strip() or None
    if "city" in sent:
        city = _known_city(session, body.city)
        if city != user.city:
            if user.city is not None and "address" not in sent:
                user.address = None  # the old address is in the old city
            user.city = city
            user.lat, user.lng = city_centre(session, city)
    if "lat" in sent:
        if user.city is None:
            raise AppError("INVALID_INPUT", "city: choose your city before sending a location")
        if haversine_km(body.lat, body.lng, *city_centre(session, user.city)) > MAX_KM_FROM_CENTRE:
            raise AppError("INVALID_INPUT", f"lat and lng: must be within {MAX_KM_FROM_CENTRE} km of {user.city}")
        user.lat, user.lng = body.lat, body.lng
    if "diet" in sent:
        user.diet = body.diet
    if "allergens" in sent:
        user.allergens = body.allergens
    if "budget" in sent:
        user.budget = body.budget
    session.commit()
    return _profile(user)


@router.post("/eval/token")
def eval_token(body: EvalProfile, request: Request, session: Session = Depends(get_session)):
    if not eval_limiter.allow(_caller_ip(request)):
        raise AppError("RATE_LIMITED", "Too many test tokens from this address. Try again later")
    city = _known_city(session, body.city)
    lat, lng = city_centre(session, city)
    user = User(
        diet=body.diet,
        allergens=body.allergens,
        city=city,
        budget=body.budget,
        address=f"Twiggy test address, {city}",
        lat=lat,
        lng=lng,
    )
    session.add(user)
    session.commit()
    return {"token": create_token(session, user.id)}
