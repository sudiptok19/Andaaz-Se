"""
Validates Nova's tool output and turns it into visual observation events (playbook §4.3).
Invalid entries are dropped, never repaired by guessing. Measurement-like claims are removed.
"""

import json
import re
from typing import Any

from app import config
from app.video_analysis.request import ACTIONS, TOOL_NAME

# "200 g", "1.5 kg", "30ml", "2 cups", "1 tbsp" ... a camera can't measure these.
MEASUREMENT_RE = re.compile(
    r"\d+(?:[.,]\d+)?\s*(?:g|gm|gms|grams?|kg|kilos?|ml|millilit(?:er|re)s?|l|lit(?:er|re)s?|cups?|tbsp|tsp|tablespoons?|teaspoons?|oz|ounces?)\b",
    re.IGNORECASE,
)
OCCLUSION = {"clear": "none", "partial": "partial", "poor": "heavy"}
STANDARD_LIMITATIONS = ["no reliable mass measurement from video", "timestamp approximate (model-estimated, ~1 frame per second)"]
MAX_TEXT = 300


class NoStructuredOutput(Exception):
    """The model did not return usable structured output."""


def extract_tool_input(response: dict[str, Any]) -> dict[str, Any]:
    """Prefer the forced tool call; fall back to a JSON object in plain text."""
    content = ((response.get("output") or {}).get("message") or {}).get("content") or []
    for block in content:
        tool = block.get("toolUse")
        if tool and tool.get("name") == TOOL_NAME and isinstance(tool.get("input"), dict):
            return tool["input"]
    for block in content:
        text = block.get("text") or ""
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            try:
                parsed = json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict) and isinstance(parsed.get("observations"), list):
                return parsed
    raise NoStructuredOutput("model returned no record_observations output")


def _text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = " ".join(value.split())[:MAX_TEXT]
    return value or None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def validate_observations(tool_input: dict[str, Any], duration_ms: int | None) -> tuple[list[dict[str, Any]], int]:
    """Returns (valid observations sorted by time, number dropped)."""
    raw_items = tool_input.get("observations")
    if not isinstance(raw_items, list):
        raise NoStructuredOutput("'observations' is not a list")

    limit_ms = duration_ms + 2000 if duration_ms else None
    kept: list[dict[str, Any]] = []
    dropped = 0
    for raw in raw_items[: config.MAX_OBSERVATIONS * 2]:
        if not isinstance(raw, dict):
            dropped += 1
            continue
        start, end = _number(raw.get("startSeconds")), _number(raw.get("endSeconds"))
        action = raw.get("action")
        description = _text(raw.get("actionDescription"))
        if start is None or start < 0 or action not in ACTIONS or not description:
            dropped += 1
            continue
        end = start if end is None or end < start else end
        start_ms, end_ms = int(round(start * 1000)), int(round(end * 1000))
        if limit_ms is not None:
            if start_ms > limit_ms:
                dropped += 1  # outside the video: the model made it up
                continue
            end_ms = min(end_ms, limit_ms)

        candidates = [c for c in (_text(x) for x in raw.get("ingredientCandidates") or []) if c][:5]
        limitations = [x for x in (_text(x) for x in raw.get("limitations") or []) if x][:6]

        cue = _text(raw.get("visibleQuantityCue"))
        if cue and MEASUREMENT_RE.search(cue):
            limitations.append("the model suggested a precise amount; it was discarded because video cannot measure quantity")
            cue = None

        kept.append(
            {
                "timestampMs": start_ms,
                "endMs": end_ms,
                "ingredientCandidates": candidates,
                "action": action,
                "actionDescription": description,
                "utensil": _text(raw.get("utensil")),
                "container": _text(raw.get("container")),
                "visibleQuantityCue": cue,
                "occlusion": OCCLUSION.get(raw.get("visibility"), "partial"),
                "limitations": limitations + [x for x in STANDARD_LIMITATIONS if x not in limitations],
                "source": "nova_video_analysis",
            }
        )

    kept.sort(key=lambda o: o["timestampMs"])
    kept = kept[: config.MAX_OBSERVATIONS]
    for i, obs in enumerate(kept, start=1):
        obs["observationId"] = f"visual-{i:03d}"
    return [{"observationId": o.pop("observationId"), **o} for o in kept], dropped
