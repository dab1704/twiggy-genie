"""Swaps: which cart dish is being replaced, and what the SAME restaurant can offer instead.

Only reads the message and a menu. Changing the cart still goes through the MCP tools.
"""
import re

from app.search_words import all_words_match

_SWAP = re.compile(
    r"\b(swap|replace|instead|less spicy|more spicy|not so spicy|milder|spicier|something else|change the|"
    r"badal|badlo|ki jagah|kam teekha|kam spicy)\b"
)
_MILDER = re.compile(r"less spicy|not so spicy|milder|kam (teekha|spicy|mirchi)")
_SPICIER = re.compile(r"more spicy|spicier|zyada (teekha|spicy)")
_ONLY_ONE = re.compile(r"\b(only|just) (one|1)\b|\bsirf ek\b|\bek hi\b")
# Words in a swap request that do not name the new dish.
_FILLER = set(
    "a an the it them that this one two some any something anything else other another different dish item "
    "less more not so very spicy milder spicier mild please only just make give me get i want of with for to "
    "and or my cart swap replace change instead kam zyada teekha mirchi kuch aur wala wali do karo kar dena".split()
)


def is_swap(message: str) -> bool:
    return bool(_SWAP.search(message.lower()))


def only_one(message: str) -> bool:
    return bool(_ONLY_ONE.search(message.lower()))


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z]+", text.lower())


def _new_dish_words(message: str) -> list[str]:
    """The words naming what the user wants instead, for example "idli" in "replace the dosa with idli"."""
    text = message.lower()
    if "instead of" in text:
        text = text.split("instead of")[0]
    elif "ki jagah" in text:
        text = text.split("ki jagah")[1]
    elif re.search(r"\b(for|with)\b", text):
        text = re.split(r"\b(?:for|with)\b", text)[-1]
    elif "instead" in text:
        text = text.split("instead")[0]
    else:
        return []
    return [w for w in _words(text) if w not in _FILLER]


def _old_item(message: str, items: list[dict], spice: dict) -> dict | None:
    """The cart line being replaced: the one named, the only one, or for "less spicy" the spiciest."""
    said = set(_words(message.split("instead of")[-1]))
    named = [(len(said & {w for w in _words(i["name"]) if len(w) > 3}), i) for i in items]
    best = max(named, key=lambda pair: pair[0])
    if best[0]:
        return best[1]
    if len(items) == 1:
        return items[0]
    if _MILDER.search(message.lower()):
        return max(items, key=lambda i: spice.get(i["dish_id"], 0))
    return None


def find_options(message: str, cart_items: list[dict], menu: list[dict]) -> tuple[dict | None, list[dict]]:
    """(the dish being replaced or None, up to 5 safe dishes from this menu that could replace it)."""
    spice = {d["id"]: d["spice"] for d in menu}
    old = _old_item(message, cart_items, spice)
    wanted = _new_dish_words(message)
    in_cart = {i["dish_id"] for i in cart_items}
    found = []
    for dish in menu:
        if not dish["safe_for_you"] or dish["id"] in in_cart:
            continue
        if old and _MILDER.search(message.lower()) and dish["spice"] >= spice.get(old["dish_id"], 0):
            continue
        if old and _SPICIER.search(message.lower()) and dish["spice"] <= spice.get(old["dish_id"], 0):
            continue
        if wanted and not all_words_match(wanted, dish["name"]):
            continue
        # "something else" must not offer the same dish in another size
        if old and not wanted and dish["name"].split(" (")[0] == old["name"].split(" (")[0]:
            continue
        found.append(dish)
    found.sort(key=lambda d: (-d["rating"], d["price"], d["id"]))
    return old, found[:5]
