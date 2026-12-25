"""The FastAPI app. Run it with:  uvicorn app.main:app"""
from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_session
from app.errors import AppError, add_error_handlers
from app.routes_auth import router as auth_router
from app.routes_cart import router as cart_router
from app.routes_orders import router as orders_router
from app.routes_restaurants import router as restaurants_router

app = FastAPI(title="Twiggy Genie")
add_error_handlers(app)
app.include_router(auth_router)
app.include_router(restaurants_router)
app.include_router(cart_router)
app.include_router(orders_router)


@app.get("/health")
def health(session: Session = Depends(get_session)):
    try:
        session.execute(text("SELECT 1"))  # a real database round trip
    except Exception:
        raise AppError("UNAVAILABLE", "Database is not reachable")
    return {"status": "ok"}
