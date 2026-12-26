"""Making a profile stricter from chat or from an AI client. It can never make it looser.

Allergens are only added. The diet only moves towards stricter: nonveg -> eggetarian -> veg -> jain.
Removing or loosening is possible only on the profile (PUT /api/me).
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import AppError
from app.models import User
from app.rules import NOT_ALLERGENS, normalise_allergens

DIETS = ["nonveg", "eggetarian", "veg", "jain"]  # loosest first
MAX_ALLERGENS = 20


def _meaning(words: list[str]) -> set[str]:
    """What a list of words really blocks: "groundnut" and "peanut" are the same thing."""
    known, unverifiable = normalise_allergens(words)
    return set(known) | set(unverifiable)


def add_dietary_limits(session: Session, user: User, allergens: list | None = None, diet: str | None = None) -> dict:
    allergens = allergens or []
    if diet is not None and diet not in DIETS:
        raise AppError("INVALID_INPUT", f"diet must be one of: {', '.join(DIETS)}")
    cleaned = []
    for word in allergens:
        word = word.strip().lower() if isinstance(word, str) else ""
        if not word or len(word) > 40 or "\x00" in word:
            raise AppError("INVALID_INPUT", "allergens: each one must be 1 to 40 characters of text")
        cleaned.append(word)

    # Lock the user's row, so two requests at once cannot overwrite each other's additions.
    row = session.scalar(select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True))
    saved, added, ignored = list(row.allergens or []), [], []
    for word in cleaned:
        if word in NOT_ALLERGENS:
            ignored.append(word)
        elif not _meaning([word]) <= _meaning(saved):
            saved.append(word)
            added.append(word)
    if len(saved) > MAX_ALLERGENS:
        session.rollback()
        raise AppError("INVALID_INPUT", f"allergens: at most {MAX_ALLERGENS}")

    diet_changed = diet is not None and DIETS.index(diet) > DIETS.index(row.diet)
    if diet_changed:
        row.diet = diet
    if added:
        row.allergens = saved  # a new list, so the database notices the change
    result = {
        "diet": row.diet, "allergens": list(row.allergens or []),
        "added_allergens": added, "diet_changed": diet_changed, "ignored": ignored,
    }
    session.commit()
    return result
