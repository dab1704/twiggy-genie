"""The one food-safety check. Search, menu, cart, preview and place order all call check_dish.

The AI never decides what is safe. This file decides, using only the dataset's own fields.
"""
from app.rules import DATA_ALLERGENS, normalise_allergens

NO_DATA_WARNING = "we have no allergen data for this"


def _diet_problem(diet: str, dish) -> str | None:
    """Return a plain reason if the dish breaks the diet, otherwise None."""
    if diet == "nonveg":
        return None
    if diet == "veg":
        return None if dish.veg_type == "veg" else f"it is {dish.veg_type}, and you eat only vegetarian food"
    if diet == "eggetarian":
        return None if dish.veg_type in ("veg", "egg") else "it contains meat or fish, and you are an eggetarian"
    if diet == "jain":
        if dish.veg_type != "veg":
            return f"it is {dish.veg_type}, and you follow a Jain diet"
        return None if dish.jain_friendly else "it is not Jain-friendly"
    return "we do not know your diet"  # an unknown diet value is never treated as safe


def untracked_allergens(user) -> list[str]:
    """The user's allergens our data does not track (for example "fish")."""
    return normalise_allergens(user.allergens or [])[1]


def _allergen_problem(user_allergens: list[str], dish) -> str | None:
    """Return a plain reason if we cannot be sure the dish is free of the user's allergens."""
    known, unverifiable = normalise_allergens(user_allergens or [])
    if not known and not unverifiable:
        return None  # the user has no allergies, so nothing to check

    if unverifiable:
        # e.g. "fish": the dataset does not track it, so no dish can be proven free of it.
        return f"our data does not track {', '.join(unverifiable)}, so we cannot confirm any dish is free of it"

    if dish.allergens is None:
        return "its allergen information is missing, so we cannot confirm it is safe"

    listed = [str(item).strip().lower() for item in dish.allergens]
    unclear = [item for item in listed if item not in DATA_ALLERGENS]  # e.g. "may contain peanut"
    if unclear:
        return f"its allergen information is unclear ({', '.join(unclear)}), so we cannot confirm it is safe"

    hit = [name for name in known if name in listed]
    if hit:
        return f"it contains {', '.join(hit)}"
    return None


def check_dish(user, dish) -> tuple[str, str] | None:
    """None means the dish is safe for this user.

    Otherwise returns (error_code, plain_reason) with error_code DIET_CONFLICT or ALLERGEN_CONFLICT.
    `user` needs .diet and .allergens. `dish` needs .veg_type, .jain_friendly and .allergens.
    """
    reason = _diet_problem(user.diet, dish)
    if reason:
        return "DIET_CONFLICT", f"{reason[0].upper()}{reason[1:]}."
    reason = _allergen_problem(user.allergens, dish)
    if reason:
        return "ALLERGEN_CONFLICT", f"{reason[0].upper()}{reason[1:]}."
    return None
