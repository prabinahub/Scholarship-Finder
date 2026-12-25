"""Helpers that clean what spiders collect.
These are plain functions with no web access, so they are easy to test."""

import re
from datetime import date

# Every character of the Nepali (Devanagari) script lives in this range.
DEVANAGARI = re.compile(r"[\u0900-\u097F]+")

# A few Nepali words we can safely turn into English before dropping the rest.
# Example: a title "UGC <Nepali for scholarship> <Nepali for notice>" becomes "UGC Scholarship Notice".
KNOWN_WORDS = {
    "छात्रवृत्ति": "Scholarship",
    "सूचना": "Notice",
    "आवेदन": "Application",
}

# A notice is a scholarship call if its title has one of these words...
POSITIVE_WORDS = ["scholarship", "fellowship", "stipend", "financial support", "छात्रवृत्ति"]

# ...and none of these. They mark results, interviews and renewals, which a new student cannot apply for.
NEGATIVE_WORDS = [
    # results and follow-ups: a student cannot apply to these
    "result", "merit list", "list of students", "list of selected", "interview",
    "renewal", "winner", "allotment", "award",
    # news about funds and agreements, not an open call
    "endowment", "partner", "memorandum", "agreement", "establish", "expands",
    # Nepali words for result / renewal / interview
    "नतिजा", "नविकरण", "नवीकरण", "अन्तर्वार्ता",
]


def to_english(text):
    """Keep the English part of a title. Known Nepali words become English; all other Nepali is dropped."""
    if not text:
        return ""
    for nepali, english in KNOWN_WORDS.items():
        text = text.replace(nepali, english)
    text = DEVANAGARI.sub(" ", text)          # drop every remaining Nepali word
    text = re.sub(r"\(\s*\)", " ", text)      # brackets left empty after the drop
    text = re.sub(r"\s+", " ", text)          # many spaces become one
    return text.strip(" -–:,.")


def has_english(text):
    """True if the title has real English words. A title that was Nepali-only has none, so we skip it."""
    english_part = DEVANAGARI.sub(" ", text or "")
    return len(re.findall(r"[A-Za-z]", english_part)) >= 8


def is_scholarship_call(title):
    """True if the title looks like a scholarship someone can apply for."""
    lowered = (title or "").lower()
    has_positive = any(word in lowered for word in POSITIVE_WORDS)
    has_negative = any(word in lowered for word in NEGATIVE_WORDS)
    return has_positive and not has_negative


def parse_date(text):
    """Read a date from text such as '2026-07-15' or '07/15/2026'. Returns a date, or None.
    Nepali-calendar (BS) years such as 2082 are left as None for now, rather than converted wrongly."""
    if not text:
        return None
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
    if match:
        year, month, day = map(int, match.groups())
    else:
        match = re.search(r"(\d{2})/(\d{2})/(\d{4})", text)   # month/day/year, as on the KU site
        if not match:
            return None
        month, day, year = map(int, match.groups())
    if year > 2050:        # a Nepali (BS) year, not a normal one
        return None
    try:
        return date(year, month, day)
    except ValueError:     # for example month 13
        return None
    
def remove_trailing_date(text):
    """KU titles end with a date, for example '... Batch 2026)  07/15/2026'. Cut that date off."""
    return re.sub(r"\s*\d{1,2}/\d{1,2}/\d{4}\s*$", "", text or "").strip()

def shorten(text, limit):
    """Shorten text to about 'limit' characters. Cut at a word, then add '...' so it never stops mid-word."""
    text = text or ""
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(" ,.;:") + "..."

def tidy_summary(text):
    """Remove leftovers from page text: address-like words (slug-with-many-hyphens) and a lone '#'."""
    text = re.sub(r"\S+(?:-\S+){3,}", "", text or "")   # e.g. application-form-scholarship-at-SoS-and-SoE
    text = re.sub(r"(?<!\S)#(?!\S)", "", text)           # a '#' standing alone
    return " ".join(text.split())                        # collapse extra spaces