"""Keyword and date rules, used without a language model or when the model fails."""

import re
from datetime import date

MONTHS = {
    name: number
    for number, names in enumerate(
        ("january jan", "february feb", "march mar", "april apr", "may", "june jun", "july jul", "august aug",
         "september sept sep", "october oct", "november nov", "december dec"), 1
    )
    for name in names.split()
}  # fmt: skip
MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))
DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
DAY_RANGE = re.compile(rf"\b{DAY}\s*(?:-|–|to|until)\s*{DAY}\s+({MONTH})\b(?:\s+(\d{{4}}))?", re.I)
MONTH_RANGE = re.compile(rf"\b({MONTH})\s+{DAY}\s*(?:-|–|to|until)\s*{DAY}\b(?:,?\s+(\d{{4}}))?", re.I)
DAY_MONTH = re.compile(rf"\b{DAY}\s+(?:of\s+)?({MONTH})\b(?:,?\s+(\d{{4}}))?", re.I)
MONTH_DAY = re.compile(rf"\b({MONTH})\s+{DAY}\b(?:,?\s+(\d{{4}}))?", re.I)
GUESTS = re.compile(r"\b(\d{1,2})\s+(?:guests?|people|persons?|adults?|of us)\b", re.I)

LOCKED_OUT = re.compile(
    r"\block(?:ed)? (?:(?:my|our)sel(?:f|ves) |me |us )?out\b|"
    r"\b(?:can'?t|cannot|can not|couldn'?t|unable to) (?:get in(?:side)?\b(?! touch| contact)|open the (?:front )?door)",
    re.I,
)
# Mentions of fire, smoke and gas that are not an emergency. They are removed before looking for one.
_SAFETY_EQUIPMENT = r"(?:fire|smoke|gas|carbon monoxide) (?:alarm|detector|extinguisher|escape|exit)s?"
HARMLESS = re.compile(
    r"\bfire ?(?:place|pit|works?|wood)s?\b|\bwood[- ]burning\b|\bsmoke[- ]free\b|"
    rf"\b(?:is|are) there (?:a |an |any )?{_SAFETY_EQUIPMENT}|\bhave (?:a |an |any )?{_SAFETY_EQUIPMENT}|"
    r"\b(?:can|may|could|to|don'?t|do) (?:we |i |you |guests |people )?smoke\b|\bis smoking (?:allowed|ok|okay|permitted)\b",
    re.I,
)
URGENT = re.compile(
    r"\bgas\b[^.!?\n]{0,60}\b(?:leak|smell|odou?r|hiss)|\b(?:leak|smell|odou?r|hiss)\w*[^.!?\n]{0,60}\bgas\b|"
    r"\b(?:fire|flames?|smoke|burning|explo(?:ded|sion)|flood(?:s|ed|ing)?|burst|sparks?|sparking|carbon monoxide|"
    r"electric(?:al)? shock|electrocuted|ambulance|emergency)\b|\b(?:is|are|started|keeps?) smoking\b|"
    r"\bno (?:heating|heat|power|electricity)\b|\bpower (?:is |has gone )?(?:out|cut)\b|" + LOCKED_OUT.pattern,
    re.I,
)
FAULT = r"\bbroken|\bleak|not working|doesn'?t work|stopped working|no hot water|\brepair|blocked (?:sink|toilet|drain)"

GUEST_RULES = [
    ("maintenance", FAULT),
    ("housekeeping", r"\btowels?\b|\bclean(?:ing|er)\b|\b(?:please|can|could|need|want)\b[^.!?\n]{0,40}\bclean\b|\bnot (?:very )?clean\b|\bdirty\b|bed ?sheets|\blinen|housekeep|toilet paper|\brubbish|\btrash"),
    ("check_in", r"check(?:ing)?[ -]?(?:in|out)\b|access code|door code|entry code|\bkey ?(?:box|pad)|wi-?fi|password|\bget in\b|\barriv|\bdirections\b|\baddress\b"),
    ("booking_assistant", r"\bavailab|\bbook|\breserv|\bvacan|free (?:on|from|for|between)\b|\bstay (?:from|on|for)\b|\bextend"),
]  # fmt: skip
OWNER_RULES = [
    ("review_response", r"\breviews\b|\b(?:latest|last|newest|guest|new|this|the|unanswered)(?: guest)? review\b|review response"),
    ("inventory", r"\binventory|\bstock|\bsupplies\b|\breorder|running low"),
    ("revenue_analysis", r"\brevenue|\bincome|\bexpens|\bprofit|\boccupan|\bearn|\bspen[dt]\b"),
    ("maintenance", rf"\bmaintenance|\bfaults?\b|^\s*(?:please )?report (?:a|an|the|that)\b|{FAULT}"),
    ("revenue_analysis", r"\bpric(?:e|es|ing)\b|\breports?\b"),
    *GUEST_RULES,
]
GUEST_ACTION = re.compile(
    r"\b(?:i(?:'d| would) like to (?:book|reserve)|want to (?:book|reserve)|would like to (?:book|reserve)|"
    r"please (?:book|reserve)|can (?:i|we) (?:book|reserve)|"
    r"book (?:it|the|us|me|for|from)|reserve (?:it|the|us|me|for|from))",
    re.I,
)
POLITE = re.compile(r"^\s*(?:please|can you|could you|would you|will you)\b", re.I)
QUESTION = re.compile(
    r"^\s*(?:is|are|was|were|what|which|when|how|do|does|did|has|have|who|where|why|any|list|show|tell)\b|\?\s*$", re.I
)
OWNER_ACTION = re.compile(
    r"(?:^|[.,;!]\s*|\b(?:please|you|to|and)\s+)"
    r"(?:report\b(?!\s+(?:on|for)\b)|(?:log|raise|record|schedule|arrange|book|reserve|suggest|propose|adjust|create|add)\b|"
    rf"open (?:a|an|new)\b)|\bneed (?:a|an|another) (?:\w+ )?clean|{FAULT}",
    re.I,
)


def _plain(text: str) -> str:
    return text.replace("’", "'")


def is_urgent(text: str) -> bool:
    return bool(URGENT.search(HARMLESS.sub(" ", _plain(text))))


def is_locked_out(text: str) -> bool:
    return bool(LOCKED_OUT.search(_plain(text)))


def wants_action(text: str, audience: str) -> bool:
    """True for an instruction. An owner's question must never create a record."""
    text = _plain(text)
    if audience == "guest":
        return bool(GUEST_ACTION.search(text))
    if QUESTION.search(text) and not POLITE.search(text):
        return False
    return bool(OWNER_ACTION.search(text)) or is_urgent(text)


def _date(day: str, month: str, year: str | None, today: date) -> date | None:
    try:
        value = date(int(year) if year else today.year, MONTHS[month.lower()], int(day))
        return value.replace(year=value.year + 1) if not year and value < today else value
    except ValueError:
        return None


def find_dates(text: str, today: date) -> list[date]:
    """Return up to two dates in the order they appear."""
    found: list[date | None] = []
    for year, month, day in ISO_DATE.findall(text):
        try:
            found.append(date(int(year), int(month), int(day)))
        except ValueError:
            continue
    if not found and (match := DAY_RANGE.search(text)):
        first, last, month, year = match.groups()
        found = [_date(first, month, year, today), _date(last, month, year, today)]
    if not found and (match := MONTH_RANGE.search(text)):
        month, first, last, year = match.groups()
        found = [_date(first, month, year, today), _date(last, month, year, today)]
    if not found:
        matches = [(m.start(), _date(m[1], m[2], m[3], today)) for m in DAY_MONTH.finditer(text)]
        matches = matches or [(m.start(), _date(m[2], m[1], m[3], today)) for m in MONTH_DAY.finditer(text)]
        found = [value for _, value in sorted(matches, key=lambda item: item[0])]
    return [value for value in found if value][:2]


def classify(text: str, audience: str) -> str:
    text = _plain(text)
    if audience == "guest" and is_urgent(text):
        return "maintenance"
    for agent, pattern in OWNER_RULES if audience == "owner" else GUEST_RULES:
        if re.search(pattern, text, re.I):
            return agent
    return "maintenance" if is_urgent(text) else "guest_communication"


def find_guests(text: str) -> int | None:
    match = GUESTS.search(text)
    return int(match.group(1)) if match else None
