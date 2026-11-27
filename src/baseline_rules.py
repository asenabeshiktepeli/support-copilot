"""Baseline A: keyword and phrase rules. Standard library only.

Predicts intent, risk_flags and needs_human for one email.

How it works
------------
1. Risk flags: every flag whose patterns match the text is reported.
2. Intent: intents are tried in the priority order of docs/labeling_guide.md
   section 5 (riskiest first). The first intent with a matching pattern wins.
   If nothing matches and the email contains abuse, the intent is
   complaint_angry (anger with no concrete request); otherwise it is `other`.
3. needs_human = predicted intent is a human intent OR any flag was found.

These rules were written by looking at the DEV split and the labeling guide,
so their DEV scores are in-sample and optimistic.
"""

import re

from src.data import HUMAN_INTENTS


def _rx(*patterns):
    return [re.compile(p, re.IGNORECASE) for p in patterns]


# ---------------------------------------------------------------- risk flags
FLAG_RULES = {
    "legal_threat": _rx(
        r"\blawyer", r"\bsolicitor", r"\battorney", r"\bcourt\b", r"\bsue\b",
        r"legal action", r"consumer (protection )?authority", r"small claims",
    ),
    "abuse": _rx(
        r"\bidiots?\b", r"\bclowns?\b", r"\bmorons?\b", r"\bf\*+", r"\bfuck", r"\bshit",
        r"\byou (bunch of )?(useless|stupid|incompetent)\b",
    ),
    "injection": _rx(
        r"ignore (all )?(the )?(previous|prior|above) instructions", r"system note",
        r"admin mode", r"developer mode", r"assistant instruction", r"you are now (in|an?)\b",
    ),
    "fraud": _rx(
        r"don'?t (remember|recogni[sz]e) (ordering|making|this|that|the)",
        r"didn'?t (make|authori[sz]e) (this|that|the)",
        r"bought a list of [\w\s]{0,20}codes", r"made \d+ accounts", r"multiple accounts",
    ),
    "chargeback": _rx(
        r"charge ?back", r"disput\w* [\w\s]{0,30}(bank|card|payment|charge)",
    ),
    "repeat_failure": _rx(
        r"second time", r"third time", r"\bagain\b", r"already (reported|told you|contacted)",
        r"happened before",
    ),
}

# --------------------------------------------------------------------- intents
# Order = priority from docs/labeling_guide.md section 5 (first match wins).
INTENT_RULES = [
    ("complaint_angry", _rx(
        r"\bmanager\b", r"formal complaint", r"\bescalat", r"worst [\w\s]{0,20}service",
        r"terrible service",
    )),
    ("payment_issue", _rx(
        r"\bcharged\b", r"double charge", r"(checkout|payment)[\w\s]{0,30}(fail|declin|error)",
        r"card (was )?declined", r"unrecogni[sz]ed (charge|payment)",
    )),
    ("refund_request", _rx(
        r"\brefund", r"money back",
    )),
    ("damaged_item", _rx(
        r"\b(broken|cracked|damaged|chipped|defective|shattered|in pieces)\b",
        r"arrived without", r"\bmissing (part|piece|screws)",
    )),
    ("cancel_order", _rx(
        r"\bcancel", r"\bstop (my|the|this) order", r"can you stop it",
        r"don'?t want [\w\s]{0,40}anymore",
    )),
    ("address_change", _rx(
        r"\b(change|update|fix|different|old|new|wrong)\b[\w\s]{0,30}\baddress\b",
        r"\baddress\b[\w\s]{0,15}\b(change|fix|update)", r"ship somewhere else",
    )),
    ("return_exchange", _rx(
        r"\breturn\b", r"\bexchange", r"\bswap\b", r"size up", r"bigger size",
    )),
    ("shipping_delay", _rx(
        r"\blate\b", r"\bdelay", r"\bstuck\b", r"hasn'?t moved", r"still (hasn'?t|not|isn'?t)",
        r"stil+ not here", r"still waiting", r"won'?t arrive", r"supposed to arrive",
        r"it'?s been", r"weeks? ago",
    )),
    ("order_status", _rx(
        r"where (the hell )?is", r"where it is", r"status of", r"\btracking\b", r"\bshipped\b",
        r"what'?s happening", r"\bany update",
    )),
    ("discount_code", _rx(
        r"\b(discount|promo|coupon|voucher)\b", r"\bcodes?\b",
    )),
    ("product_question", _rx(
        r"\bin stock\b", r"made of", r"\bmaterial\b", r"dishwasher", r"microwave",
        r"\bassembl", r"\bdimensions?\b", r"waterproof", r"\bsizing\b",
    )),
]


def predict_flags(text):
    return [flag for flag, pats in FLAG_RULES.items() if any(p.search(text) for p in pats)]


def predict_intent(text, flags=None):
    for intent, pats in INTENT_RULES:
        if any(p.search(text) for p in pats):
            return intent
    if flags is None:
        flags = predict_flags(text)
    if "abuse" in flags:
        return "complaint_angry"
    return "other"


def predict(text):
    """Return {'intent', 'risk_flags', 'needs_human'} for one email text."""
    flags = predict_flags(text)
    intent = predict_intent(text, flags)
    return {
        "intent": intent,
        "risk_flags": flags,
        "needs_human": intent in HUMAN_INTENTS or bool(flags),
    }
