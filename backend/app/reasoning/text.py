"""
Text helpers that treat Indic scripts correctly.

Python's \\w does not count combining vowel signs and viramas (the "ु" in "একটু", the "्" in
"हल्दी") as word characters, so plain \\w splits words written in Indian scripts apart.
WORD adds the Indic blocks (Devanagari through Malayalam, U+0900-U+0D7F).
"""

import re
import unicodedata

WORD = r"[\wऀ-ൿ]"
NOT_WORD_BEFORE = rf"(?<!{WORD})"
NOT_WORD_AFTER = rf"(?!{WORD})"
_STRIP = re.compile(r"[^\wऀ-ൿ\s.\-–]")


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def fold(text: str, keep: str = "") -> str:
    """Casefold, drop punctuation (keeping `.`, `-`, en dash), collapse spaces."""
    text = _STRIP.sub(" ", nfc(text).casefold())
    return " ".join(text.split())


def words(text: str) -> list[str]:
    return re.findall(rf"{WORD}+", nfc(text))


def contains_words(haystack: str, needle: str) -> bool:
    """`needle` occurs in `haystack` as whole words."""
    return re.search(NOT_WORD_BEFORE + re.escape(needle) + NOT_WORD_AFTER, haystack) is not None
