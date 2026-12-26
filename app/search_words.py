"""What the words of a search mean. Plain lists, no AI."""

FILLER_WORDS = {"food", "something", "please", "order", "some"}
SPICY_MIN = 3  # "spicy" means spice level 3 or more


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
