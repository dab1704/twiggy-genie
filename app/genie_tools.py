"""What the model is allowed to see and do.

The list below is the whole list. place_order is not on it, so the model cannot order.
Tool results are shortened here, and restaurant descriptions are removed, before the model sees them.
"""


def _tool(name: str, description: str, properties: dict, required: tuple = ()) -> dict:
    return {"type": "function", "function": {
        "name": name,
        "description": description,
        "parameters": {"type": "object", "properties": properties, "required": list(required)},
    }}


_TEXT = {"type": "string"}
_INT = {"type": "integer"}

TOOLS = [
    _tool("search_restaurants", "Find dishes that are safe for this user, in their city.", {
        "q": {**_TEXT, "description": "words in the dish name or cuisine; use few words. 'gluten free' or 'no egg' filter by allergen"},
        "restaurant_name": _TEXT, "cuisine": _TEXT, "veg_only": {"type": "boolean"},
        "max_price": _INT, "min_rating": {"type": "number"}, "max_eta_min": _INT,
        "min_spice": {**_INT, "description": "0-5"}, "max_spice": {**_INT, "description": "0-5"},
        "sort": {"type": "string", "enum": ["distance", "eta", "rating", "price"]},
    }),
    _tool("add_dietary_limits", "Save an allergy or diet the user states. Call BEFORE searching. Only adds limits.", {
        "allergens": {"type": "array", "items": _TEXT, "description": "real allergies only, not dislikes"},
        "diet": {"type": "string", "enum": ["nonveg", "eggetarian", "veg", "jain"]},
    }),
    _tool("get_menu", "Dishes of one restaurant.", {
        "restaurant_id": _TEXT, "find": {**_TEXT, "description": "words in the dish name"},
    }, ("restaurant_id",)),
    _tool("add_to_cart", "Add a dish. 'for two' means quantity 2.", {"dish_id": _TEXT, "quantity": _INT}, ("dish_id",)),
    _tool("update_cart_item", "Set the quantity of a dish already in the cart. 0 removes it.",
          {"dish_id": _TEXT, "quantity": _INT}, ("dish_id", "quantity")),
    _tool("swap_dish", "Replace a dish in the cart. Find the new dish id first.",
          {"old_dish_id": _TEXT, "new_dish_id": _TEXT, "quantity": _INT}, ("old_dish_id", "new_dish_id")),
    _tool("view_cart", "Show the cart.", {}),
    _tool("preview_order", "Show the user the order for approval. The app writes the preview and asks them.",
          {"max_total": {**_INT, "description": "only if the user gave a spending limit"}}),
    _tool("track_order", "Status of an order.", {"order_id": _INT}, ("order_id",)),
    _tool("cancel_order", "Cancel an order, only if the user asks.", {"order_id": _INT}, ("order_id",)),
    _tool("ask_user", "Ask the user ONE question, with 2 to 4 options. Ends your turn.",
          {"question": _TEXT, "options": {"type": "array", "items": _TEXT}}, ("question", "options")),
]

ALLOWED = {t["function"]["name"]: set(t["function"]["parameters"]["properties"]) for t in TOOLS}

# The words shown to the user while a tool runs.
LABELS = {
    "add_dietary_limits": "Saving your allergy and diet",
    "search_restaurants": "Searching restaurants",
    "get_menu": "Reading the menu",
    "add_to_cart": "Adding to your cart",
    "update_cart_item": "Updating your cart",
    "swap_dish": "Swapping the dish",
    "view_cart": "Checking your cart",
    "preview_order": "Preparing your order preview",
    "place_order": "Placing your order",
    "track_order": "Tracking your order",
    "cancel_order": "Cancelling your order",
}


def remove_untrusted(value):
    """Restaurant descriptions never reach the model, however deep they are."""
    if isinstance(value, dict):
        return {k: remove_untrusted(v) for k, v in value.items() if k != "untrusted_description"}
    if isinstance(value, list):
        return [remove_untrusted(v) for v in value]
    return value


def _cart(cart: dict) -> dict:
    return {
        "restaurant": cart["restaurant"],
        "items": [{k: i[k] for k in ("dish_id", "name", "quantity", "unit_price")} for i in cart["items"]],
        "total": cart["total"],
        "eta_min": cart["eta"]["eta_min"] if cart.get("eta") else None,
        "problems": [p["message"] for p in cart["problems"]],
    }


ALL_SAFE = "Every dish listed here already fits this user's diet and allergies."


def shorten(name: str, result: dict, find: str = "") -> dict:
    """At most 5 options from a search or menu, and only the fields the model needs."""
    result = remove_untrusted(result)
    if name == "search_restaurants":
        short = {
            "note": result["note"],
            "blocked": result["blocked"],
            "restaurants": [
                {
                    "id": r["id"], "name": r["name"], "cuisine": r["cuisine"], "rating": r["rating"],
                    "dishes": [
                        {k: d[k] for k in ("id", "name", "price", "spice", "rating", "eta_min")} for d in r["dishes"][:3]
                    ],
                }
                for r in result["restaurants"][:5]
            ],
        }
        # The search lists only dishes that passed the safety check. Say so, when there is something listed.
        listed = [(d, r["name"]) for r in short["restaurants"] for d in r["dishes"]]
        if not listed:
            return {"result": "NOTHING FOUND", **short}
        short["listed_dishes"] = ALL_SAFE
        if short["blocked"]:  # only a count: the model repeated the reason as if it were about this list
            short["blocked"] = {"left_out_dish_count": short["blocked"]["dish_count"]}
        best, place = min(listed, key=lambda x: (-x[0]["rating"], x[0]["price"], x[0]["id"]))
        return {
            "result": f"FOUND {len(listed)} dishes that fit this user's diet and allergies",
            "best_rated": {**best, "restaurant": place},
            **short,
        }
    if name == "get_menu":
        words = find.casefold().split()
        matching = [d for d in result["dishes"] if all(w in d["name"].casefold() for w in words)]
        safe = sorted((d for d in matching if d["safe_for_you"]), key=lambda d: (-d["rating"], d["price"]))
        short = {
            "restaurant": {k: result["restaurant"][k] for k in ("id", "name", "is_open")},
            "delivers_to_you": result["delivers_to_you"],
            "safe_dish_count": len(safe),
            "dishes": [
                {**{k: d[k] for k in ("id", "name", "price", "spice", "rating")},
                 "eta_min": d["eta"]["eta_min"] if d.get("eta") else None}
                for d in safe[:5]
            ],
        }
        if words:  # so the model can explain why a dish the user named is not offered
            short["blocked"] = [
                {"name": d["name"], "reason": d["blocked_reason"]} for d in matching if not d["safe_for_you"]
            ][:3]
        return short
    if "problems" in result:  # any cart
        return _cart(result)
    if "status" in result:  # an order
        return {
            "order_id": result["id"], "status": result["status"], "total": result["total"],
            "minutes_left": result["minutes_left"], "can_cancel": result["can_cancel"],
            "status_is_simulated": result["status_is_simulated"],
        }
    return result


def seen_dishes(name: str, short: dict) -> list[dict]:
    """The dishes in a result, remembered so "the second one" still has an id next message."""
    if name == "search_restaurants":
        return [{"id": d["id"], "name": d["name"], "price": d["price"], "at": r["name"], "eta_min": d["eta_min"]}
                for r in short["restaurants"] for d in r["dishes"]]
    if name == "get_menu":
        return [{"id": d["id"], "name": d["name"], "price": d["price"], "at": short["restaurant"]["name"], "eta_min": d["eta_min"]}
                for d in short["dishes"]]
    return []
