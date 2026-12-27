"""The words Genie's CODE understands and says. Nothing here calls an AI.

Yes and no must match the WHOLE message, so "yes but make it two" is neither: it is an edit.
"""
import re

YES = {
    "yes", "y", "yes please", "yeah", "yep", "confirm", "yes confirm", "confirm order", "confirm it",
    "ok order it", "okay order it", "ok order", "yes order it", "order it", "place order", "place the order",
    "yes place the order", "yes order it please", "perfect order it", "go for it", "haan bhai order kar do", "go ahead", "yes go ahead",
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


_JUST_ONE = re.compile(
    r"(?:please )?(?:(?:make it )?(?:only|just) (?:one|1)|(?:sirf|bas) ek(?: hi)?(?: kar do| chahiye)?|ek hi)(?: please)?"
)


def just_one(message: str) -> bool:
    """True for "only one" and the like, when the message says nothing else."""
    return bool(_JUST_ONE.fullmatch(clean(message)))


def says_cancel(message: str) -> bool:
    """Only used right after "Cancel order #N?". Everywhere else "cancel" means no."""
    return clean(message) in {"cancel", "cancel it", "yes cancel", "yes cancel it", "cancel kar do", "haan cancel kar do"}


def claims_order_placed(text: str) -> bool:
    return bool(re.search(
        r"order (has been |is |was )?(placed|confirmed)|placed (your|the) order|order ho gaya|order (place )?kar diya",
        text.lower(),
    ))


def claims_safe(text: str) -> bool:
    return bool(re.search(r"\b(is|are) (completely |totally )?safe\b|\bsafe (for you|to eat)\b", text.lower()))


_SAYS_NOTHING = re.compile(
    r"\b(?:no|(?:don't|do not) have any|(?:couldn't|could not|cannot|can't) find any)\b[^.?!]{0,60}"
    r"\b(?:restaurants?|dish(?:es)?|options?|match(?:es)?|items?)\b"
    r"|\b(?:is|are) not (?:jain|veg|vegetarian|gluten)|\bdo(?:es)? not (?:meet|match|satisfy|fit)"
    r"|\bnothing (?:matches|found|available)|\bkuch nahi mila|\bnahi mil|\bavailable nahi", re.IGNORECASE)


def says_nothing_found(text: str) -> bool:
    return bool(_SAYS_NOTHING.search(text.replace("’", "'")))


SENTENCES = {
    "en": {
        "found_some": "If you wanted one exact dish, I could not find it. This one does fit your diet and "
                      "allergies: {name} from {place}, ₹{price}. Shall I add it?",
        "which_dish": "Your cart is empty. Which dish would you like {count} of?",
        "saved": "I saved this to your profile: {what}. You can change it only on the profile page.",
        "not_saved": "I could not save your allergy or diet, so I have not done anything else. {why}",
        "not_ordered": "Okay, I have not ordered. Your cart is as you left it.",
        "preview": "Here is your order from {restaurant}:\n{lines}\nTotal: ₹{total}. Delivery in about {eta} minutes to "
                   "{address}.\n{warning}Shall I place this order? (yes / no, or tell me what to change)",
        "over_note": "Note: this is over your spending limit of ₹{limit}.",
        "over_budget": "The total ₹{total} is over your budget of ₹{limit}. Do you still want it? (yes / no)",
        "high_value": "This is a large order: ₹{total}, above ₹2000. Should I really place it? (yes / no)",
        "placed": "Order placed! Order #{id} from {restaurant}, total ₹{total}, arriving in about {eta} minutes.",
        "cancel_sure": "Cancel order #{id} from {restaurant}?",
        "cancelled": "Order #{id} is cancelled.",
        "kept": "Okay, order #{id} stays as it is.",
        "cart_not_empty": "Your ticket already has food on it. Finish that order or clear it first, then ask me again.",
        "no_past_orders": "You have not ordered anything yet, so I do not know your usual. What would you like today?",
        "usual_found": "Your usual is {name}: it is in {times} of your past orders. I checked it again for today.",
        "usual_once": "You ordered {name} before, so I picked it again. I checked it again for today.",
        "repeat_found": "Same as your last order. I checked it again for today.",
        "left_out": "I left out {name}. {why}",
        "new_price": "{name} was ₹{old} last time. Today it is ₹{new}.",
        "options_instead": "I could not find {food} near you right now. Would you like one of these instead?",
        "options": "Here are some good options near you. Which one would you like?",
        "clear_cart": "Your cart has dishes from another restaurant. Should I clear it and add the new dish instead?",
        "llm_down": "Sorry, I cannot reach my AI model right now. Your cart is safe. Please try again in a minute.",
        "not_done": "I could not finish that. Your cart is safe. Please try saying it more simply.",
        "not_placed": "I have not placed any order. An order is placed only after you say yes to the preview.",
        "unsure_safe": "I can only say a dish is safe after checking it. Ask me to look it up.",
        "again": "Sorry, could you say that another way?",
        "place_failed": "I could not reach the ordering system. Say yes again: it will not create a second order.",
    },
    "hi": {
        "found_some": "Agar aapko koi khaas dish chahiye thi, woh nahi mili. Yeh aapki diet aur allergy ke "
                      "hisaab se hai: {place} se {name}, ₹{price}. Cart mein daal doon?",
        "which_dish": "Aapka cart khaali hai. Kaunsi dish {count} chahiye?",
        "saved": "Maine aapke profile mein save kar diya: {what}. Ise sirf profile page par badal sakte hain.",
        "not_saved": "Aapki allergy ya diet save nahi ho payi, isliye maine aur kuch nahi kiya. {why}",
        "not_ordered": "Theek hai, order nahi kiya. Aapka cart waisa hi hai.",
        "preview": "{restaurant} se aapka order:\n{lines}\nTotal: ₹{total}. Lagbhag {eta} minute mein {address} par "
                   "pahunchega.\n{warning}Order kar doon? (haan / nahi, ya batayein kya badalna hai)",
        "over_note": "Dhyan dein: yeh aapki limit ₹{limit} se zyada hai.",
        "over_budget": "Total ₹{total} aapke budget ₹{limit} se zyada hai. Phir bhi order karoon? (haan / nahi)",
        "high_value": "Yeh bada order hai: ₹{total}, ₹2000 se upar. Pakka order karoon? (haan / nahi)",
        "placed": "Order ho gaya! {restaurant} se order #{id}, total ₹{total}, lagbhag {eta} minute mein.",
        "cancel_sure": "{restaurant} ka order #{id} cancel kar doon?",
        "cancelled": "Order #{id} cancel ho gaya.",
        "kept": "Theek hai, order #{id} waisa hi hai.",
        "cart_not_empty": "Aapke ticket par pehle se khaana hai. Pehle woh order kijiye ya hata dijiye, phir mujhse kahiye.",
        "no_past_orders": "Aapne abhi tak kuch order nahi kiya, isliye mujhe aapka usual nahi pata. Aaj kya chahiye?",
        "usual_found": "Aapka usual hai {name}: aapke {times} purane order mein hai. Maine aaj ke liye phir se check kiya.",
        "usual_once": "Aapne pehle {name} mangaya tha, isliye wahi chuna. Maine aaj ke liye phir se check kiya.",
        "repeat_found": "Wahi jo pichli baar tha. Maine aaj ke liye phir se check kiya.",
        "left_out": "{name} nahi daala. {why}",
        "new_price": "{name} pichli baar ₹{old} ka tha. Aaj ₹{new} hai.",
        "options_instead": "Abhi aapke paas {food} nahi mila. Iske badle inmein se kuch chahiye?",
        "options": "Aapke paas yeh achhe options hain. Kaunsa chahiye?",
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
