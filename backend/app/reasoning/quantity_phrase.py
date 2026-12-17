"""
Classifies a spoken quantity phrase (playbook §6 step 5). It only reads the words: it never
turns them into grams. Classes follow the evidence hierarchy of playbook §5.1:

  standard_measure  "aadha kilo", "200 grams", "1 litre"       known unit, may be converted later
  utensil_measure   "do katori", "ek chammach", "2 cups"       household utensil, capacity unknown
  handful           "do mutthi", "a handful"                    no universal conversion
  pinch             "ek chutki", "a pinch"                       no universal conversion
  count             "do pyaaz", "3 cloves"                       number of pieces
  qualitative       "thoda sa", "to taste", "andaaz se"          never converted
  unknown           words we can't classify                     kept as spoken
"""

import re
from typing import Any

from app.reasoning.text import contains_words, fold, nfc

_NUMBER_WORDS: dict[str, float] = {
    # Hindi / Urdu / Bengali (romanised)
    "ek": 1, "ak": 1, "do": 2, "dui": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5,
    "chhe": 6, "che": 6, "chhoy": 6, "saat": 7, "sat": 7, "aath": 8, "aat": 8, "nau": 9, "noy": 9, "das": 10, "dus": 10,
    "aadha": 0.5, "adha": 0.5, "aadhi": 0.5, "adhi": 0.5, "aadh": 0.5, "dedh": 1.5, "derh": 1.5, "der": 1.5,
    "dhai": 2.5, "dhaai": 2.5, "arhai": 2.5, "aadhai": 2.5,
    # English
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "half": 0.5, "couple": 2,
    # Devanagari / Bengali script
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "आधा": 0.5, "आधी": 0.5, "डेढ़": 1.5, "ढाई": 2.5,
    "এক": 1, "দুই": 2, "তিন": 3, "চার": 4, "পাঁচ": 5, "আধা": 0.5, "দেড়": 1.5, "আড়াই": 2.5,
}  # fmt: skip

# unit word -> (class, normalised unit)
_UNITS: dict[str, tuple[str, str]] = {}
for words, cls, unit in [
    (["g", "gm", "gms", "gram", "grams", "gramme", "grammes", "ग्राम", "গ্রাম"], "standard_measure", "g"),
    (["kg", "kgs", "kilo", "kilos", "kilogram", "kilograms", "किलो", "কেজি"], "standard_measure", "kg"),
    (["ml", "millilitre", "millilitres", "milliliter", "milliliters"], "standard_measure", "ml"),
    (["l", "litre", "litres", "liter", "liters", "लीटर", "লিটার"], "standard_measure", "l"),
    (["tsp", "teaspoon", "teaspoons"], "utensil_measure", "tsp"),
    (["tbsp", "tablespoon", "tablespoons"], "utensil_measure", "tbsp"),
    (
        [
            "spoon",
            "spoons",
            "chammach",
            "chamach",
            "chamch",
            "chammuch",
            "chamuch",
            "chamche",
            "chamchi",
            "chamoch",
            "chamuch",
            "चम्मच",
            "চামচ",
        ],
        "utensil_measure",
        "spoon",
    ),
    (["cup", "cups", "kap", "कप", "কাপ"], "utensil_measure", "cup"),
    (["katori", "katoris", "katori", "bati", "bowl", "bowls", "कटोरी", "বাটি"], "utensil_measure", "katori"),
    (["glass", "glasses", "gilas", "गिलास", "গ্লাস"], "utensil_measure", "glass"),
    (["ladle", "ladles", "karchi", "kadchi", "करछी", "হাতা"], "utensil_measure", "ladle"),
    (["mutthi", "muththi", "muthi", "mutti", "mushti", "mutthi bhar", "handful", "handfuls", "मुट्ठी", "মুঠো", "মুঠি"], "handful", "handful"),
    (["chutki", "chutkiyan", "chimti", "chimte", "chitki", "pinch", "pinches", "चुटकी", "চিমটি"], "pinch", "pinch"),
]:
    for w in words:
        _UNITS[w] = (cls, unit)

_MEASURING = re.compile(r"\bmeasuring\b|नापने")
_QUALITATIVE = [
    "to taste", "as per taste", "swad anusar", "swaad anusaar", "swad anusaar", "swaad anusar", "swadanusar",
    "andaaz se", "andaz se", "andaza", "andaaza", "andaj", "as needed", "as required", "jitna chahiye", "jitna lage",
    "thoda", "thodi", "thora", "thori", "thoda sa", "zara", "jara", "little", "a bit", "bit", "some", "bahut", "zyada",
    "jyada", "kam", "enough", "a lot", "lots", "generous", "splash", "dash", "alpo", "olpo", "ektu", "kom", "beshi",
    "स्वादानुसार", "थोड़ा", "थोड़ी", "अंदाज़", "অল্প", "একটু",
]  # fmt: skip
_MULTIPLIERS = {
    "sau": 100,
    "sao": 100,
    "hundred": 100,
    "सौ": 100,
    "शो": 100,
    "শো": 100,
    "hazaar": 1000,
    "hazar": 1000,
    "thousand": 1000,
    "हज़ार": 1000,
}
_RANGE = re.compile(r"^(\d+(?:\.\d+)?)\s*(?:-|–|to|se)\s*(\d+(?:\.\d+)?)$")
_FRACTIONS = {"½": 0.5, "¼": 0.25, "¾": 0.75, "1/2": 0.5, "1/4": 0.25, "3/4": 0.75}


def _tokens(phrase: str) -> list[str]:
    text = nfc(phrase).casefold()
    for sym, val in _FRACTIONS.items():
        text = text.replace(sym, f" {val} ")
    text = re.sub(r"(\d)([^\d\s.])", r"\1 \2", text)  # "200g" -> "200 g"
    text = fold(text)
    return text.replace("-", " - ").replace("–", " - ").split()


def _number(tok: str) -> float | None:
    if re.fullmatch(r"\d+(?:\.\d+)?", tok):
        return float(tok)
    return _NUMBER_WORDS.get(tok)


def _amount(tokens: list[str]) -> tuple[dict[str, float] | None, int]:
    """Reads "do teen", "2-3", "2 to 3", "sawa do", "paune teen", "aadha" ... Returns (amount, index after it)."""
    for i, tok in enumerate(tokens):
        modifier = 0.0
        j = i
        if tok in ("sawa", "sava", "सवा"):
            modifier, j = 0.25, i + 1
        elif tok in ("paune", "pone", "पौने"):
            modifier, j = -0.25, i + 1
        if j >= len(tokens):
            continue
        first = _number(tokens[j])
        if first is None or (tokens[j] in ("a", "an") and j + 1 < len(tokens) and tokens[j + 1] in ("bit", "lot", "little")):
            continue
        if tokens[j] == "do" and j + 1 >= len(tokens) and j > 0:
            continue  # "daal do": a trailing "do" after other words is the verb "put", not "two"
        first += modifier
        k = j + 1
        if k < len(tokens) and tokens[k] in _MULTIPLIERS:  # "dhai sau" = 250, "do hazaar" = 2000
            first *= _MULTIPLIERS[tokens[k]]
            k += 1
        if k + 1 < len(tokens) and tokens[k] in ("-", "to", "se", "ya", "or") and _number(tokens[k + 1]) is not None:
            return {"min": first, "max": float(_number(tokens[k + 1]))}, k + 2  # type: ignore[arg-type]
        if k < len(tokens) and _number(tokens[k]) is not None and _number(tokens[k]) > first >= 1:  # "do teen" = 2-3
            return {"min": first, "max": float(_number(tokens[k]))}, k + 1  # type: ignore[arg-type]
        # "half" in "one and a half", "ek aur aadha"
        if k + 2 < len(tokens) and tokens[k] in ("and", "aur") and tokens[k + 1] in ("a", "half", "aadha"):
            return {"min": first + 0.5, "max": first + 0.5}, k + 3 if tokens[k + 1] == "a" else k + 2
        return {"min": first, "max": first}, k
    return None, 0


def _unit(tokens: list[str], phrase_folded: str) -> tuple[str, str] | None:
    for n in (2, 1):  # two-word units first ("mutthi bhar")
        for i in range(len(tokens) - n + 1):
            hit = _UNITS.get(" ".join(tokens[i : i + n]))
            if hit:
                return hit
    return None


# Words that name the piece being counted: "chaar kaliyan" is four cloves, not four garlics.
# "kali mirch" is black pepper, so kali followed by mirch is not a clove.
_PIECE_WORDS = [
    (re.compile(r"\b(kali|kaliyan|kaliyaan|kaliyon|kaliya|cloves?|pods?)\b(?!\s+mirch)"), "clove"),
    (re.compile(r"\b(patta|patte|patti|pattiyan|pattiyaan|leaf|leaves)\b"), "leaf"),
    (re.compile(r"\b(packets?|packet)\b"), "packet"),
    (re.compile(r"\b(tukda|tukde|tukdon|slices?)\b"), "piece"),
]


def _piece_word(folded: str) -> str:
    for pattern, name in _PIECE_WORDS:
        if pattern.search(folded):
            return name
    return "piece"


def classify_quantity(phrase: str | None) -> dict[str, Any]:
    """Classify the quantity words exactly as spoken. The phrase itself is always returned unchanged."""
    if not phrase or not phrase.strip():
        return {"phrase": None, "quantityClass": "none", "amount": None, "unit": None, "qualifiers": []}
    folded = " ".join(_tokens(phrase))
    tokens = folded.split()
    qualifiers = [q for q in _QUALITATIVE if contains_words(folded, fold(q))]
    amount, _ = _amount(tokens)
    unit = _unit(tokens, folded)

    if unit:
        cls, unit_name = unit
        if cls == "utensil_measure" and _MEASURING.search(folded):
            cls = "standard_measure"  # "ek measuring cup": capacity is standard
        if amount is None and cls in ("handful", "pinch", "utensil_measure", "standard_measure"):
            amount = {"min": 1.0, "max": 1.0} if not qualifiers else None
        result_class = cls
    elif amount is not None:
        result_class, unit_name = "count", _piece_word(folded)
    elif qualifiers:
        result_class, unit_name = "qualitative", None
    else:
        result_class, unit_name = "unknown", None

    return {
        "phrase": phrase,
        "quantityClass": result_class,
        "amount": amount,
        "unit": unit_name,
        "qualifiers": qualifiers,
    }
