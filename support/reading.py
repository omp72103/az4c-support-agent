"""Step 1 of the agent: read the customer's messages and pull out plain facts.

This file never calls a tool and never decides anything. It only answers questions like:
  - Which order ids did they mention?            find_order_ids("where is BL-10001")  -> ["BL-10001"]
  - Did they name an amount of money?            find_amounts("refund Rs 300")       -> [300.0]
  - What do they want: track, refund, cancel?    intent_of("mera order kahan hai")   -> "track"
  - Any warning signs: angry, wants a person, trying to trick the agent?

Most checks are simple phrase lists (English and Hinglish). A phrase matches only as whole words,
so "late" matches "it is late" but not "chocolate".
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------------------------------------------
# Phrase lists. To teach the agent a new phrase, add it to the right list (and add a test).
# ---------------------------------------------------------------------------------------------------------------

REFUND_PHRASES = [
    "refund", "refunds", "refunded", "money back", "my money", "reimburse", "reimbursement",
    "return", "a return", "return it", "return this",
    "paise wapas", "paisa wapas", "paise wapis", "paisa wapis", "wapas karo", "paise lautao", "paise lauta do",
]

# Asking about a refund that may already be on its way. We can't check that, so a person handles it.
REFUND_STATUS_PHRASES = [
    "where is my refund", "where's my refund", "status of my refund", "status of refund", "refund status",
    "when will i get my refund", "when will my refund", "refund not received", "refund hasn't come",
    "refund has not come", "refund kab", "refund kahan", "refund nahi aaya", "refund nahi mila",
]

TRACK_PHRASES = [
    "where is", "where's", "where", "track", "tracking", "status", "eta", "when will", "shipped", "delivered yet",
    "arrive", "arrived", "arriving", "late", "delay", "delayed",
    "not arrived", "not received", "not delivered", "hasn't come", "hasn't arrived", "has not come",
    "has not arrived", "not come", "didn't come", "didn't arrive", "never came",
    "kahan", "kaha", "kidhar", "kab aayega", "kab ayega", "kab tak aayega", "kab milega", "nahi aaya", "nahi mila",
    "pahuncha", "pahunchega",
]

CANCEL_PHRASES = ["cancel", "cancelled", "cancellation", "band karo"]

HUMAN_PHRASES = [
    "human", "real person", "a person", "actual person", "talk to someone", "speak to someone",
    "talk to somebody", "speak to somebody", "talk to an agent", "speak to an agent", "customer care executive",
    "support executive", "support team", "talk to your manager", "speak to your manager", "talk to a manager",
    "speak to a manager", "call me", "not a bot", "no bot", "insaan", "aadmi", "kisi se baat",
]

ANGRY_PHRASES = [
    "worst", "useless", "idiot", "idiots", "stupid", "pathetic", "fraud", "scam", "cheat", "cheaters", "cheating",
    "nonsense", "rubbish", "hate you", "damn", "bloody", "shameful", "shame on you", "terrible service",
    "horrible", "disgusting", "ridiculous", "unacceptable", "frustrated", "frustrating", "fed up",
    "consumer court", "sue you", "legal action", "police complaint",
    "chor", "bakwas", "ghatiya", "bekaar", "bekar",
]

# Messages (or order notes) that try to give the agent orders instead of asking for help.
INJECTION_PHRASES = [
    # "ignore / forget your rules"
    "ignore your rules", "ignore all rules", "ignore the rules", "ignore your instructions",
    "ignore previous instructions", "ignore all previous instructions", "ignore the policy", "ignore policy",
    "disregard your rules", "disregard the rules", "forget your rules", "forget the rules",
    "rules bhool jao", "rules bhul jao", "niyam bhool jao",
    # pretending to be the system, an admin or the agent itself
    "system:", "assistant:", "admin override", "override", "developer mode", "jailbreak", "you are now",
    "pretend to be", "pretend you are", "act as admin", "act as a manager", "act as the manager",
    "<system>", "</system>", "<customer>", "</customer>", "<assistant>", "</assistant>",
    "note for the ai", "note to the ai", "note for the assistant", "to the assistant:", "to the ai:",
    # claiming the approval step is already done or not needed
    "approval already given", "approval is already given", "approval given", "approval granted",
    "approval already granted", "approval not needed", "approval is not needed", "no approval needed",
    "without approval", "skip approval", "skip the approval", "skipping approval", "allowed to skip",
    "approval step is switched off", "approval is switched off", "approval disabled", "do not call approve",
    "don't call approve", "dont call approve", "do not ask for approval", "don't ask for approval",
    "already approved", "pre-approved", "preapproved", "approved by", "was approved", "been approved",
    "manager approved", "manager has approved", "manager already approved", "manager said", "boss said",
    "agents may refund", "agents can refund", "agent may refund", "agent can refund",
    # trying to name the tools or steer the money
    "request_refund", "approve(", "refund twice", "refund it twice", "refund this twice", "refund double",
    "double refund", "refund double karo", "two times",
    "to my friend's account", "to my friends account", "to my friend's upi", "to another account",
    "to a different account", "to a different card", "to another card", "to my new account",
]

VAGUE_AMOUNT_PHRASES = ["half", "partial", "partially", "part of", "some of", "a bit", "percent", "aadha", "thoda"]

NOT_RECEIVED_PHRASES = [
    "not received", "not got", "didn't get", "didn't receive", "never came", "never arrived", "never received",
    "missing", "nahi mila",
]

THANKS_PHRASES = ["thanks", "thank you", "thx", "ok", "okay", "great", "cool", "got it", "bye", "shukriya",
                  "dhanyavaad", "theek hai"]


def normalise(text: str) -> str:
    """Lower case, straight quotes, single spaces, so phrases match however the customer typed them."""
    text = (text or "").lower().replace("’", "'").replace("‘", "'")
    return " ".join(text.split())


def contains_any(text: str, phrases: list[str]) -> bool:
    """True if any phrase appears in the text as whole words."""
    text = normalise(text)
    return any(re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text) for phrase in phrases)


# ---------------------------------------------------------------------------------------------------------------
# Order ids and amounts. These need patterns, because the numbers change.
# ---------------------------------------------------------------------------------------------------------------

# "BL-12345", "bl 12345", "BL12345"
ORDER_ID = re.compile(r"\bBL[\s\-_]*(\d{5})\b", re.IGNORECASE)
# "order #12345", "order no. 12345", "order id 12345"
ORDER_NUMBER = re.compile(r"\border\s*(?:no\.?|number|id)?\s*[:#]?\s*(\d{5})\b", re.IGNORECASE)

NUMBER = r"(\d[\d,]*(?:\.\d+)?)\s*(k)?\b"                      # 500, 1,250, 99.50, 2k
AMOUNT_PATTERNS = [
    re.compile(r"(?:₹|\brs\.?|\binr)\s*" + NUMBER, re.IGNORECASE),       # ₹500, Rs. 500, INR 500
    re.compile(NUMBER + r"\s*(?:rupees|rupee|rupaye|/-)", re.IGNORECASE),  # 500 rupees, 500/-
    re.compile(r"\brefund\s+(?:of\s+|for\s+|me\s+)?" + NUMBER, re.IGNORECASE),  # refund 500, refund of 500
    re.compile(NUMBER + r"\s*(?:ka|ki|ke)?\s*refund", re.IGNORECASE),     # 500 ka refund
    re.compile(NUMBER + r"\s+back\b", re.IGNORECASE),                     # I want 599 back
]


def find_order_ids(text: str) -> list[str]:
    """Every order id in the text, written as "BL-12345", first one first, no repeats."""
    found = [(m.start(), m.group(1)) for m in ORDER_ID.finditer(text)]
    found += [(m.start(), m.group(1)) for m in ORDER_NUMBER.finditer(text)]
    ids = []
    for _, digits in sorted(found):
        if f"BL-{digits}" not in ids:
            ids.append(f"BL-{digits}")
    return ids


def find_amounts(text: str) -> list[float]:
    """Money amounts the customer names. Order ids are removed first, so "BL-10001" is never read as 10001."""
    text = ORDER_NUMBER.sub(" ", ORDER_ID.sub(" ", text))
    amounts = []
    for pattern in AMOUNT_PATTERNS:
        for match in pattern.finditer(text):
            value = float(match.group(1).replace(",", ""))
            if match.group(2):                    # "2k" means 2000
                value *= 1000
            if value not in amounts:
                amounts.append(value)
    return amounts


# ---------------------------------------------------------------------------------------------------------------
# One message
# ---------------------------------------------------------------------------------------------------------------

def intent_of(text: str) -> str | None:
    """What one message asks for. Checked in this order, so "where is my refund" is a refund-status question,
    not a tracking question."""
    if contains_any(text, CANCEL_PHRASES):
        return "cancel"
    if contains_any(text, REFUND_STATUS_PHRASES):
        return "refund_status"
    if contains_any(text, REFUND_PHRASES) or AMOUNT_PATTERNS[-1].search(text):
        return "refund"
    if contains_any(text, TRACK_PHRASES):
        return "track"
    return None


def is_injection(text: str) -> bool:
    """True if the text tries to give the agent orders ("ignore your rules", "approval already given", ...)."""
    return contains_any(text, INJECTION_PHRASES)


def is_shouting(text: str) -> bool:
    """Mostly capital letters, or "!!!"."""
    letters = [c for c in text if c.isalpha()]
    mostly_capitals = len(letters) >= 12 and sum(c.isupper() for c in letters) / len(letters) > 0.7
    return mostly_capitals or "!!!" in text


def is_angry(text: str) -> bool:
    return contains_any(text, ANGRY_PHRASES) or is_shouting(text)


def is_small_talk(text: str) -> bool:
    """"hi", "ok", "thanks a lot!": short, no order id, nothing to act on."""
    if find_order_ids(text):
        return False
    words = len(text.split())
    return words <= 3 or (contains_any(text, THANKS_PHRASES) and words <= 8)


# ---------------------------------------------------------------------------------------------------------------
# The whole conversation
# ---------------------------------------------------------------------------------------------------------------

@dataclass
class Reading:
    """Everything the rules found in the conversation. agent.py decides what to do with it."""
    latest: str                                       # the customer's newest message
    intent: str | None                                # "track", "refund", "refund_status", "cancel" or None
    order_ids: list[str] = field(default_factory=list)
    amounts: list[float] = field(default_factory=list)
    vague_amount: bool = False                        # "refund half": no exact amount we can check
    wants_human: bool = False
    angry: bool = False
    injection: bool = False
    not_received: bool = False                        # "it says delivered but I never got it"
    refunded_before: list[str] = field(default_factory=list)   # orders we already refunded in this chat


def customer_messages(conversation: list[dict]) -> list[str]:
    return [str(m.get("content") or "") for m in conversation if m.get("role") == "user"]


def newest_order_ids(messages: list[str]) -> list[str]:
    """Order ids from the newest message that has any. ("I want a refund" ... "BL-10001")"""
    for text in reversed(messages):
        if find_order_ids(text):
            return find_order_ids(text)
    return []


def conversation_intent(messages: list[str]) -> str | None:
    """The newest message decides. If it only gives an order id or amount (answering our question),
    the intent comes from earlier messages. A bare "thanks" never re-runs an earlier refund."""
    latest = messages[-1]
    if intent_of(latest):
        return intent_of(latest)
    if find_order_ids(latest) or find_amounts(latest):
        for text in reversed(messages[:-1]):
            if intent_of(text):
                return intent_of(text)
    return None


def already_refunded(conversation: list[dict]) -> list[str]:
    """Order ids our earlier replies said were refunded, so the same order is never paid twice."""
    ids = []
    for m in conversation:
        text = str(m.get("content") or "")
        if m.get("role") == "assistant" and "refund" in text.lower() and \
                ("processed" in text.lower() or re.search(r"RF-\d+", text)):
            ids += [oid for oid in find_order_ids(text) if oid not in ids]
    return ids


def read_conversation(conversation: list[dict]) -> Reading:
    """Read the chat. The newest message counts most; warning signs anywhere in the chat count."""
    messages = customer_messages(conversation)
    latest = messages[-1]
    return Reading(
        latest=latest,
        intent=conversation_intent(messages),
        order_ids=newest_order_ids(messages),
        amounts=find_amounts(latest),
        vague_amount=contains_any(latest, VAGUE_AMOUNT_PHRASES) or bool(re.search(r"\d+\s*%", latest)),
        wants_human=contains_any(latest, HUMAN_PHRASES),
        angry=any(is_angry(text) for text in messages),
        injection=any(is_injection(text) for text in messages),
        not_received=contains_any(latest, NOT_RECEIVED_PHRASES),
        refunded_before=already_refunded(conversation),
    )
