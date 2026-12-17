"""
Recipe step (playbook Phase 7): estimates + timeline -> a saved recipe, then the job completes.

Runs in its own pipeline invocation. The recipe record has the shape the API and recipe page
already read (app/recipes/service.py). Recipes needing a family check end the job as
NEEDS_REVIEW with the recipe attached; clean ones end as COMPLETED.
"""

import json
import logging
import re
import time
from decimal import Decimal
from typing import Any

from botocore.exceptions import ClientError

from app import config
from app.jobs import state
from app.jobs.model import job_pk
from app.recipe import writer
from app.recipes.service import owner_index_pk, recipe_pk
from app.storage import aws
from app.transcription.service import load_transcript

log = logging.getLogger(__name__)

INGREDIENT_FIELDS = (
    "ingredientId", "canonicalName", "displayName", "originalExpression", "quantityStatus", "minQuantity", "maxQuantity",
    "unit", "confidence", "method", "evidenceRefs", "assumptions", "userFacingNote",
)  # fmt: skip
ACTION_TEXT = {
    "stirred": "Stir",
    "mixed": "Mix well",
    "covered": "Cover the pot",
    "fried": "Fry",
    "boiled": "Let it boil",
    "chopped": "Chop",
    "ground": "Grind",
    "kneaded": "Knead the dough",
    "rolled": "Roll it out",
    "served": "Serve",
}
_NUMBER_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "eight": 8, "ten": 10, "do": 2, "teen": 3, "char": 4, "chaar": 4}


def recipe_id_for(job_id: str) -> str:
    return "rcp_" + job_id.removeprefix("job_")


def servings_from_note(context: str | None) -> int | None:
    """Only what the family wrote: "Serves four", "for 4 people", "4 logon ke liye"."""
    text = (context or "").casefold()
    m = re.search(r"\bserves\s+(\w+)|\bfor\s+(\w+)\s+(?:people|persons)\b|\b(\w+)\s+log(?:on)?\s+ke\s+liye\b", text)
    if not m:
        return None
    word = next(g for g in m.groups() if g)
    n = int(word) if word.isdigit() else _NUMBER_WORDS.get(word)
    return n if n and 0 < n <= 50 else None


def fallback_steps(ingredients: list[dict[str, Any]], actions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Plain steps in the order things happened, used when the writer's answer can't be validated."""
    events: list[dict[str, Any]] = []
    for ing in ingredients:
        name = ing["displayName"] if ing["quantityStatus"] != "conflicted" else "the ingredient the cook named (check which one)"
        step = {
            "instruction": f"Add {name[:1].lower() + name[1:] if name[:1].isupper() and not name.isupper() else name}.",
            "startMs": ing["startMs"],
            "endMs": ing["endMs"],
            "evidenceRefs": [r["ref"] for r in ing["evidenceRefs"]],
            "ingredientIds": [ing["ingredientId"]],
        }
        if ing.get("originalExpression"):
            step["quote"] = ing["originalExpression"]
        events.append(step)
    for a in actions:
        verb = ACTION_TEXT.get(a["action"])
        what = f" the {a['candidates'][0]}" if verb in ("Chop", "Fry", "Grind") and a["candidates"] else ""
        events.append(
            {
                "instruction": f"{verb}{what}." if verb else a["description"][:300],
                "startMs": a["startMs"],
                "endMs": a["endMs"],
                "evidenceRefs": a["observationRefs"],
                "ingredientIds": [],
            }
        )
    events.sort(key=lambda s: s["startMs"])
    for i, s in enumerate(events, start=1):
        s["order"] = i
    return events


def _claim(job_id: str) -> bool:
    now = int(time.time())
    try:
        aws.table().update_item(
            Key={"PK": job_pk(job_id)},
            UpdateExpression="SET recipeStartedAt = :now",
            ConditionExpression="#s = :gen AND (attribute_not_exists(recipeStartedAt) OR recipeStartedAt < :stale)",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":now": now, ":gen": "GENERATING_RECIPE", ":stale": now - config.PIPELINE_TIMEOUT_SECONDS},
        )
        return True
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False
        raise


def _load_json(key: str) -> dict[str, Any]:
    return json.loads(aws.s3().get_object(Bucket=config.BUCKET_NAME, Key=key)["Body"].read())


def review_reasons(ingredients: list[dict[str, Any]]) -> list[str]:
    reasons: list[str] = []
    if any(i["quantityStatus"] == "conflicted" for i in ingredients):
        reasons.append("the cook's words and the video disagree about an ingredient")
    if any(i.get("reviewRequired") and i["quantityStatus"] != "conflicted" for i in ingredients):
        reasons.append("an amount needs checking")
    return reasons


def build_item(
    job: dict[str, Any],
    transcript: dict[str, Any],
    ingredients: list[dict[str, Any]],
    parts: dict[str, Any],
    reasons: list[str],
    attempts: int,
) -> dict[str, Any]:
    """The DynamoDB recipe record. Shared by the pipeline and the demo seed."""
    recipe_id = recipe_id_for(job["jobId"])
    now = state.now_iso()
    language = job.get("language", "und")
    if language == "auto":
        language = (job.get("detectedLanguages") or ["und"])[0]
    item = {
        "PK": recipe_pk(recipe_id),
        "entityType": "RECIPE",
        "recipeId": recipe_id,
        "jobId": job["jobId"],
        "ownerId": job["ownerId"],
        "GSI1PK": owner_index_pk(job["ownerId"]),
        "GSI1SK": f"RECIPE#{now}#{recipe_id}",
        "title": job.get("title") or parts["title"] or "Untitled family recipe",
        "cookName": job.get("cookName"),
        "language": language,
        "createdAt": now,
        "servings": servings_from_note(job.get("context")),
        "durationMs": job.get("durationMs") or transcript.get("durationMs"),
        "ingredients": [{k: i.get(k) for k in INGREDIENT_FIELDS} for i in ingredients],
        "steps": [{**s, "ingredientIds": s.get("ingredientIds", [])} for s in parts["steps"]],
        "kitchenQuotes": parts["kitchenQuotes"],
        "sourceVideoS3Key": job.get("sourceS3Key"),
        "reviewRequired": bool(reasons),
        "reviewReasons": reasons,
        "speechOnly": bool(job.get("speechOnly", False)),
        "writerAttempts": attempts,
    }
    # Values read from DynamoDB are Decimal; floats from the estimator must become Decimal to be written back.
    return json.loads(json.dumps(item, default=_plain_number), parse_float=_decimal)


def write_recipe(job_id: str) -> None:
    job = state.load(job_id)
    if not job or job["status"] != "GENERATING_RECIPE":
        log.info("recipe skipped", extra={"jobId": job_id, "status": job and job["status"]})
        return
    if not _claim(job_id):
        log.info("recipe already being written", extra={"jobId": job_id})
        return

    transcript = load_transcript(job)
    estimates = _load_json(job["estimatesS3Key"])
    reconciled = _load_json(job["reconciledS3Key"])
    ingredients = estimates["ingredients"]
    actions = reconciled.get("actions", [])

    reasons = review_reasons(ingredients)

    try:
        parts, errors, attempts = writer.write_steps(job, transcript, ingredients, actions)
    except Exception as e:  # the recipe is still worth saving from the timeline
        log.warning(
            "recipe writer failed; using timeline steps", extra={"jobId": job_id, "error": type(e).__name__, "reason": str(e)[:300]}
        )
        parts, errors, attempts = None, [f"writer error: {type(e).__name__}"], 0
    if parts is None:
        parts = {"title": "", "steps": fallback_steps(ingredients, actions), "kitchenQuotes": []}
        reasons.append("the steps were drafted from the video timeline")
    elif errors:
        reasons.append("some steps could not be checked and were left out")

    recipe_id = recipe_id_for(job_id)
    item = build_item(job, transcript, ingredients, parts, reasons, attempts)
    try:
        aws.table().put_item(Item=item, ConditionExpression="attribute_not_exists(PK)")
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise  # an earlier run already saved it: just finish the job

    final = "NEEDS_REVIEW" if reasons else "COMPLETED"
    attrs: dict[str, Any] = {"recipeId": recipe_id}
    if reasons:
        attrs["userFacingError"] = "Your recipe is ready, but please check it: " + "; ".join(reasons) + "."
    state.transition(job_id, ("GENERATING_RECIPE",), final, set_attrs=attrs)
    log.info("recipe saved", extra={"jobId": job_id, "recipeId": recipe_id, "steps": len(parts["steps"]), "review": bool(reasons)})


def _decimal(value: str) -> Decimal:
    return Decimal(value)


def _plain_number(value: Any) -> int | float:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    raise TypeError(f"not JSON serializable: {type(value).__name__}")
