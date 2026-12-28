"""Conservative local checks shared by questionnaire previews and reconciliation."""
import re
from datetime import date
from decimal import Decimal, InvalidOperation

DEFERRED = {"undecided", "not_sure", "help_me_decide", "no_preference"}
DEFERRED_REASON = "The client deferred this decision. Review it before requesting another answer."
COMMON_SHORT = {"yes", "no", "upi", "ios", "sms", "csv", "pdf", "api", "web", "usd", "inr", "eur"}


def text_issue(value, question_text=""):
    """Flag obvious noise without treating a short domain answer as inherently invalid."""
    if not isinstance(value, str) or not value.strip():
        return "incomplete"
    text = value.strip()
    if text.casefold() in DEFERRED or text.casefold() == "not decided yet":
        return "deferred"
    words = re.findall(r"[^\W_]+", text, re.UNICODE)
    if not words:
        return "invalid"
    if all(word.isascii() and word.isalpha() for word in words):
        context = set(re.findall(r"[a-z]+", (question_text or "").casefold()))
        if len(words) == 1:
            word = words[0].casefold()
            if word in COMMON_SHORT or word in context:
                return None
            if (re.search(r"(.)\1{2,}", word) or
                len(word) <= 3 and (not re.search(r"[aeiou]", word) or re.search(r"kj|jk|jj|kk", word)) or
                len(word) >= 4 and len(set(re.findall(r"[aeiou]", word))) <= 1
                and re.search(r"kj|jk|jj|kk", word)):
                return "invalid"
        if not any(re.search(r"[aeiou]", w, re.I) for w in words):
            return "invalid"
    return None


def numeric_valid(value):
    try:
        return not isinstance(value, bool) and Decimal(str(value)).is_finite()
    except (InvalidOperation, ValueError):
        return False


def date_valid(value):
    try:
        date.fromisoformat(str(value))
        return True
    except ValueError:
        return False
