"""
Family calibration: reads the "Anything we should know?" note for statements like

    "The steel katori holds about one cup."
    "Dida's mutthi is roughly half a cup of rice."
    "Our glass = 200 ml"

A household utensil or a cook's handful only gets an amount when the family tells us how much
it holds (playbook §5.1: handful/utensil are weak clues; no universal conversion).
"""

import re
from typing import Any

from app.estimation import reference
from app.reasoning import lexicon
from app.reasoning.quantity_phrase import classify_quantity
from app.reasoning.text import fold

_LINK = re.compile(r"\s(?:holds?|is|are|=|equals?|takes?|fits?|makes?|means?|approx(?:imately)?|about|roughly|around|nearly|~)\s|=")
_APPROX = re.compile(r"\b(?:about|roughly|around|approx(?:imately)?|nearly|almost|~|lagbhag|takriban)\b")
CALIBRATABLE = {"katori", "glass", "ladle", "spoon", "cup", "handful", "pinch"}


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"[.;\n।]+", text) if s.strip()]


def _volume_ml(q: dict[str, Any]) -> tuple[float, float] | None:
    """Volume of a calibration's right-hand side, e.g. 'one cup' or '200 ml'."""
    if not q["amount"]:
        return None
    lo, hi = q["amount"]["min"], q["amount"]["max"]
    unit = q["unit"]
    if unit == "ml":
        return lo, hi
    if unit == "l":
        return lo * reference.LITRE_ML, hi * reference.LITRE_ML
    if unit == "cup":  # in a calibration sentence "a cup" means a measuring cup
        return lo * reference.MEASURING_CUP_ML[0], hi * reference.MEASURING_CUP_ML[1]
    if unit == "tbsp":
        return lo * reference.TBSP_ML[0], hi * reference.TBSP_ML[1]
    if unit == "tsp":
        return lo * reference.TSP_ML[0], hi * reference.TSP_ML[1]
    return None


def parse_calibrations(context: str | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for sentence in _sentences(context or ""):
        folded = " " + fold(sentence.replace("=", " equals ").replace("~", " about ")) + " "
        m = _LINK.search(folded)
        if not m:
            continue
        left, right = folded[: m.start()], folded[m.end() :]
        subject = classify_quantity(left)
        if subject["unit"] not in CALIBRATABLE:
            continue
        per = (subject["amount"] or {"min": 1.0})["min"] or 1.0
        value = classify_quantity(_LINK.sub(" ", right))
        approx = bool(_APPROX.search(folded))
        ingredient = lexicon.lookup(right) or lexicon.lookup(left)
        entry: dict[str, Any] = {"unit": subject["unit"], "statement": sentence, "approximate": approx, "ingredient": ingredient}

        if value["unit"] in ("g", "kg") and value["amount"]:
            if ingredient is None:
                continue  # a weight only makes sense for one ingredient ("a mutthi of rice is 100 g")
            k = 1000.0 if value["unit"] == "kg" else 1.0
            entry.update(kind="mass", perUnit=(value["amount"]["min"] * k / per, value["amount"]["max"] * k / per), via="mass")
        else:
            vol = _volume_ml(value)
            if vol is None or (subject["unit"] == "cup" and value["unit"] == "cup"):
                continue
            entry.update(kind="volume", perUnit=(vol[0] / per, vol[1] / per), via=value["unit"])
        if approx:
            lo, hi = entry["perUnit"]
            entry["perUnit"] = (lo * 0.9, hi * 1.1)
        out.append(entry)
    return out


def find_calibration(calibrations: list[dict[str, Any]], unit: str | None, canonical: str) -> dict[str, Any] | None:
    """Ingredient-specific calibration first ("Dida's mutthi of rice"), then a general one ("the katori")."""
    same_unit = [c for c in calibrations if c["unit"] == unit]
    specific = [c for c in same_unit if c["ingredient"] and lexicon.same_ingredient(c["ingredient"], canonical)]
    general = [c for c in same_unit if not c["ingredient"] and c["kind"] == "volume"]
    return (specific or general or [None])[0]
