"""What the words of a search mean. Plain lists, no AI."""
import re

from app.limit_words import DISH_WORDS
from app.rules import ALLERGEN_WORDS

FILLER_WORDS = {"food", "something", "please", "order", "some",
                "lunch", "dinner", "breakfast", "meal", "light", "dish", "dishes"}
SPICY_MIN = 3  # "spicy" means spice level 3 or more


_ONE = r"(?:" + "|".join(sorted(ALLERGEN_WORDS, key=len, reverse=True)) + r")\b"
_JOIN = r"\s*(?:,|&|/|\band\b|\bor\b|\bnor\b|\baur\b|\bya\b)\s*"
_LIST = rf"\b{_ONE}(?:{_JOIN}{_ONE})*"
# After "no egg", the next word joins the list only if it does not start a dish name ("and paneer tikka").
_AFTER_NO = rf"{_ONE}(?:{_JOIN}{_ONE}(?!\s+(?:{DISH_WORDS})\b))*"
_AVOID_PATTERNS = [
    rf"\b(?:no|non|without|bina|allergic to|allergy to)[\s-]+(?:any\s+)?({_AFTER_NO})",
    rf"({_LIST})[\s-]*(?:free\b|allergy\b|ke bina\b)",
    r"\b(egg)less\b",
]


def read_avoids(q: str | None) -> tuple[str, list[str]]:
    """Split "jain gluten free" into ("jain", ["gluten"]).

    "X free", "no X", "without X" and so on are filters. Their words are never matched against dish names.
    """
    text = (q or "").casefold().replace("tree nut", "tree_nut").replace("ground nut", "groundnut")
    avoid: list[str] = []

    def take(found: re.Match) -> str:
        avoid.extend(w for w in re.findall(_ONE, found.group(1)) if w not in avoid)
        return " "

    for pattern in _AVOID_PATTERNS:
        text = re.sub(pattern, take, text)
    if avoid:  # joining words left over, as in "gluten free and dairy free"
        text = re.sub(r"(?<!\S)(?:and|or|with|&|,)(?!\S)", " ", text)
    return " ".join(text.split()), avoid


def read_search_text(q: str | None) -> tuple[list[str], set[str]]:
    """Split the search text into (words that must match, wishes).

    wishes can hold "spicy", "veg", "jain" and "nonveg". Those words are filters, not text to match.
    """
    text = (q or "").casefold()
    for spelling in ("non-vegetarian", "non vegetarian", "non-veg", "non veg"):
        text = text.replace(spelling, "nonveg")
    words, wishes = [], set()
    for word in text.split():
        word = word.strip(".,!?;:'\"()")
        if word in ("veg", "vegetarian"):
            wishes.add("veg")
        elif word in ("spicy", "jain", "nonveg"):
            wishes.add(word)
        elif word and word not in FILLER_WORDS:
            words.append(word)
    return words, wishes


def _forms(word: str) -> list[str]:
    """The word, plus what it might be without its plural ending."""
    forms = [word]
    if word.endswith("ies"):
        forms.append(word[:-3] + "y")  # curries -> curry
    if word.endswith("es"):
        forms.append(word[:-2])  # sandwiches -> sandwich
    if word.endswith("s"):
        forms.append(word[:-1])  # biryanis -> biryani
    return [word] + [f for f in forms[1:] if len(f) >= 3]


def all_words_match(words: list[str], text: str) -> bool:
    """True when every word (or its singular) is somewhere in the text."""
    text = text.casefold()
    return all(any(form in text for form in _forms(word)) for word in words)
