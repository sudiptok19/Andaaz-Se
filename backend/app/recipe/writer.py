"""
Recipe writer (playbook §6 step 7-9): a Strands agent turns the checked evidence into readable
steps. The agent only words things; it cannot change facts:

- each step must cite transcript lines, ingredients or video moments that exist;
- step times are computed from those citations, never taken from the model;
- steps must not state amounts (amounts live in the ingredient list, from the estimator);
- a quoted phrase must be the cook's exact words from a cited line.

One correction round on validation errors; after that the caller falls back to steps drafted
from the timeline and marks the recipe for review.
"""

import logging
import re
from typing import Any

from botocore.config import Config
from pydantic import BaseModel, Field

from app import config
from app.reasoning.agent import find_verbatim
from app.video_analysis.validate import MEASUREMENT_RE

log = logging.getLogger(__name__)

MAX_STEPS = 30
MAX_QUOTES = 3


class DraftStep(BaseModel):
    instruction: str = Field(description="One clear cooking instruction in simple English, without amounts")
    speechEventIds: list[str] = Field(default_factory=list, description="Transcript line ids this step comes from")
    ingredientIds: list[str] = Field(default_factory=list, description="Ids of ingredients used in this step")
    visualEventIds: list[str] = Field(default_factory=list, description="Ids of video moments (actions) this step comes from")
    quoteWords: str = Field(default="", description="Optional: the cook's own words for this step, copied exactly from a cited line")


class RecipeDraft(BaseModel):
    """A readable recipe, written only from the evidence given."""

    title: str = Field(default="", max_length=80, description="Dish name. Use the family's name if one was given.")
    steps: list[DraftStep] = Field(min_length=1, max_length=MAX_STEPS)
    kitchenQuoteIds: list[str] = Field(
        default_factory=list,
        max_length=MAX_QUOTES,
        description="Up to 3 transcript line ids with tips or memorable words worth keeping (e.g. 'baad mein chakh lena')",
    )


SYSTEM_PROMPT = """You write a home recipe from evidence gathered from a cooking video. You get the dish name (if the family
gave one), the INGREDIENTS (with ids, and the cook's own words), the TRANSCRIPT (line ids, times, the cook's words)
and VIDEO ACTIONS (ids, times) such as stirring or covering the pot.

Write the steps in the order they happened, in simple English a beginner can follow.
- Every step must list the evidence it comes from: speechEventIds, ingredientIds and/or visualEventIds.
- NEVER put amounts in a step (no grams, ml, cups, spoons, handfuls). Refer to ingredients by name; the amounts are
  shown separately in the ingredient list. Cooking times and heat the cook mentioned ("10 minutes", "low flame") are fine.
- Do not add steps, ingredients or techniques that are not in the evidence.
- quoteWords is optional; if used, copy the cook's words exactly from one of the cited lines.
- kitchenQuoteIds: up to 3 lines where the cook gives a tip or says something worth keeping."""


def _fmt(ms: int) -> str:
    s = int(ms) // 1000
    return f"{s // 60:02d}:{s % 60:02d}"


def build_prompt(job: dict[str, Any], transcript: dict[str, Any], ingredients: list[dict[str, Any]], actions: list[dict[str, Any]]) -> str:
    ing_lines = [
        f"{i['ingredientId']} [{_fmt(i['startMs'])}] {i['displayName']}"
        + (f' (cook said: "{i["originalExpression"]}")' if i.get("originalExpression") else " (seen in video only)")
        for i in ingredients
    ]
    speech = [f"{s['eventId']} [{_fmt(s['startMs'])}] {s['text']}" for s in transcript["segments"]]
    acts = [f"{a['visualEventId']} [{_fmt(a['startMs'])}] {a['action']}: {a['description']}" for a in actions]
    parts = [f"DISH (named by the family): {job['title']}" if job.get("title") else "DISH: not named; suggest a short name"]
    parts.append("INGREDIENTS:\n" + "\n".join(ing_lines))
    parts.append("TRANSCRIPT:\n" + "\n".join(speech))
    parts.append("VIDEO ACTIONS:\n" + ("\n".join(acts) if acts else "(none)"))
    return "\n\n".join(parts)


def validate_draft(
    draft: RecipeDraft, transcript: dict[str, Any], ingredients: list[dict[str, Any]], actions: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, list[str]]:
    """Returns (recipe parts, errors). Parts are None when the draft is unusable."""
    lines = {s["eventId"]: s for s in transcript["segments"]}
    ings = {i["ingredientId"]: i for i in ingredients}
    acts = {a["visualEventId"]: a for a in actions}
    errors: list[str] = []
    steps: list[dict[str, Any]] = []

    for n, d in enumerate(draft.steps, start=1):
        instruction = " ".join(d.instruction.split())[:300]
        bad_ids = [x for x in d.speechEventIds if x not in lines] + [x for x in d.ingredientIds if x not in ings]
        bad_ids += [x for x in d.visualEventIds if x not in acts]
        if not instruction:
            errors.append(f"step {n}: empty instruction")
            continue
        if bad_ids:
            errors.append(f"step {n}: unknown ids {', '.join(bad_ids)}")
            continue
        if MEASUREMENT_RE.search(instruction) or re.search(r"\b(handfuls?|pinch(es)?|katoris?|mutthi|chutki)\b", instruction, re.I):
            errors.append(f"step {n}: remove the amount from the instruction; amounts belong in the ingredient list")
            continue
        times: list[tuple[int, int]] = [(lines[x]["startMs"], lines[x]["endMs"]) for x in d.speechEventIds]
        times += [(ings[x]["startMs"], ings[x]["endMs"]) for x in d.ingredientIds]
        times += [(acts[x]["startMs"], acts[x]["endMs"]) for x in d.visualEventIds]
        if not times:
            errors.append(f"step {n}: cite at least one transcript line, ingredient or video action")
            continue
        quote = None
        if d.quoteWords.strip():
            for x in d.speechEventIds:
                quote = find_verbatim(d.quoteWords, lines[x]["text"])
                if quote:
                    break
            if quote is None:
                errors.append(f'step {n}: quote "{d.quoteWords}" is not in its cited lines')
        refs = list(dict.fromkeys(d.speechEventIds + [r["ref"] for x in d.ingredientIds for r in ings[x]["evidenceRefs"]]))
        refs += [ref for x in d.visualEventIds for ref in acts[x]["observationRefs"] if ref not in refs]
        step = {
            "instruction": instruction,
            "startMs": min(t[0] for t in times),
            "endMs": max(t[1] for t in times),
            "evidenceRefs": refs,
            "ingredientIds": list(dict.fromkeys(d.ingredientIds)),
        }
        if quote:
            step["quote"] = quote
        steps.append(step)

    if not steps:
        return None, errors or ["no usable steps"]
    steps.sort(key=lambda s: s["startMs"])
    for i, s in enumerate(steps, start=1):
        s["order"] = i
    quotes = [{"text": lines[x]["text"], "startMs": lines[x]["startMs"]} for x in dict.fromkeys(draft.kitchenQuoteIds) if x in lines]
    unused = [i["displayName"] for i in ingredients if not any(i["ingredientId"] in s["ingredientIds"] for s in steps)]
    if unused:
        errors.append(f"these ingredients are in no step: {', '.join(unused)}")
    title = " ".join(draft.title.split())[:80]
    return {"title": title, "steps": steps, "kitchenQuotes": quotes[:MAX_QUOTES]}, errors


def _model():
    from strands.models import BedrockModel

    return BedrockModel(
        model_id=config.REASONING_MODEL_ID,
        region_name=config.AWS_REGION,
        temperature=0.2,
        max_tokens=4000,
        streaming=False,
        boto_client_config=Config(read_timeout=config.REASONING_CALL_TIMEOUT_SECONDS, retries={"max_attempts": 2, "mode": "standard"}),
    )


def write_steps(job: dict[str, Any], transcript: dict[str, Any], ingredients: list[dict[str, Any]], actions: list[dict[str, Any]]):
    """Returns (parts or None, errors, attempts)."""
    from strands import Agent

    agent = Agent(model=_model(), system_prompt=SYSTEM_PROMPT, callback_handler=None, name="andaaz-recipe-writer")
    limits = {"turns": 4, "structured_output_attempts": 2, "total_tokens": config.REASONING_TOKEN_BUDGET}
    result = agent(build_prompt(job, transcript, ingredients, actions), structured_output_model=RecipeDraft, limits=limits)
    parts, errors, attempts = None, ["no structured output"], 1
    if isinstance(result.structured_output, RecipeDraft):
        parts, errors = validate_draft(result.structured_output, transcript, ingredients, actions)
    blocking = parts is None or any(not e.startswith("these ingredients") for e in errors)
    if blocking:
        attempts = 2
        retry = agent(
            "Some steps could not be checked:\n- " + "\n- ".join(errors[:20]) + "\nGive the complete corrected recipe.",
            structured_output_model=RecipeDraft,
            limits=limits,
        )
        if isinstance(retry.structured_output, RecipeDraft):
            parts, errors = validate_draft(retry.structured_output, transcript, ingredients, actions)
    return parts, errors, attempts
