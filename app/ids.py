"""Checks for ids that come from outside (a URL, a request body, an AI tool call).

The database refuses a text id with a null character, and refuses a number too big for its column.
Both would crash with a 500. These checks let the shared logic answer with NOT_FOUND instead.
"""
MAX_ID_LENGTH = 200
MAX_ORDER_ID = 2**31 - 1  # the orders.id column is a 32-bit integer


def is_text_id(value) -> bool:
    """True for a real, non-empty, reasonably short text without a null character."""
    return isinstance(value, str) and 0 < len(value) <= MAX_ID_LENGTH and "\x00" not in value


def is_order_id(value) -> bool:
    """True for a whole number that fits the database column. (True and False are not ids.)"""
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= MAX_ORDER_ID
