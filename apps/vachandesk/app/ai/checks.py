"""Checking an AI answer. Pure functions, shared by every provider and trusting none."""
import json
import re
import unicodedata

from . import AiError

MAX_ANSWER = 64 * 1024
MAX_REQUESTS = 5
TITLE, DETAILS, MESSAGE = 120, 1000, 600
MIN_QUOTE = 8
VERDICTS = ("extra", "included", "not_sure")
KEYS = {"title", "details", "message", "verdict", "quote"}
JOINERS = "\u200c\u200d"  # Hindi needs them; every other invisible character goes


def _nfc(text):
    return unicodedata.normalize("NFC", text)


# ---- the shape ---------------------------------------------------------------

def tidy(value, limit, multiline=False):
    """One string of the answer, or None. Control and direction-changing characters go."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise AiError("bad_answer")
    kept = []
    for char in value.replace("\r\n", "\n"):
        kind = unicodedata.category(char)
        if char in "\n\r\t" or kind in ("Zl", "Zp"):
            kept.append("\n" if multiline and char != "\t" else " ")
        elif kind not in ("Cc", "Cs", "Cf") or char in JOINERS:
            kept.append(char)
    text = "".join(kept).strip()
    if len(text) > limit:
        raise AiError("bad_answer")
    return text or None


def parse(raw):
    """(requests, more) from the raw JSON text. Anything but exactly the shape is bad_answer."""
    if not isinstance(raw, str) or len(raw.encode("utf-8", "replace")) > MAX_ANSWER:
        raise AiError("bad_answer")
    try:
        answer = json.loads(raw)
    except (ValueError, RecursionError):
        raise AiError("bad_answer") from None
    if not (isinstance(answer, dict) and set(answer) == {"requests", "more"}
            and isinstance(answer["more"], bool) and isinstance(answer["requests"], list)
            and len(answer["requests"]) <= MAX_REQUESTS):
        raise AiError("bad_answer")
    found = []
    for one in answer["requests"]:
        if not (isinstance(one, dict) and set(one) == KEYS and one["verdict"] in VERDICTS):
            raise AiError("bad_answer")
        request = {"title": tidy(one["title"], TITLE),
                   "details": tidy(one["details"], DETAILS, multiline=True),
                   "message": tidy(one["message"], MESSAGE, multiline=True),
                   "verdict": one["verdict"],
                   "quote": tidy(one["quote"], DETAILS, multiline=True)}
        if request["title"] is None:
            raise AiError("bad_answer")
        found.append(request)
    return found, answer["more"]


# ---- the scope quote ---------------------------------------------------------

def _folded(text):
    return " ".join(_nfc(text).casefold().split())


def scope_lines(text):
    return [line.strip() for line in (text or "").split("\n") if line.strip()]


def match_scope(verdict, quote, included, not_included):
    """(verdict, our own line, which list), or ("not_sure", None, None). The quote must be long
    enough and lie inside one line of the project's current lists; "included" must quote the
    included list."""
    wanted = _folded(quote or "")
    if verdict != "not_sure" and len(wanted) >= MIN_QUOTE:
        lists = [("included", included)]
        if verdict == "extra":
            lists.append(("not_included", not_included))
        for name, text in lists:
            for line in scope_lines(text):
                if wanted in _folded(line):
                    return verdict, line, name
    return "not_sure", None, None


# ---- amounts: AI never sets a price ------------------------------------------

_NUMBER = r"\d+(?:[,.]\d+)*"
_WORDS = _nfc(r"rupees?|rupaye|rupay|inr|rs|thousands?|hazaar|hazar|lakhs?|lacs?"
              r"|रुपये|रुपए|रूपये|रुपया|रुपयों|रु|हज़ार|हजार|लाख")
# A word must end there; Devanagari vowel signs count as part of a word.
_END = r"(?![^\W\d_]|[\u0900-\u0963])"
_AMOUNT = re.compile(
    rf"(?:[₹$€£]|(?<![^\W\d_])(?:{_WORDS}){_END}\.?)\s*[:=]?\s*{_NUMBER}(?:\s*/-)?"
    rf"|{_NUMBER}\s*(?:[₹$€£]|/-|(?:-\s*)?(?:k|{_WORDS}){_END})",
    re.IGNORECASE)
_BARE = re.compile(rf"(?<![A-Za-z\d])(?<!\d[,.])({_NUMBER})")
_UNIT = re.compile(rf"\s*-?\s*(?:px|words?|mb){_END}", re.IGNORECASE)
_SENTENCE_END = re.compile(r"(?<=[.!?।])\s+|\n+")


def amounts(text):
    """Where the amounts are: [(start, end)]. A number next to a money mark, or any other number
    of three or more digits that is not a year or a size."""
    spans = [match.span() for match in _AMOUNT.finditer(text)]
    for match in _BARE.finditer(text):
        number = match.group(1)
        if sum(c.isdigit() for c in number) < 3:
            continue
        if number.isdigit() and len(number) == 4 and 2000 <= int(number) <= 2099:
            continue
        if not _UNIT.match(text, match.end()):
            spans.append(match.span())
    return spans


def without_amounts(text):
    """(text with every sentence that holds an amount left out, whether any was)."""
    if text is None:
        return None, False
    text = _nfc(text)
    spans = amounts(text)
    if not spans:
        return text, False
    kept, start, gap = [], 0, ""
    for end, resume in [*((m.start(), m.end()) for m in _SENTENCE_END.finditer(text)),
                        (len(text), len(text))]:
        if not any(a < end and b > start for a, b in spans):
            kept.append((gap if kept else "") + text[start:end])
        gap = "\n" if "\n" in text[end:resume] else " "
        start = resume
    return "".join(kept).strip() or None, True


_CONTACT = re.compile(
    r"://|\bwww\.|\S@\S"
    r"|\b[a-z0-9-]+\.(?:com|in|org|net|io|co|me|app|info|biz|xyz|link|ly)\b"
    r"|\d(?:[\s().+-]*\d){7,}", re.IGNORECASE)


def holds_contact(text):
    """A link, email address or phone number."""
    return bool(_CONTACT.search(text))


def clean_request(request, removed_title):
    """The request with every amount left out, and a covering message that holds no link or
    contact. `amount_removed` says an amount went."""
    title, details, message = request["title"], request["details"], request["message"]
    title_had = bool(amounts(_nfc(title)))
    details, details_had = without_amounts(details)
    message_had = bool(message) and bool(amounts(_nfc(message)))
    if message_had or (message and holds_contact(message)):
        message = None
    return {**request, "title": removed_title if title_had else title, "details": details,
            "message": message, "amount_removed": int(title_had or details_had or message_had)}
