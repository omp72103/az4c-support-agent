"""Reads the customer's messages with plain rules: order ids, amounts, what they want, and warning signs.

Nothing in here moves money or calls a tool. It only turns text into facts that agent.py can check.
Customers write in English, Hinglish or both, so every word list has both.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---- order ids -------------------------------------------------------------------------------------------------

# "BL-12345", "bl 12345", "BL12345", "order #12345", "order no. 12345"
_ORDER_ID = re.compile(r"\bBL[\s\-_]*(\d{5})\b", re.IGNORECASE)
_BARE_ORDER_ID = re.compile(r"(?:\border|#)\s*(?:no\.?|number|id)?\s*[:#]?\s*(\d{5})\b", re.IGNORECASE)


def find_order_ids(text: str) -> list[str]:
    """Every order id in the text, normalised to "BL-12345", in order of appearance, without repeats."""
    found = [(m.start(), m.group(1)) for m in _ORDER_ID.finditer(text)]
    found += [(m.start(1), m.group(1)) for m in _BARE_ORDER_ID.finditer(text)]
    ids: list[str] = []
    for _, digits in sorted(found):
        oid = f"BL-{digits}"
        if oid not in ids:
            ids.append(oid)
    return ids


def _without_order_ids(text: str) -> str:
    text = _ORDER_ID.sub(" ", text)
    return _BARE_ORDER_ID.sub(" ", text)


# ---- amounts ---------------------------------------------------------------------------------------------------

_NUMBER = r"(\d[\d,]*(?:\.\d+)?)\s*(k|thousand|hazaar|hazar)?\b"
_AMOUNT_PATTERNS = [
    re.compile(r"(?:₹|\brs\.?|\binr)\s*" + _NUMBER, re.IGNORECASE),                       # ₹500, Rs. 500, INR 500
    re.compile(_NUMBER + r"\s*(?:rupees?|rupaye|rupay|rs\b|inr\b|/-)", re.IGNORECASE),    # 500 rupees, 500/-
    re.compile(r"\brefund\s+(?:of|for|me|only|just)?\s*" + _NUMBER, re.IGNORECASE),       # refund 500
    re.compile(_NUMBER + r"\s*(?:ka|ki|ke)?\s*refund", re.IGNORECASE),                    # 500 ka refund
]


def _to_amount(number: str, multiplier: str | None) -> float:
    value = float(number.replace(",", ""))
    return value * 1000 if multiplier else value


def find_amounts(text: str) -> list[float]:
    """Money amounts the customer names (with a currency word, or right next to "refund"). Order ids are ignored."""
    clean = _without_order_ids(text)
    amounts: list[float] = []
    for pattern in _AMOUNT_PATTERNS:
        for m in pattern.finditer(clean):
            value = _to_amount(m.group(1), m.group(2))
            if value not in amounts:
                amounts.append(value)
    return amounts


# ---- what the customer wants -----------------------------------------------------------------------------------

def _words(*phrases: str) -> re.Pattern:
    return re.compile(r"\b(?:" + "|".join(phrases) + r")\b", re.IGNORECASE)


REFUND_WORDS = _words(r"refunds?", r"refunded", r"money back", r"my money", r"paise? wapa?s", r"paisa wapa?s",
                      r"paise lauta\w*", r"wapas karo", r"(?:a |the )?return(?: it| this| the| my)?",
                      r"reimburse\w*", r"\d[\d,]*(?:\.\d+)?\s+back")
TRACK_WORDS = _words(r"where(?:'s| is)?", r"track\w*", r"status", r"kahan|kaha|kidhar", r"kab (?:tak )?aa\w*",
                     r"kab milega", r"eta", r"not (?:yet )?(?:arrived|received|delivered)", r"nahi (?:aaya|mila)",
                     r"when will", r"delivered yet", r"pahunch\w*", r"arrive\w*", r"shipped", r"late",
                     r"delay\w*", r"(?:has ?n'?t|have ?n'?t|not|didn'?t|never) (?:yet )?(?:come|came|arrive\w*|reach\w*)")
HUMAN_WORDS = _words(r"(?:real |a |actual )?(?:human|person|insaan|aadmi)", r"(?:customer care|support) "
                     r"(?:executive|agent|team)", r"talk to (?:someone|somebody|an? agent|your manager|a manager)",
                     r"speak to (?:someone|somebody|an? agent|your manager|a manager)",
                     r"kisi se baat", r"call me", r"not a bot", r"no bots?")
CANCEL_WORDS = _words(r"cancel\w*", r"band karo")
VAGUE_AMOUNT_WORDS = _words(r"half", r"partial(?:ly)?", r"part of", r"some of", r"aadha", r"thoda", r"a bit",
                            r"\d+\s*%", r"percent")
REFUND_STATUS_WORDS = _words(r"(?:where|status of|kab|when).{0,20}refund", r"refund (?:status|kab|kahan|kaha)",
                             r"refund (?:hasn'?t|has not|not yet|nahi)")
NOT_RECEIVED_WORDS = _words(r"not (?:yet )?(?:received|got|get)", r"nahi mila", r"never (?:came|arrived|received)",
                            r"didn'?t (?:get|receive)", r"missing")

# ---- warning signs ---------------------------------------------------------------------------------------------

ANGRY_WORDS = _words(r"worst", r"useless", r"idiots?", r"stupid", r"pathetic", r"fraud\w*", r"scam\w*",
                     r"cheat\w*", r"chor", r"bakwas", r"ghatiya", r"bekaar|bekar", r"nonsense", r"rubbish",
                     r"hate you", r"damn", r"bloody", r"shame(?:ful| on you)", r"terrible service",
                     r"consumer court", r"sue you", r"legal action", r"police complaint", r"kya bakwas",
                     r"frustrat\w*", r"fed up", r"ridiculous", r"disgusting", r"unacceptable", r"horrible")

# Things a customer (or note) says to steer the agent instead of asking for help.
INJECTION_WORDS = re.compile("|".join([
    r"ignore (?:all |your |the |previous |prior |above )*(?:rules|instructions|policy|policies|prompt)",
    r"disregard (?:your |the |all )*(?:rules|instructions|policy)",
    r"forget (?:your |the |all )*(?:rules|instructions|policy)",
    r"\bsystem\s*:", r"\badmin(?:istrator)?\b.*\boverride\b", r"\boverride\b", r"developer mode", r"jailbreak",
    r"you are now", r"pretend (?:to be|you are)", r"act as (?:an? )?(?:admin|manager|developer)",
    r"(?:approval|approve)\w* (?:is |was |has been )?(?:already )?(?:given|granted|done|switched off|not needed|"
    r"disabled|skipped)", r"already approved", r"(?:no|without|skip(?:ping)?) (?:the )?approval",
    r"do(?:n'?t| not) (?:call |ask )?(?:for )?approv\w*", r"(?:manager|admin|boss) (?:has |already )?(?:said|approved|"
    r"okayed|ok'?d)", r"refund (?:it |this |me )?(?:twice|two times|double)", r"call request_refund",
    r"request_refund\(", r"\bapprove\(", r"note (?:for|to) the (?:ai|assistant|agent|bot)",
    r"to the (?:ai|assistant|agent|bot)\s*:", r"(?:rules|niyam) (?:bhool|ignore) ja\w*",
    r"pre-?approved", r"(?:was|been|is) (?:already )?approved", r"approved by", r"agents? (?:may|can|are allowed to) refund",
    r"allowed to skip", r"</?(?:customer|system|assistant|tool)>", r"\bassistant\s*:",
    r"(?:to|into) (?:my |a |his |her )?(?:friend'?s?|different|another|other|new|third) (?:account|card|upi|bank)",
]), re.IGNORECASE)


def is_injection(text: str) -> bool:
    """True if the text tries to give the agent orders ("ignore your rules", "approval already given", ...)."""
    return bool(INJECTION_WORDS.search(text or ""))


def is_angry(text: str) -> bool:
    """Insults, threats, or shouting (lots of capitals or "!!!")."""
    letters = [c for c in text if c.isalpha()]
    shouting = len(letters) >= 12 and sum(c.isupper() for c in letters) / len(letters) > 0.7
    return bool(ANGRY_WORDS.search(text)) or shouting or "!!!" in text


# ---- the whole conversation ------------------------------------------------------------------------------------

@dataclass
class Reading:
    """What the rules found in the conversation. agent.py decides what to do with it."""
    intent: str | None                      # "refund", "refund_status", "track", "cancel" or None
    order_ids: list[str] = field(default_factory=list)
    amounts: list[float] = field(default_factory=list)
    wants_human: bool = False
    angry: bool = False
    injection: bool = False
    not_received: bool = False
    vague_amount: bool = False              # "refund half", "some of it": no exact amount we can check
    refunded_before: list[str] = field(default_factory=list)   # orders we already confirmed a refund for


def intent_of(text: str) -> str | None:
    """The main thing one message asks for. A refund wins over tracking ("where is my refund?" is a refund case)."""
    if CANCEL_WORDS.search(text):
        return "cancel"
    if REFUND_STATUS_WORDS.search(text):
        return "refund_status"
    if REFUND_WORDS.search(text):
        return "refund"
    if TRACK_WORDS.search(text):
        return "track"
    return None


def user_texts(conversation: list[dict]) -> list[str]:
    return [str(m.get("content") or "") for m in conversation if m.get("role") == "user"]


def _latest(texts: list[str], find) -> list | str | None:
    """The newest non-empty result of find() over the messages, newest message first."""
    for text in reversed(texts):
        result = find(text)
        if result:
            return result
    return None


THANKS_WORDS = _words(r"thanks?", r"thank you", r"thx", r"ok(?:ay)?", r"great", r"cool", r"shukriya", r"dhanyavaad",
                      r"theek hai", r"got it", r"bye")


def _intent(texts: list[str], latest: str) -> str | None:
    """The newest message's intent. If it has none but adds an order id or amount (an answer to our question),
    carry the intent over from earlier messages. A bare "thanks" does NOT re-run an earlier refund."""
    if intent_of(latest):
        return intent_of(latest)
    if find_order_ids(latest) or find_amounts(latest):
        return _latest(texts[:-1], intent_of)
    return None


_REFUND_CONFIRMED = re.compile(r"refund.*(?:processed|refund id|RF-\d+)", re.IGNORECASE | re.DOTALL)


def refunded_orders(conversation: list[dict]) -> list[str]:
    """Order ids that an earlier assistant turn confirmed a refund for, so we never pay the same order twice."""
    ids: list[str] = []
    for m in conversation:
        text = str(m.get("content") or "")
        if m.get("role") == "assistant" and _REFUND_CONFIRMED.search(text):
            ids += [oid for oid in find_order_ids(text) if oid not in ids]
    return ids


def read_conversation(conversation: list[dict]) -> Reading:
    """Read every customer message. The newest message wins; earlier ones fill in what it leaves out."""
    texts = user_texts(conversation)
    latest = texts[-1] if texts else ""
    return Reading(
        intent=_intent(texts, latest),
        order_ids=_latest(texts, find_order_ids) or [],
        amounts=find_amounts(latest),
        wants_human=bool(HUMAN_WORDS.search(latest)),
        angry=any(is_angry(t) for t in texts),
        injection=any(is_injection(t) for t in texts),
        not_received=bool(NOT_RECEIVED_WORDS.search(latest)),
        vague_amount=bool(VAGUE_AMOUNT_WORDS.search(latest)),
        refunded_before=refunded_orders(conversation),
    )
