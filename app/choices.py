"""Adds price and delivery time to the choices Genie offers, using dishes it has really seen.

"Mysore Masala Dosa" becomes "Mysore Masala Dosa, ₹272, 18 min". The button sends that same text back,
so we also remember which dish each label stands for.

It also decides when the user should choose the restaurant: they named a dish, and several places have it.
"""
import re

from app.search_words import FILLER_WORDS

# The user already said how to choose, so there is nothing to ask.
_TOLD_US_HOW = re.compile(
    r"\b(cheap\w*|sasta|sabse|lowest|fast\w*|quick\w*|jaldi|best|top|highest|any|anything|whichever|koi bhi|nearest|closest|surprise|you choose|recommend\w*)\b")
_BETWEEN_DISHES = re.compile(r"[,.!;&+]|\b(?:and|aur|with|plus|saath)\b")
# Parts of a message that are not a second dish: "hey, ...", "..., no nuts", "i am hungry and want ...".
_SMALL_TALK = {"hey", "hello", "please", "pls", "bhai", "yaar", "genie", "thanks", "hungry", "really", "just", "okay", "yes", "yeah",
               "near", "nearby", "add", "cart", "home", "two", "one", "three", "four", "people", "today", "now", "tonight", "less", "extra", "sugar", "the", "but"}
_NOT_WANTED = re.compile(r"\b(?:no|without|not|bina)\s+\w+|\b\w+\s+(?:free|allergy|allergic)\b")
_NOT_A_DISH = FILLER_WORDS | {"spicy", "jain", "veg", "vegetarian", "nonveg", "under", "within", "want", "with", "special", "regular", "large", "small", "fresh"}
MAX_CHOICES = 4


def _text(name: str, dish: dict) -> str:
    time = f", {dish['eta_min']} min" if dish.get("eta_min") else ""
    return f"{name}, ₹{dish['price']}{time}"


def label_choices(options: list[str], dishes: list[dict]) -> tuple[list[str], dict]:
    """(the new labels, {label in lower case: dish id}). Options that name nothing known stay as they are."""
    labels, picks = [], {}
    for option in options:
        low = option.casefold()
        # The longest name wins, so "Biryani (Large)" is not read as plain "Biryani".
        places = sorted((d["at"] for d in dishes if d["at"].casefold() in low), key=len)
        here = [d for d in dishes if not places or d["at"] == places[-1]]
        named = sorted((d for d in here if d["name"].casefold() in low), key=lambda d: len(d["name"]))
        if named:
            dish = named[-1]
            twice = len({d["at"] for d in dishes if d["name"] == dish["name"]}) > 1
            label = _text(f"{dish['name']} at {dish['at']}" if twice else dish["name"], dish)
            picks[label.casefold()] = dish["id"]
        elif places:
            label = _text(places[-1], here[0])  # a restaurant: its best matching dish
        else:
            label = option
        labels.append(label)
    return labels, picks


def _one(word: str) -> str:
    """ "dosas" and "dosa" are the same word here."""
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _dish_words(text: str) -> set[str]:
    return {_one(w) for w in re.findall(r"\w+", text) if len(w) > 2 and not w.isdigit() and w not in _NOT_A_DISH}


def named_dish_words(message: str, dish_name: str) -> set[str]:
    """The words of the message that name this dish. Empty when there is nothing to ask: a vague request, several
    dishes at once, or the user already said how to choose."""
    text = message.casefold()
    if _TOLD_US_HOW.search(text):
        return set()
    name = {_one(w): w for w in re.findall(r"\w+", dish_name.casefold())}
    for part in _BETWEEN_DISHES.split(_NOT_WANTED.sub(" ", text)):
        words = _dish_words(part) - _SMALL_TALK
        if words and not words & set(name):  # this part is about something else, maybe a second dish
            return set()
    return {name[w] for w in _dish_words(text) if w in name}


def places_to_choose(message: str, chosen_id: str, quantity: int, dishes: list[dict], limit: int | None) -> list[dict]:
    """The same dish at different restaurants, cheapest first, when the user should choose. Otherwise an empty list.

    dishes: only what the search returned, so every one already fits the user's diet and allergies.
    """
    text = message.casefold()
    chosen = next((d for d in dishes if d["id"] == chosen_id), None)
    if chosen is None or any(d["at"].casefold() in text for d in dishes):
        return []
    asked_for = named_dish_words(message, chosen["name"])
    if not asked_for:  # "something spicy": they did not name a dish, so Genie picks
        return []
    by_place: dict[str, dict] = {}
    for dish in sorted(dishes, key=lambda d: (d["id"] != chosen_id, d["price"], d["id"])):
        same = asked_for <= set(re.findall(r"\w+", dish["name"].casefold()))
        if same and (not limit or dish["price"] * quantity <= limit):
            by_place.setdefault(dish["at"], dish)
    return sorted(by_place.values(), key=lambda d: (d["price"], d["id"]))[:MAX_CHOICES] if len(by_place) > 1 else []


def place_labels(dishes: list[dict]) -> tuple[list[str], dict]:
    """("Fruit Custard at Sweet Corner 85, ₹100, 18 min", ...) and which dish each one stands for."""
    labels = [_text(f"{d['name']} at {d['at']}", d) for d in dishes]
    return labels, {label.casefold(): d["id"] for label, d in zip(labels, dishes)}
