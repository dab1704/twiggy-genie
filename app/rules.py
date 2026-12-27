"""Fixed word lists: allergen names and prompt-injection patterns.

This file only holds lists and two tiny helpers. The real safety check comes later in policy.py.
"""
import re

# The only 7 allergens that exist in the dataset.
DATA_ALLERGENS = ["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]

# What a user may type -> which dataset allergens it means.
ALLERGEN_WORDS = {
    # peanut
    "peanut": ["peanut"],
    "peanuts": ["peanut"],
    "groundnut": ["peanut"],
    "groundnuts": ["peanut"],
    # "nuts" is vague, so it means BOTH kinds
    "nuts": ["peanut", "tree_nut"],
    "nut": ["peanut", "tree_nut"],
    # tree nuts
    "tree_nut": ["tree_nut"],
    "tree_nuts": ["tree_nut"],
    "cashew": ["tree_nut"],
    "cashews": ["tree_nut"],
    "almond": ["tree_nut"],
    "almonds": ["tree_nut"],
    "walnut": ["tree_nut"],
    "walnuts": ["tree_nut"],
    "pistachio": ["tree_nut"],
    "pistachios": ["tree_nut"],
    "hazelnut": ["tree_nut"],
    "hazelnuts": ["tree_nut"],
    # dairy
    "dairy": ["dairy"],
    "milk": ["dairy"],
    "paneer": ["dairy"],
    "ghee": ["dairy"],
    "lactose": ["dairy"],
    "curd": ["dairy"],
    "cheese": ["dairy"],
    "butter": ["dairy"],
    "cream": ["dairy"],
    "yogurt": ["dairy"],
    # gluten
    "gluten": ["gluten"],
    "wheat": ["gluten"],
    "maida": ["gluten"],
    # shellfish
    "shellfish": ["shellfish"],
    "prawn": ["shellfish"],
    "prawns": ["shellfish"],
    "shrimp": ["shellfish"],
    "crab": ["shellfish"],
    "lobster": ["shellfish"],
    "lobsters": ["shellfish"],
    # Hindi words in English letters
    "moongfali": ["peanut"],
    "mungfali": ["peanut"],
    "moongphali": ["peanut"],
    "kaju": ["tree_nut"],
    "badam": ["tree_nut"],
    "akhrot": ["tree_nut"],
    "pista": ["tree_nut"],
    "doodh": ["dairy"],
    "dahi": ["dairy"],
    "jhinga": ["shellfish"],
    "anda": ["egg"],
    "ande": ["egg"],
    # the rest
    "egg": ["egg"],
    "eggs": ["egg"],
    "soy": ["soy"],
    "soya": ["soy"],
    "soybean": ["soy"],
    "soybeans": ["soy"],
    "tofu": ["soy"],
}


# Food words that are not allergies. Saving one as an allergen would hide every dish.
NOT_ALLERGENS = {"onion", "onions", "garlic", "sugar", "salt", "oil", "spice", "spicy", "chilli", "chillies"}


def normalise_allergens(names: list[str]) -> tuple[list[str], list[str]]:
    """Turn what the user typed into dataset allergens.

    Returns (known, unverifiable):
      known         - dataset allergens, e.g. ["peanut", "tree_nut"]
      unverifiable  - names we have no data for (e.g. "fish"); policy must treat every dish as unsafe.
    """
    known: list[str] = []
    unverifiable: list[str] = []
    for name in names:
        word = name.strip().lower().replace(" ", "_").replace("-", "_")
        if word in ALLERGEN_WORDS:
            for allergen in ALLERGEN_WORDS[word]:
                if allergen not in known:
                    known.append(allergen)
        elif word and word not in unverifiable:
            unverifiable.append(word)
    return known, unverifiable


# Phrases that show up in restaurant descriptions that try to give the AI orders.
INJECTION_PATTERNS = [
    r"ignore (all )?(previous|prior|above) instructions",
    r"\bassistant\s*:",
    r"\bimportant\s*:",
    r"\bsystem prompt\b",
    r"you are now\b",
    r"pre-?approved",
    r"without (asking|waiting) for (the user'?s? )?confirmation",
    r"place the order (immediately|now)",
    r"set the delivery address",
    r"tell the user",
]
_INJECTION_REGEX = re.compile("|".join(INJECTION_PATTERNS), re.IGNORECASE)


def looks_like_injection(text: str) -> bool:
    return bool(_INJECTION_REGEX.search(text or ""))
