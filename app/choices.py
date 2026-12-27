"""Adds price and delivery time to the choices Genie offers, using dishes it has really seen.

"Mysore Masala Dosa" becomes "Mysore Masala Dosa, ₹272, 18 min". The button sends that same text back,
so we also remember which dish each label stands for.
"""
import re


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


def place_labels(dishes: list[dict]) -> tuple[list[str], dict]:
    """("Fruit Custard at Sweet Corner 85, ₹100, 18 min", ...) and which dish each one stands for."""
    labels = [_text(f"{d['name']} at {d['at']}", d) for d in dishes]
    return labels, {label.casefold(): d["id"] for label, d in zip(labels, dishes)}
