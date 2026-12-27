"""You name a food ("biryani", "something sweet", "spicy under 300") and get options to choose from.

The model understands the message and decides what to do. But whether the user gets a choice is decided here,
in code: if the message names a food and does not say how to pick, we search and show up to four options.
Nothing is added to the cart until the user picks one.
"""
import json
import re
from difflib import get_close_matches
from functools import lru_cache
from pathlib import Path

from app.search_words import read_avoids

MAX_OPTIONS = 4
_DISHES = Path(__file__).resolve().parent.parent / "data" / "dishes.json"

# The user already said how to choose, or which restaurant: nothing to ask.
_TOLD_US_HOW = re.compile(
    r"\b(cheap\w*|sasta|sabse|lowest|fastest|quickest|jaldi|best|top|highest|any|anything|whichever|koi bhi|nearest|closest|surprise|choose|recommend\w*|from|at)\b")
# They are changing the cart, asking about food, or saying what they do not want: the model answers that.
_NOT_A_NEW_WISH = re.compile(
    r"\b(also|instead|swap|replace|change|remove|make|less|more|kam|mild|too|bhi|cancel|track|status|"
    r"is|are|does|did|has|why|where|when|how|contains?|ingredients?|calories|"
    r"can't|cant|cannot|don't|dont|hate|nahi|mat|usual|repeat|last|thanks|thank)\b")
_SIZES = {"regular", "large", "special", "combo", "veg"}
_KINDS = {  # what people say -> the word our search knows
    "sweet": "dessert", "meetha": "dessert", "mitha": "dessert", "mithai": "dessert", "dessert": "dessert",
    "spicy": "spicy", "teekha": "spicy", "tikha": "spicy", "chatpata": "spicy",
    "chinese": "chinese", "seafood": "seafood", "healthy": "healthy",
}
_TWO_WORD_KINDS = ("south indian", "north indian", "street food")
_CLOSE_TO = {"biryani": "rice", "dosa": "idli", "idli": "dosa", "noodles": "rice"}  # tried when the city has none
_WISHES = {"veg", "vegetarian", "jain", "nonveg"}
_NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5}


def _one(word: str) -> str:
    """ "dosas" and "dosa" are the same word here."""
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


@lru_cache
def menu_words() -> dict[str, str]:
    """Every word used in a dish name, except sizes: {"noodle": "noodles", "biryani": "biryani", ...}."""
    names = " ".join(d["name"] for d in json.loads(_DISHES.read_text(encoding="utf-8")))
    return {_one(w): w for w in re.findall(r"[a-z]+", names.casefold()) if w not in _SIZES}


def _menu_word(word: str) -> str | None:
    """The menu's own spelling: "biriani" and "briyani" are "biryani"."""
    known = menu_words()
    if _one(word) in known:
        return known[_one(word)]
    close = get_close_matches(_one(word), known, n=1, cutoff=0.83) if len(word) >= 5 and word not in ("better", "letter") else []
    return known[close[0]] if close else None


def quantity_in(message: str) -> int:
    text = message.casefold()
    found = re.search(r"(?<![\d₹])\b(?:for\s+)?(10|[1-9])\b(?!\s*(?:min|rs|rupee|ke\b|star|km|hour|baje))", re.sub(r"\b(?:under|below|within|in)\s+\S+", " ", text))
    if found:
        return int(found.group(1))
    word = re.search(rf"\bfor ({'|'.join(_NUMBERS)})\b|^({'|'.join(_NUMBERS)})\b", text)
    return _NUMBERS[word.group(1) or word.group(2)] if word else 1


def wish(message: str, saved_a_limit: bool = False) -> dict | None:
    """What to search for: {"q": "biryani veg", "names": ["biryani"], "food": "biryani", ...}. None: no options needed.

    names: words that must be in the dish's own name. food: how we say it back. instead: other searches to try, as
    (search text, names), when nobody near the user has it.
    """
    text = message.casefold().replace("’", "'")
    if _TOLD_US_HOW.search(text) or _NOT_A_NEW_WISH.search(text):
        return None
    for spelling in ("non-vegetarian", "non vegetarian", "non-veg", "non veg"):
        text = text.replace(spelling, "nonveg")
    text, avoid = read_avoids(text)
    text = re.sub(r"\b(?:no|not|without|bina)\s+\w+", " ", text)
    kinds = [k for k in _TWO_WORD_KINDS if k in text]
    names, wishes = [], []
    for word in re.findall(r"[a-z]+", text):
        if _one(word) in _KINDS:
            kinds.append(_KINDS[_one(word)])
        elif word in _WISHES:
            wishes.append(word)
        elif (known := _menu_word(word)) and known not in names:
            names.append(known)
    if saved_a_limit:  # "I am allergic to peanut" is not a wish for peanut
        names = [n for n in names if n not in ("peanut", "egg", "fish", "prawn", "crab")]
    if not names and not kinds:
        return None
    minutes = re.search(r"\b(\d{1,3})\s*(?:min|minute)", text)
    kinds, filters = list(dict.fromkeys(kinds)), [*dict.fromkeys(wishes), *(f"no {a}" for a in avoid)]
    close = [n for n in reversed(names) if len(names) > 1] + [_CLOSE_TO[n] for n in names if n in _CLOSE_TO]
    return {"q": " ".join([*names, *kinds, *filters])[:100], "names": names,
            "food": " ".join(names) or ("desserts" if kinds == ["dessert"] else f"{' '.join(kinds)} food"),
            "instead": [(" ".join([n, *filters])[:100], [n]) for n in close] + [(" ".join(filters)[:100], [])], **({"max_eta_min": int(minutes.group(1))} if minutes else {})}


def pick_options(restaurants: list[dict], names: list[str], quantity: int, limit: int | None) -> list[dict]:
    """Up to four choices from a search: different dishes first, then the same dish elsewhere. Best rated win.

    Each one is from a different restaurant when possible. Shown cheapest first.
    """
    dishes = [
        {"id": d["id"], "name": d["name"], "price": d["price"], "at": r["name"], "eta_min": d["eta_min"], "rating": d["rating"]}
        for r in restaurants for d in r["dishes"]
        if set(names) <= set(re.findall(r"[a-z]+", d["name"].casefold())) and (not limit or d["price"] * quantity <= limit)
    ]
    dishes.sort(key=lambda d: (-d["rating"], d["price"], d["id"]))
    chosen, places, kinds = [], set(), set()
    for new_kind_only in (True, False):
        for dish in dishes:
            kind = re.sub(r"\s*\(.*\)$", "", dish["name"])
            if len(chosen) < MAX_OPTIONS and dish["at"] not in places and not (new_kind_only and kind in kinds):
                chosen.append(dish)
                places.add(dish["at"])
                kinds.add(kind)
    return sorted(chosen, key=lambda d: (d["price"], d["id"])) if len(chosen) > 1 else []
