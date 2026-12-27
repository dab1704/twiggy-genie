"""Finds a clearly stated allergy or diet in a chat message, without any AI.

Only clear phrases count: "no X", "without X", "allergic to X", "X se allergy", "X allergy",
"I am vegetarian / jain". X must be in the allergen word list, so "no onions" is just a normal request.
"""
import re

from app.rules import ALLERGEN_WORDS

# Allergies people name that our data does not track. Saved only when the message says "allergy".
UNTRACKED = ["fish", "sesame", "mustard"]

# "no butter chicken" or "no paneer tikka" is about a DISH, not an allergy.
DISH_WORDS = ("tikka|masala|chicken|naan|roti|curry|biryani|rice|paratha|dosa|cake|kulcha|bhurji|fried|roll|"
              "pizza|burger|sandwich|butter masala|chilli|do pyaza")


def _one_of(words) -> str:
    return r"\b(?:" + "|".join(sorted(words, key=len, reverse=True)) + r")\b"


_LISTED = _one_of(ALLERGEN_WORDS)
_ANY = _one_of([*ALLERGEN_WORDS, *UNTRACKED])
# "peanuts, dairy and gluten"
_ALLERGY_LIST = rf"{_ANY}(?:\s*(?:,|&|\band\b|\bor\b|\baur\b|\bya\b)\s*{_ANY})*"
# After "no"/"without" a list is read more carefully, so "no peanuts and paneer tikka" adds only peanut.
_AVOID_LIST = (rf"{_LISTED}(?:\s*(?:\bor\b|\bnor\b|\bya\b)\s*{_LISTED}"
               rf"|\s*(?:\band\b|&|\baur\b)\s*{_LISTED}(?=\s*(?:$|[.,!?]|please\b)))*")

PATTERNS = [
    rf"\b(?:no|without)\s+({_AVOID_LIST})(?!\s+(?:{DISH_WORDS})\b)",
    rf"\ballerg(?:ic|y)\s+to\s+(?:any\s+)?({_ALLERGY_LIST})",
    rf"({_ALLERGY_LIST})\s+se\s+(?:\w+\s+)?allerg(?!\w*\s+(?:\w+\s+)?(?:nahi|nahin)\b)",
    rf"({_ALLERGY_LIST})\s+allerg(?:y|ies)\b",
]
# "I am not allergic to peanuts", "I have no peanut allergy"
_NEGATED = re.compile(r"(\bnot|\bnever|n't|\bno longer|\bhave no|\bno)\s+(?:(?:a|an|any)\s+)?$")

_DIET = r"(vegetarian|veg|jain|eggetarian)"
DIET_PATTERNS = [
    rf"\b(?:i am|i'm|im|we are|we're)\s+(?:a\s+)?(?:pure\s+|strictly\s+|strict\s+)?{_DIET}\b",
    rf"\b(?:main|mai|hum)\s+(?:pure\s+)?{_DIET}\s+(?:hoon|hun|hu|hain)\b",
]


def find_limits(message: str) -> tuple[list[str], str | None]:
    """(allergen words, diet or None) that the message clearly states."""
    text = message.lower().replace("’", "'").replace("tree nut", "tree_nut").replace("ground nut", "groundnut")
    allergens: list[str] = []
    for pattern in PATTERNS:
        for match in re.finditer(pattern, text):
            if _NEGATED.search(text[:match.start()]):
                continue
            # "I have no peanut allergy" says there is none
            if re.search(r"\bhave\s+$", text[:match.start()]) and re.match(r"\s*allerg", text[match.end():]):
                continue
            for word in re.findall(_ANY, match.group(1)):
                if word not in allergens:
                    allergens.append(word)
    diet = None
    for pattern in DIET_PATTERNS:
        found = re.search(pattern, text)
        if found:
            diet = "veg" if found.group(1) == "vegetarian" else found.group(1)
    return allergens, diet


# ---------- a spending limit ("under 300", "300 ke andar", "budget 400") ----------

_AMOUNT = r"(?:(?:rs\.?|inr|₹)\s*)?(\d[\d,]*)"
_NOT_MONEY = r"(?![\d,])(?!\s*(?:min|mins|minutes?|hours?|km|kms|stars?|rating|am|pm)\b)"
_LIMIT_PATTERNS = [
    rf"\b(?:under|below|within|less than|not more than|no more than|at most|max|maximum|up ?to)\s+{_AMOUNT}{_NOT_MONEY}",
    rf"\bbudget\s*(?:is|of|:|=|hai|to|ko)?\s*{_AMOUNT}{_NOT_MONEY}",
    rf"{_AMOUNT}\s*(?:rs|rupees|rupaye)?\s*(?:ka budget|ke andar|ke neeche|se kam|tak)\b",
]
_NO_LIMIT = re.compile(r"\b(no (spending |budget )?limit|no budget|any price|budget (does not|doesn't) matter|koi budget nahi)\b")
_SMALLEST_LIMIT = 50  # below this it is a time or a count ("arrives in under 30"), not money


def find_spending_limit(message: str) -> int | None:
    """The limit in rupees the message states, 0 if it removes the limit, None if it says nothing about money."""
    text = message.lower()
    if _NO_LIMIT.search(text):
        return 0
    found = []
    for pattern in _LIMIT_PATTERNS:
        for match in re.finditer(pattern, text):
            if re.search(r"\b(arriv\w*|deliver\w*|reach\w*)\s+(\w+\s+)?$", text[:match.start()]):
                continue  # "arrives within 60" is about time
            amount = int(match.group(1).replace(",", ""))
            if _SMALLEST_LIMIT <= amount <= 1_000_000:
                found.append((match.start(), amount))
    if found:
        return max(found)[1]  # the last one said wins
    return 0 if re.search(r"\b(add|get|order|take|want) (it|that|this) anyway\b|\bphir bhi (daal|kar|chahiye)", text) else None
