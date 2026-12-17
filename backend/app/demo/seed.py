"""
Demo seed (Phase 8): puts one sample recipe into a cookbook, so the deployed app can be shown
while Amazon Transcribe and Bedrock are not available on the account.

What is scripted and what is real:
  scripted  the transcript, the video notes, the ingredient mentions and the step wording,
            i.e. what Transcribe, Nova and the two Strands agents would have returned
  real      everything after that: quote checks against the transcript, speech/video alignment,
            quantity phrases, family calibration, the estimator, draft validation and the saved
            record, all by the same code the pipeline runs

The recipe is marked isSample (shown as "Sample" in the app) and has no video.

  python -m app.demo.seed --owner <uuid>             write it (needs TABLE_NAME etc. in the environment)
  python -m app.demo.seed --owner <uuid> --dry-run   print it, write nothing
  python -m app.demo.seed --owner <uuid> --remove    delete it again

The owner id is the browser's `andaaz.ownerId` (localStorage) for the cookbook it should appear in.
"""

import argparse
import json
import sys
import uuid
from typing import Any

from app.estimation.service import estimate_all
from app.reasoning.agent import Mention, Mentions, validate_mentions
from app.reasoning.align import align_events
from app.recipe import service as recipe_service
from app.recipe.writer import DraftStep, RecipeDraft, validate_draft

SAMPLE_JOB_ID = "job_5a3b1e00000000000000da1a"  # fixed (24 hex, like real ids), so seeding twice keeps one sample

JOB = {
    "jobId": SAMPLE_JOB_ID,
    "title": "Dida's Masoor Dal Tadka",
    "cookName": "Dida",
    "language": "hi-IN",
    "context": "Dida's katori holds about 150 ml. Serves four.",
    "durationMs": 75_000,
}


def _line(n: int, start: float, end: float, text: str) -> dict[str, Any]:
    return {
        "eventId": f"speech-{n:03d}",
        "startMs": int(start * 1000),
        "endMs": int(end * 1000),
        "text": text,
        "language": "hi-IN",
        "speaker": "spk_0",
        "source": "transcribe",
        "confidence": 0.9,
    }


TRANSCRIPT = {
    "jobId": SAMPLE_JOB_ID,
    "languages": ["hi-IN"],
    "durationMs": 75_000,
    "segments": [
        _line(1, 1, 5, "Aaj Dida ki masoor dal banate hain."),
        _line(2, 6, 11, "Pehle ek katori masoor dal achhe se dho lo."),
        _line(3, 14, 19, "Ab teen katori paani daal ke ubaal lo."),
        _line(4, 22, 26, "Haldi bas ek chutki."),
        _line(5, 30, 35, "Namak andaaz se, baad mein chakh lena."),
        _line(6, 40, 45, "Tadke ke liye do chammach ghee garam karo."),
        _line(7, 47, 52, "Ek chammach jeera aur do sukhi lal mirch daalo."),
        _line(8, 55, 60, "Phir lahsun ki chaar kaliyan, kooti hui."),
        _line(9, 66, 72, "Tadka dal pe daal do, bas. Dida ka andaaz yahi hai."),
    ],
}
TRANSCRIPT["fullText"] = " ".join(s["text"] for s in TRANSCRIPT["segments"])


def _obs(n: int, start: float, action: str, candidates: list[str], cue: str | None = None) -> dict[str, Any]:
    return {
        "observationId": f"visual-{n:03d}",
        "timestampMs": int(start * 1000),
        "endMs": int(start * 1000) + 2500,
        "ingredientCandidates": candidates,
        "action": action,
        "actionDescription": f"{action} {' or '.join(candidates)}".strip(),
        "visibleQuantityCue": cue,
        "occlusion": "none",
        "limitations": ["no reliable mass measurement from video"],
        "source": "nova_video_analysis",
    }


OBSERVATIONS = [
    _obs(1, 8, "rinse", ["masoor dal"]),
    _obs(2, 15, "pour", ["water"]),
    _obs(3, 23, "sprinkle", ["turmeric"]),
    _obs(4, 37, "boil", []),
    _obs(5, 41, "add", ["ghee"]),
    _obs(6, 49, "add", ["dried red chilli"], cue="two dried red chillies"),
    _obs(7, 57, "add", ["garlic"]),
    _obs(8, 68, "pour", ["tempering"]),
]

MENTIONS = Mentions(
    mentions=[
        Mention(speechEventId="speech-002", ingredientWords="masoor dal", quantityWords="ek katori", canonicalName="masoor dal"),
        Mention(speechEventId="speech-003", ingredientWords="paani", quantityWords="teen katori", canonicalName="water"),
        Mention(speechEventId="speech-004", ingredientWords="Haldi", quantityWords="ek chutki", canonicalName="turmeric"),
        Mention(speechEventId="speech-005", ingredientWords="Namak", quantityWords="andaaz se", canonicalName="salt"),
        Mention(speechEventId="speech-006", ingredientWords="ghee", quantityWords="do chammach", canonicalName="ghee"),
        Mention(speechEventId="speech-007", ingredientWords="jeera", quantityWords="Ek chammach", canonicalName="cumin"),
        Mention(speechEventId="speech-007", ingredientWords="sukhi lal mirch", quantityWords="do", canonicalName="dried red chilli"),
        Mention(speechEventId="speech-008", ingredientWords="lahsun", quantityWords="chaar kaliyan", canonicalName="garlic"),
    ]
)


def _ids(ingredients: list[dict[str, Any]]) -> dict[str, str]:
    return {i["canonicalName"]: i["ingredientId"] for i in ingredients}


def _draft(ingredients: list[dict[str, Any]], actions: list[dict[str, Any]]) -> RecipeDraft:
    ing = _ids(ingredients)
    act = {a["action"]: a["visualEventId"] for a in actions}
    steps = [
        DraftStep(
            instruction="Rinse the masoor dal well until the water runs clear.",
            speechEventIds=["speech-002"],
            ingredientIds=[ing["masoor dal"]],
        ),
        DraftStep(
            instruction="Add the water and bring the dal to a boil.",
            speechEventIds=["speech-003"],
            ingredientIds=[ing["water"]],
            visualEventIds=[act["boil"]] if "boil" in act else [],
        ),
        DraftStep(
            instruction="Add the turmeric and salt. Taste later and adjust the salt.",
            speechEventIds=["speech-004", "speech-005"],
            ingredientIds=[ing["turmeric"], ing["salt"]],
            quoteWords="baad mein chakh lena",
        ),
        DraftStep(
            instruction="For the tempering, heat the ghee in a small pan.",
            speechEventIds=["speech-006"],
            ingredientIds=[ing["ghee"]],
        ),
        DraftStep(
            instruction="Add the cumin and the dried red chillies, then the crushed garlic.",
            speechEventIds=["speech-007", "speech-008"],
            ingredientIds=[ing["cumin"], ing["dried red chilli"], ing["garlic"]],
        ),
        DraftStep(
            instruction="Pour the tempering over the dal.",
            speechEventIds=["speech-009"],
            quoteWords="Dida ka andaaz yahi hai",
        ),
    ]
    return RecipeDraft(title=JOB["title"], steps=steps, kitchenQuoteIds=["speech-009"])


def build(owner_id: str) -> dict[str, Any]:
    """Run the scripted inputs through the real deterministic pipeline. Raises if any check fails."""
    mentions, problems = validate_mentions(MENTIONS, TRANSCRIPT, OBSERVATIONS)
    if problems:
        raise RuntimeError(f"sample mentions failed validation: {problems}")
    reconciled = align_events(mentions, OBSERVATIONS)
    job = {**JOB, "ownerId": owner_id}
    ingredients = estimate_all(job, reconciled)["ingredients"]
    parts, errors = validate_draft(_draft(ingredients, reconciled["actions"]), TRANSCRIPT, ingredients, reconciled["actions"])
    if parts is None or errors:
        raise RuntimeError(f"sample steps failed validation: {errors}")
    reasons = recipe_service.review_reasons(ingredients)
    item = recipe_service.build_item(job, TRANSCRIPT, ingredients, parts, reasons, attempts=0)
    item["isSample"] = True
    return item


def _plain(item: dict[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(item, default=lambda d: float(d)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--owner", required=True, help="the browser's andaaz.ownerId")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true")
    group.add_argument("--remove", action="store_true")
    args = parser.parse_args(argv)
    try:
        if uuid.UUID(args.owner).version != 4:
            raise ValueError
    except ValueError:
        parser.error("--owner must be a UUIDv4 (the andaaz.ownerId value from the browser)")

    item = build(args.owner)
    if args.dry_run:
        print(json.dumps(_plain(item), indent=2, ensure_ascii=False))
        return 0

    from app.storage import aws

    table = aws.table()
    existing = table.get_item(Key={"PK": item["PK"]}).get("Item")
    if args.remove:
        if existing and existing.get("isSample") and existing.get("ownerId") == args.owner:
            table.delete_item(Key={"PK": item["PK"]})
            print(f"removed sample recipe {item['recipeId']}")
        else:
            print("no sample recipe for this owner")
        return 0
    if existing and not existing.get("isSample"):
        print("refusing: a non-sample recipe already uses the sample id", file=sys.stderr)
        return 1
    if existing and existing.get("ownerId") != args.owner:
        print("refusing: the sample belongs to another cookbook; remove it there first", file=sys.stderr)
        return 1
    table.put_item(Item=item)
    print(f"seeded sample recipe {item['recipeId']} ({len(item['ingredients'])} ingredients, {len(item['steps'])} steps)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
