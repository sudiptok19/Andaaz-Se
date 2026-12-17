"""
Ingredient lexicon: maps what cooks say (in English, romanised Indian languages and native
scripts) to one canonical English name, so "chawal", "চাল" and "rice" are the same ingredient.

This is the `normalise_ingredient` tool from playbook §6. It never changes the cook's words:
callers keep the original phrase and store the canonical name next to it.

`parent` groups variants: "basmati rice" is a kind of "rice", so a cook saying "chawal" and a
camera seeing "basmati rice" agree. Siblings (toor dal vs masoor dal) do not.
"""

import re
from typing import Any

from app.reasoning.text import contains_words, fold

# canonical: (parent or None, [aliases]). The canonical name is always an alias of itself.
_ENTRIES: dict[str, tuple[str | None, list[str]]] = {
    # grains, flours
    "rice": (
        None,
        ["chawal", "chaawal", "chaval", "bhaat", "bhat", "chal", "arisi", "biyyam", "akki", "चावल", "চাল", "ভাত", "அரிசி", "బియ్యం"],
    ),
    "basmati rice": ("rice", ["basmati", "basmati chawal", "बासमती"]),
    "wheat flour": (None, ["atta", "aata", "gehun ka atta", "chapati flour", "आटा", "আটা"]),
    "refined flour": (None, ["maida", "all purpose flour", "मैदा", "ময়দা"]),
    "gram flour": (None, ["besan", "बेसन", "বেসন"]),
    "semolina": (None, ["sooji", "suji", "rava", "rawa", "सूजी", "সুজি"]),
    "poha": (None, ["flattened rice", "chira", "chivda", "पोहा"]),
    # lentils
    "lentils": (None, ["dal", "daal", "dhal", "paruppu", "pappu", "दाल", "ডাল"]),
    "toor dal": ("lentils", ["arhar dal", "arhar", "toor", "tuvar dal", "tuvar", "pigeon pea"]),
    "masoor dal": ("lentils", ["masoor", "red lentils", "musur dal", "मसूर"]),
    "moong dal": ("lentils", ["moong", "mung dal", "mung", "मूंग", "মুগ"]),
    "chana dal": ("lentils", ["chana daal", "split chickpeas"]),
    "chickpeas": (None, ["chole", "chhole", "kabuli chana", "chana", "छोले"]),
    "kidney beans": (None, ["rajma", "राजमा"]),
    # fats, liquids
    "oil": (None, ["tel", "ennai", "nune", "cooking oil", "refined oil", "तेल", "তেল", "எண்ணெய்"]),
    "mustard oil": ("oil", ["sarson ka tel", "sarso ka tel", "sorshe tel", "shorsher tel", "kadwa tel", "सरसों का तेल", "সর্ষের তেল"]),
    "ghee": (None, ["ghi", "neyyi", "nei", "घी", "ঘি"]),
    "butter": (None, ["makhan", "makkhan", "मक्खन", "মাখন"]),
    "water": (None, ["pani", "paani", "jol", "jal", "thanni", "neellu", "neeru", "पानी", "জল", "தண்ணீர்"]),
    "milk": (None, ["doodh", "dudh", "paal", "palu", "दूध", "দুধ"]),
    "yogurt": (None, ["curd", "dahi", "doi", "thayir", "perugu", "दही", "দই"]),
    "cream": (None, ["malai", "fresh cream", "मलाई"]),
    # salt, sugar
    "salt": (None, ["namak", "noon", "nun", "lobon", "uppu", "meeth", "नमक", "নুন", "লবণ", "உப்பு"]),
    "sugar": (None, ["cheeni", "chini", "shakkar", "sakkarai", "चीनी", "চিনি"]),
    "jaggery": (None, ["gur", "gud", "gul", "vellam", "bellam", "गुड़", "গুড়"]),
    # whole and ground spices
    "turmeric": (None, ["haldi", "holud", "manjal", "pasupu", "arishina", "हल्दी", "হলুদ", "மஞ்சள்"]),
    "chilli": (None, ["mirch", "mirchi", "lanka", "milagai", "मिर्च", "লঙ্কা"]),
    "red chilli powder": ("chilli", ["lal mirch", "laal mirch", "lal mirchi", "mirch powder", "chilli powder", "lanka guro", "लाल मिर्च"]),
    "green chilli": ("chilli", ["hari mirch", "hari mirchi", "kancha lanka", "pachai milagai", "हरी मिर्च", "কাঁচা লঙ্কা"]),
    "dried red chilli": ("chilli", ["sukhi lal mirch", "sabut lal mirch", "shukno lanka", "whole red chilli"]),
    "black pepper": (None, ["kali mirch", "kaali mirch", "gol morich", "milagu", "काली मिर्च"]),
    "cumin": (None, ["jeera", "zeera", "jira", "jeere", "jire", "cumin seeds", "seeragam", "जीरा", "জিরে", "জিরা"]),
    "mustard seeds": (None, ["rai", "sarson", "sorshe", "kadugu", "avalu", "राई", "সর্ষে"]),
    "coriander powder": (None, ["dhaniya powder", "dhania powder", "dhone guro", "malli podi", "धनिया पाउडर"]),
    "coriander leaves": (
        None,
        ["dhaniya", "dhania", "hara dhaniya", "dhaniya patta", "dhone pata", "cilantro", "kothamalli", "धनिया", "ধনেপাতা"],
    ),
    "garam masala": (None, ["गरम मसाला", "গরম মশলা"]),
    "cardamom": (None, ["elaichi", "ilaichi", "elach", "elaach", "elakkai", "इलायची", "এলাচ"]),
    "cloves": (None, ["clove", "laung", "lavang", "labongo", "lobongo", "kirambu", "लौंग", "লবঙ্গ"]),
    "cinnamon": (None, ["dalchini", "darchini", "pattai", "दालचीनी", "দারচিনি"]),
    "bay leaf": (None, ["tej patta", "tejpatta", "tejpata", "bay leaves", "तेज पत्ता", "তেজপাতা"]),
    "asafoetida": (None, ["hing", "heeng", "perungayam", "हींग", "হিং"]),
    "fenugreek seeds": (None, ["methi dana", "methi seeds", "methi"]),
    "dried fenugreek leaves": (None, ["kasuri methi", "kasoori methi"]),
    "fennel seeds": (None, ["saunf", "mouri", "sombu", "सौंफ", "মৌরি"]),
    "nigella seeds": (None, ["kalonji", "kalo jeere", "kalojire", "कलौंजी", "কালোজিরে"]),
    "panch phoron": (None, ["panch phoran", "পাঁচফোড়ন"]),
    "curry leaves": (None, ["kadi patta", "kari patta", "curry patta", "karuveppilai", "karivepaku", "कढ़ी पत्ता"]),
    "saffron": (None, ["kesar", "zafran", "केसर", "জাফরান"]),
    "tamarind": (None, ["imli", "puli", "chintapandu", "tetul", "इमली", "তেঁতুল"]),
    # aromatics, vegetables
    "onion": (
        None,
        ["onions", "pyaz", "pyaaz", "piyaz", "kanda", "peyaj", "piyaj", "vengayam", "ullipaya", "eerulli", "प्याज", "পেঁয়াজ", "வெங்காயம்"],
    ),
    "fried onions": ("onion", ["birista", "beresta", "fried onion"]),
    "garlic": (None, ["lehsun", "lahsun", "lasun", "rasun", "roshun", "poondu", "vellulli", "लहसुन", "রসুন"]),
    "ginger": (None, ["adrak", "ada", "inji", "allam", "अदरक", "আদা"]),
    "ginger garlic paste": (None, ["adrak lehsun ka paste", "ginger-garlic paste", "adrak lahsun paste"]),
    "tomato": (None, ["tomatoes", "tamatar", "tamaatar", "tometo", "thakkali", "tamata", "टमाटर", "টমেটো"]),
    "potato": (None, ["potatoes", "aloo", "alu", "batata", "urulaikizhangu", "bangaladumpa", "आलू", "আলু"]),
    "peas": (None, ["matar", "mattar", "motorshuti", "pattani", "मटर"]),
    "cauliflower": (None, ["gobi", "gobhi", "phool gobi", "phulkopi", "फूलगोभी"]),
    "spinach": (None, ["palak", "palong", "keerai", "पालक"]),
    "lemon": (None, ["nimbu", "neembu", "lebu", "elumichai", "nimmakaya", "नींबू", "লেবু"]),
    "coconut": (None, ["nariyal", "narkel", "thengai", "kobbari", "नारियल", "নারকেল"]),
    "cashews": (None, ["cashew", "kaju", "काजू", "কাজু"]),
    "raisins": (None, ["kishmish", "kismis", "किशमिश"]),
    # proteins
    "chicken": (None, ["murgi", "murga", "kozhi", "kodi", "मुर्गा", "মুরগি"]),
    "mutton": (None, ["gosht", "goat meat", "mangsho", "मटन", "মাংস"]),
    "fish": (None, ["machli", "machhli", "maach", "mach", "meen", "chepa", "मछली", "মাছ"]),
    "egg": (None, ["eggs", "anda", "ande", "dim", "muttai", "guddu", "अंडा", "ডিম"]),
    "paneer": (None, ["cottage cheese", "chhena", "पनीर", "পনির"]),
}

_LATIN = re.compile(r"[a-z]")


def _fold(text: str) -> str:
    return fold(text)


# alias -> canonical, longest aliases first so "sarson ka tel" beats "tel".
_ALIASES: list[tuple[str, str]] = sorted(
    ((_fold(alias), canonical) for canonical, (_, aliases) in _ENTRIES.items() for alias in [canonical, *aliases]),
    key=lambda pair: -len(pair[0]),
)
PARENT: dict[str, str | None] = {canonical: parent for canonical, (parent, _) in _ENTRIES.items()}


def _contains(haystack: str, needle: str) -> bool:
    if _LATIN.search(needle):  # whole words for romanised text ("ada" must not match "adarak")
        return contains_words(haystack, needle)
    return needle in haystack  # Indic scripts: inflected forms attach suffixes


def lookup(phrase: str) -> str | None:
    """Canonical name for the longest known alias inside `phrase`, or None."""
    folded = _fold(phrase)
    if not folded:
        return None
    for alias, canonical in _ALIASES:
        if _contains(folded, alias):
            return canonical
    return None


def clean_free_name(name: str) -> str:
    """A model-proposed name we don't know: keep it short, lowercase and plain."""
    return fold(name).replace(".", " ").strip()[:40]


def normalise_ingredient(phrase: str, language: str = "und") -> dict[str, Any]:
    """Playbook §6 tool: raw phrase + language -> canonical candidate, original text kept."""
    canonical = lookup(phrase)
    return {
        "original": phrase,
        "language": language,
        "canonicalName": canonical,
        "known": canonical is not None,
        "parent": PARENT.get(canonical) if canonical else None,
    }


def family(name: str) -> str:
    """The broadest known group for a canonical name ("basmati rice" -> "rice")."""
    seen = set()
    while PARENT.get(name) and name not in seen:
        seen.add(name)
        name = PARENT[name]  # type: ignore[assignment]
    return name


def same_ingredient(a: str, b: str) -> bool:
    """True when two canonical names can refer to the same thing (equal, or one is a kind of the other)."""
    if not a or not b:
        return False
    if a == b:
        return True
    if PARENT.get(a) == b or PARENT.get(b) == a:
        return True
    # Unknown free-text names: "basmati rice" vs "rice", "white rice" vs "rice"
    if a not in PARENT or b not in PARENT:
        return contains_words(b, a) or contains_words(a, b)
    return False


def is_known(name: str) -> bool:
    return name in PARENT


def canonical_for_seen(candidate: str) -> str:
    """Normalise a camera-side candidate ("Basmati rice grains") the same way."""
    return lookup(candidate) or clean_free_name(candidate)
