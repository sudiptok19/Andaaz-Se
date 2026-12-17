"""
`estimate_quantity` (playbook §5, §6): one reconciled ingredient event -> quantity result.

What produces a number, and how sure we are:

  cook said a weight or volume ("aadha kilo", "200 ml")      stated, high
  cook said a count ("do pyaaz")                             stated, high
  cook said tsp / tbsp                                       stated in tsp/tbsp, medium (may be an everyday spoon)
  cook said "measuring cup"                                  estimated, medium (US vs metric cup unknown)
  household utensil / handful / pinch + family calibration   estimated, medium or low
  household utensil / handful / pinch, no calibration        not_estimated: the phrase is kept
  "thoda sa", "to taste", "andaaz se", nothing said          not_estimated
  video only                                                 not_estimated (a camera can't weigh food)
  speech and video disagree                                  conflicted, never estimated

Grams only when a verified density range exists; otherwise millilitres. No single-number
estimates from weak evidence, and ranges are rounded so they don't look more precise than they are.
"""

import math
import re
from typing import Any

from app.estimation import reference
from app.estimation.calibration import find_calibration
from app.reasoning.quantity_phrase import classify_quantity

HOUSEHOLD = {"katori": "katori", "glass": "glass", "ladle": "ladle", "spoon": "spoon", "cup": "cup"}
LOWER = {"high": "medium", "medium": "low", "low": "low"}
PLURAL = {"potato": "potatoes", "tomato": "tomatoes", "chilli": "chillies", "leaf": "leaves", "bay leaf": "bay leaves"}


def round_range(lo: float, hi: float) -> tuple[float, float]:
    """Round outward to a sensible step so a range never looks more exact than it is."""
    step = 1 if hi < 20 else 5 if hi < 100 else 10 if hi < 1000 else 50
    low = math.floor(lo / step) * step
    if low <= 0 < lo:  # don't round a real amount down to zero
        low = math.floor(lo * 10) / 10 if lo < 1 else math.floor(lo)
    high = math.ceil(hi * 10) / 10 if hi < 1 else math.ceil(hi / step) * step
    return float(low), float(high)


def _display_name(canonical: str) -> str:
    return canonical[:1].upper() + canonical[1:] if canonical else "Unknown ingredient"


def _count_unit(canonical: str, n: float, spoken_unit: str | None = None) -> str:
    if spoken_unit and spoken_unit != "piece":  # the cook named the piece: "chaar kaliyan" -> cloves
        return spoken_unit if n == 1 else PLURAL.get(spoken_unit, spoken_unit + "s")
    base = canonical.split(" ")[-1] if canonical else "piece"
    if n == 1:
        return base
    for word, plural in PLURAL.items():
        if canonical.endswith(word):
            return plural.split(" ")[-1]
    return base if base.endswith("s") else base + "s"


def _original_expression(event: dict[str, Any]) -> str | None:
    """The cook's own words: the span from the amount to the ingredient name when they are said together."""
    phrase = event.get("originalExpression")
    names = event.get("spokenNames") or []
    speech = [r for r in event["evidenceRefs"] if r["type"] == "speech"]
    if not speech:
        return None
    if not phrase:
        return names[0] if names else None
    excerpt = speech[0]["excerpt"]
    lower = excerpt.casefold()
    p = lower.find(phrase.casefold())
    for name in names:
        n = lower.find(name.casefold())
        if p >= 0 and n >= 0:
            start, end = min(p, n), max(p + len(phrase), n + len(name))
            gap = (n - (p + len(phrase))) if n >= p else (p - (n + len(name)))
            if 0 <= gap <= 20:
                return excerpt[start:end]
    return phrase


def _visual_cues(event: dict[str, Any]) -> list[str]:
    return list((event.get("visual") or {}).get("quantityCues") or [])


def _cue_count(cue: str) -> float | None:
    """'two hand transfers' -> 2 (only for cues about discrete scoops/handfuls/spoons)."""
    if not re.search(r"hand|scoop|spoon|katori|bowl|cup|ladle|pinch", cue, re.IGNORECASE):
        return None
    q = classify_quantity(cue)
    return q["amount"]["min"] if q["amount"] and q["amount"]["min"] == q["amount"]["max"] else None


def _mass_or_volume(canonical: str, vol: tuple[float, float]) -> tuple[float, float, str, list[str], str | None]:
    density = reference.lookup_density_reference(canonical)
    if density is not None and density.get("liquid"):
        return vol[0], vol[1], "ml", [], None  # liquids are measured by volume; grams would add nothing
    if density is None:
        return vol[0], vol[1], "ml", [f"no verified weight-per-volume figure for {canonical}, so this is shown by volume"], None
    return (
        vol[0] * density["minGPerMl"],
        vol[1] * density["maxGPerMl"],
        "g",
        [f"density range from {density['source']}", *density["limitations"]],
        "density",
    )


def estimate_quantity(event: dict[str, Any], calibrations: list[dict[str, Any]]) -> dict[str, Any]:
    canonical = event["canonicalName"]
    q = event.get("quantity") or classify_quantity(None)
    cls, unit, amount = q["quantityClass"], q["unit"], q["amount"]
    out: dict[str, Any] = {
        "canonicalName": canonical,
        "displayName": _display_name(canonical),
        "originalExpression": _original_expression(event),
        "quantityStatus": "not_estimated",
        "minQuantity": None,
        "maxQuantity": None,
        "unit": None,
        "confidence": None,
        "method": "none",
        "quantityClass": cls,
        "evidenceRefs": event["evidenceRefs"],
        "assumptions": [],
        "userFacingNote": None,
        "reviewRequired": False,
        "startMs": event["startMs"],
        "endMs": event["endMs"],
        "matchStatus": event["matchStatus"],
    }
    notes = out["assumptions"]

    def done(note: str | None = None) -> dict[str, Any]:
        if note:
            out["userFacingNote"] = note
        for cue in _visual_cues(event):
            notes.append(f"video shows: {cue} (a camera can't weigh food)")
        return out

    # ---- disagreement and visual-only: never estimated
    if event["matchStatus"] == "conflicted":
        heard, seen = event["conflict"]["heard"], " or ".join(event["conflict"]["seen"])
        out.update(quantityStatus="conflicted", displayName=f"{_display_name(heard)} or {seen}?", reviewRequired=True)
        notes.append(f"the cook said {heard}; the video looks like {seen}. We did not pick one.")
        return done("Please check which ingredient this was.")
    if event["matchStatus"] == "visual_only":
        notes.append("seen in the video only; the cook did not mention it")
        return done("Spotted in the video, not spoken. Add an amount if you know it.")
    if event.get("possibleRepeatOf"):
        out["reviewRequired"] = True
        notes.append("the same ingredient was mentioned shortly before with a different amount; this may be the same addition")

    # ---- what the cook said
    if cls in ("none", "unknown"):
        return done("No amount was said." if cls == "none" else "Kept as the cook said it.")
    if cls == "qualitative":
        to_taste = any(x in q["qualifiers"] for x in ("to taste", "swad anusar", "swaad anusaar", "swaad anusar", "andaaz se", "andaz se"))
        return done('Add to taste, as the cook does. We don\'t turn "to taste" into grams.' if to_taste else "Kept as the cook said it.")
    if cls == "count":
        out.update(
            quantityStatus="stated",
            minQuantity=amount["min"],
            maxQuantity=amount["max"],
            unit=_count_unit(canonical, amount["max"], q.get("unit")),
            confidence="high",
            method="stated_count",
        )
        notes.append("count as stated by the cook; size varies")
        return done()
    if cls == "standard_measure" and unit in ("g", "kg", "ml", "l"):
        k = 1000.0 if unit in ("kg", "l") else 1.0
        out.update(
            quantityStatus="stated",
            minQuantity=amount["min"] * k,
            maxQuantity=amount["max"] * k,
            unit="g" if unit in ("g", "kg") else "ml",
            confidence="high",
            method="stated_standard_measure",
        )
        notes.append("amount as stated by the cook; not measured on camera")
        return done("The cook named a standard measure.")
    if unit in ("tsp", "tbsp"):
        out.update(
            quantityStatus="stated",
            minQuantity=amount["min"],
            maxQuantity=amount["max"],
            unit=unit,
            confidence="medium",
            method="stated_spoon_measure",
        )
        notes.append("home cooks often use an everyday spoon here, which may be bigger or smaller than a measuring spoon")
        return done()
    if cls == "standard_measure" and unit == "cup":
        vol = (amount["min"] * reference.MEASURING_CUP_ML[0], amount["max"] * reference.MEASURING_CUP_ML[1])
        lo, hi, out_unit, extra, via = _mass_or_volume(canonical, vol)
        lo, hi = round_range(lo, hi)
        out.update(
            quantityStatus="estimated",
            minQuantity=lo,
            maxQuantity=hi,
            unit=out_unit,
            confidence="medium",
            method="measuring_cup_volume_plus_density" if via else "measuring_cup_volume",
        )
        notes += ["measuring cup size not stated: US (236.6 ml) or metric (250 ml)", *extra]
        return done("Approximate; the original phrase is kept.")

    # ---- household utensils, handfuls, pinches: only with the family's calibration
    calibration = find_calibration(calibrations, unit, canonical)
    if calibration is None or not amount:
        if cls == "handful":
            note = (
                "A handful is different for every cook, so we kept the cook's words. "
                "Tell us roughly how much this cook's handful holds to get an estimate."
            )
        elif cls == "pinch":
            note = "A pinch is kept as the cook said it."
        else:
            note = f"The size of this {HOUSEHOLD.get(unit or '', 'utensil')} is unknown. Tell us how much it holds to get an estimate."
        out.update(quantityStatus="not_estimated")
        _check_visual_count(event, amount, out)
        return done(note)

    lo_unit, hi_unit = calibration["perUnit"]
    raw = (amount["min"] * lo_unit, amount["max"] * hi_unit)
    if calibration["kind"] == "mass":
        lo, hi, out_unit, extra, via = raw[0], raw[1], "g", [], None
    else:
        lo, hi, out_unit, extra, via = _mass_or_volume(canonical, raw)
    lo, hi = round_range(lo, hi)
    confidence = "low" if calibration["approximate"] or calibration["via"] == "cup" else "medium"
    out.update(
        quantityStatus="estimated",
        minQuantity=lo,
        maxQuantity=hi,
        unit=out_unit,
        confidence=confidence,
        method="family_calibration_plus_density" if via else "family_calibration",
    )
    notes.append(f'based on the family\'s note: "{calibration["statement"]}"')
    if calibration["via"] == "cup":
        notes.append("the note's cup is taken as a measuring cup, US (236.6 ml) or metric (250 ml)")
    notes += extra
    _check_visual_count(event, amount, out)
    return done("Approximate; the original phrase is kept.")


def _check_visual_count(event: dict[str, Any], amount: dict[str, float] | None, out: dict[str, Any]) -> None:
    """If the cook said 'do mutthi' but the video clearly shows three scoops, say so and lower confidence."""
    if not amount:
        return
    for cue in _visual_cues(event):
        seen = _cue_count(cue)
        if seen is not None and not (amount["min"] <= seen <= amount["max"]):
            out["assumptions"].append(f"the cook said {amount['max']:g} but the video seems to show {seen:g}")
            out["reviewRequired"] = True
            if out["confidence"]:
                out["confidence"] = LOWER[out["confidence"]]
