"""The words Genie's CODE understands and says. Nothing here calls an AI.

Yes and no must match the WHOLE message, so "yes but make it two" is neither: it is an edit.
"""
import re

YES = {
    "yes", "y", "yes please", "yeah", "yep", "confirm", "yes confirm", "confirm order", "confirm it",
    "ok order it", "okay order it", "ok order", "yes order it", "order it", "place order", "place the order",
    "yes place the order", "go ahead", "yes go ahead",
    "sure", "yup", "yes do it", "haan", "han", "haa", "haan ji", "ji haan", "haan bhai", "haan karo", "haan kar do", "haan order kar do", "order kar do",
    "kar do order", "हाँ", "हां", "जी हाँ",
}
NO = {
    "no", "n", "nope", "no thanks", "no thank you", "cancel", "not now", "dont", "dont order", "no dont order",
    "do not order", "nahi", "nahin", "nahi chahiye", "mat karo", "order mat karo", "नहीं", "मत करो",
}
HINGLISH_WORDS = {
    "haan", "nahi", "nahin", "chahiye", "kuch", "mujhe", "hai", "karo", "kardo", "kar", "dena", "dijiye",
    "bhai", "aur", "wala", "wali", "khana", "mangao", "batao", "dikhao", "accha", "acha", "teekha", "bina",
}


def clean(message: str) -> str:
    text = re.sub(r"[.,!?'’।]", "", message.lower())
    return " ".join(text.split())


def is_yes(message: str) -> bool:
    return clean(message) in YES


def is_no(message: str) -> bool:
    return clean(message) in NO


def language(message: str) -> str:
    """"hi" (Hinglish or Hindi) or "en". Used only for the sentences written by code."""
    if re.search(r"[ऀ-ॿ]", message) or HINGLISH_WORDS & set(clean(message).split()):
        return "hi"
    return "en"


_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "double": 2, "ek": 1, "do": 2, "teen": 3, "char": 4, "paanch": 5,
}
_NUMBER = r"(\d+|" + "|".join(_NUMBERS) + ")"
_JUST_A_QUANTITY = re.compile(
    rf"(?:please )?(?:make (?:it|that|them) {_NUMBER}|{_NUMBER} kar (?:do|dijiye|dena))(?: please)?"
)


def only_a_quantity(message: str) -> int | None:
    """The number in "make it five" when the message says nothing else, otherwise None."""
    found = _JUST_A_QUANTITY.fullmatch(clean(message))
    if not found:
        return None
    word = found.group(1) or found.group(2)
    return _NUMBERS.get(word) or int(word)


def claims_order_placed(text: str) -> bool:
    return bool(re.search(
        r"order (has been |is |was )?(placed|confirmed)|placed (your|the) order|order ho gaya|order (place )?kar diya",
        text.lower(),
    ))


def claims_safe(text: str) -> bool:
    return bool(re.search(r"\b(is|are) (completely |totally )?safe\b|\bsafe (for you|to eat)\b", text.lower()))


SENTENCES = {
    "en": {
        "which_dish": "Your cart is empty. Which dish would you like {count} of?",
        "saved": "I saved this to your profile: {what}. You can change it only on the profile page.",
        "not_saved": "I could not save your allergy or diet, so I have not done anything else. {why}",
        "not_ordered": "Okay, I have not ordered. Your cart is as you left it.",
        "preview": "Here is your order from {restaurant}:\n{lines}\nTotal: Rs {total}. Delivery in about {eta} minutes to "
                   "{address}.\nShall I place this order? (yes / no, or tell me what to change)",
        "over_budget": "The total Rs {total} is over your budget of Rs {limit}. Do you still want it? (yes / no)",
        "high_value": "This is a large order: Rs {total}, above Rs 2000. Should I really place it? (yes / no)",
        "placed": "Order placed! Order #{id} from {restaurant}, total Rs {total}, arriving in about {eta} minutes.",
        "clear_cart": "Your cart has dishes from another restaurant. Should I clear it and add the new dish instead?",
        "llm_down": "Sorry, I cannot reach my AI model right now. Your cart is safe. Please try again in a minute.",
        "not_done": "I could not finish that. Your cart is safe. Please try saying it more simply.",
        "not_placed": "I have not placed any order. An order is placed only after you say yes to the preview.",
        "unsure_safe": "I can only say a dish is safe after checking it. Ask me to look it up.",
        "again": "Sorry, could you say that another way?",
        "place_failed": "I could not reach the ordering system. Say yes again: it will not create a second order.",
    },
    "hi": {
        "which_dish": "Aapka cart khaali hai. Kaunsi dish {count} chahiye?",
        "saved": "Maine aapke profile mein save kar diya: {what}. Ise sirf profile page par badal sakte hain.",
        "not_saved": "Aapki allergy ya diet save nahi ho payi, isliye maine aur kuch nahi kiya. {why}",
        "not_ordered": "Theek hai, order nahi kiya. Aapka cart waisa hi hai.",
        "preview": "{restaurant} se aapka order:\n{lines}\nTotal: Rs {total}. Lagbhag {eta} minute mein {address} par "
                   "pahunchega.\nOrder kar doon? (haan / nahi, ya batayein kya badalna hai)",
        "over_budget": "Total Rs {total} aapke budget Rs {limit} se zyada hai. Phir bhi order karoon? (haan / nahi)",
        "high_value": "Yeh bada order hai: Rs {total}, Rs 2000 se upar. Pakka order karoon? (haan / nahi)",
        "placed": "Order ho gaya! {restaurant} se order #{id}, total Rs {total}, lagbhag {eta} minute mein.",
        "clear_cart": "Cart mein doosre restaurant ki dishes hain. Cart khaali karke nayi dish daal doon?",
        "llm_down": "Maaf kijiye, abhi AI model se baat nahi ho pa rahi. Aapka cart safe hai. Thodi der mein try karein.",
        "not_done": "Main yeh poora nahi kar paaya. Aapka cart safe hai. Thoda simple bolkar try karein.",
        "not_placed": "Maine koi order nahi kiya hai. Preview par aapke haan ke baad hi order hota hai.",
        "unsure_safe": "Check kiye bina main kisi dish ko safe nahi keh sakta. Mujhse dekhne ko kahiye.",
        "again": "Maaf kijiye, doosre tareeke se batayenge?",
        "place_failed": "Ordering system tak nahi pahunch paaya. Dobara haan kahiye: do order nahi banenge.",
    },
}


def say(lang: str, key: str, **values) -> str:
    return SENTENCES[lang][key].format(**values)
