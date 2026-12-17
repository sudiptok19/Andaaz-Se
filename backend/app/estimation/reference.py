"""
`lookup_density_reference` (playbook §5.2, §6): bulk density as a RANGE with its source.

Only figures we could verify are listed. An ingredient missing here is not converted to
grams: its estimate stays in millilitres, and the user is told why.

King Arthur Baking's chart gives grams per cup but does not state the cup size or how the
cup was filled. We assume a US cup (236.6 ml) and widen the range by ±15% for packing and
spooning differences, and say so in every estimate that uses these numbers.
"""

from typing import Any

KING_ARTHUR = "King Arthur Baking ingredient weight chart (kingarthurbaking.com/learn/ingredient-weight-chart)"
US_CUP_ML = 236.6
SPREAD = 0.15


def _from_cup(grams: float, cups: float, form: str) -> dict[str, Any]:
    mid = grams / (cups * US_CUP_ML)
    return {
        "minGPerMl": round(mid * (1 - SPREAD), 3),
        "maxGPerMl": round(mid * (1 + SPREAD), 3),
        "source": f"{KING_ARTHUR}: {form}, {grams:g} g per {cups:g} cup",
        "limitations": [
            "the chart does not state its cup size; a US cup (236.6 ml) is assumed",
            "±15% added for how tightly the cup is packed or spooned",
        ],
    }


def _liquid(lo: float, hi: float, what: str) -> dict[str, Any]:
    return {
        "minGPerMl": lo,
        "maxGPerMl": hi,
        "source": f"typical density of {what} at kitchen temperature (general physical property)",
        "limitations": ["temperature changes this slightly"],
        "liquid": True,  # shown in ml; kept here for any later mass conversion
    }


DENSITY: dict[str, dict[str, Any]] = {
    "refined flour": _from_cup(120, 1, "All-Purpose Flour"),
    "gram flour": _from_cup(85, 1, "Chickpea flour"),
    "butter": _from_cup(113, 0.5, "Butter"),
    "cashews": _from_cup(113, 1, "Cashews (whole)"),
    "water": _liquid(0.99, 1.0, "water"),
    "milk": _liquid(1.02, 1.04, "milk"),
    "oil": _liquid(0.91, 0.93, "vegetable oil"),
    "mustard oil": _liquid(0.91, 0.93, "vegetable oil"),
}

# Volumes of standard measures (by definition, not estimates).
MEASURING_CUP_ML = (236.6, 250.0)  # US cup or metric cup; which one is unknown unless stated
TSP_ML = (4.93, 5.0)  # US / metric teaspoon
TBSP_ML = (14.79, 15.0)  # US / metric tablespoon
LITRE_ML = 1000.0


def lookup_density_reference(canonical: str) -> dict[str, Any] | None:
    return DENSITY.get(canonical)
