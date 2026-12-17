"""
Reconciliation step (playbook Phase 5): GENERATING_RECIPE job -> ingredient events.

  transcript + visual observations
    -> Strands agent quotes ingredient and quantity words (checked against the transcript)
    -> quantity phrases classified, names normalised (deterministic)
    -> align_events merges speech and video, removes duplicate additions, flags conflicts
    -> jobs/{jobId}/reconciled.json

Runs in its own pipeline invocation so it always has the full Lambda time budget.
"""

import json
import logging
import time
from typing import Any

from botocore.exceptions import ClientError

from app import config
from app.estimation import service as estimation
from app.jobs import state
from app.jobs.model import job_pk
from app.pipeline import invoke
from app.reasoning import agent
from app.reasoning.align import align_events
from app.storage import aws
from app.transcription.service import load_transcript
from app.video_analysis.service import load_observations

log = logging.getLogger(__name__)


def _claim(job_id: str) -> bool:
    now = int(time.time())
    try:
        aws.table().update_item(
            Key={"PK": job_pk(job_id)},
            UpdateExpression="SET reconcileStartedAt = :now",
            ConditionExpression="#s = :gen AND (attribute_not_exists(reconcileStartedAt) OR reconcileStartedAt < :stale)",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":now": now, ":gen": "GENERATING_RECIPE", ":stale": now - config.PIPELINE_TIMEOUT_SECONDS},
        )
        return True
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False
        raise


def _summary(events: list[dict[str, Any]]) -> dict[str, int]:
    count = lambda status: sum(1 for e in events if e["matchStatus"] == status)  # noqa: E731
    return {
        "ingredients": len(events),
        "matched": count("matched"),
        "speechOnly": count("speech_only"),
        "visualOnly": count("visual_only"),
        "conflicted": count("conflicted"),
    }


def _stop_for_review(job_id: str, message: str, extra: dict[str, Any] | None = None) -> None:
    state.transition(job_id, ("GENERATING_RECIPE",), "NEEDS_REVIEW", set_attrs={"userFacingError": message, **(extra or {})})


def reconcile(job_id: str) -> None:
    job = state.load(job_id)
    if not job or job["status"] != "GENERATING_RECIPE":
        log.info("reconcile skipped", extra={"jobId": job_id, "status": job and job["status"]})
        return
    if not _claim(job_id):
        log.info("reconcile already running", extra={"jobId": job_id})
        return

    transcript = load_transcript(job)
    if transcript is None:
        raise RuntimeError("transcript missing for a job past transcription")
    visual = load_observations(job) if job.get("videoStatus") == "DONE" else None
    observations = (visual or {}).get("observations", [])

    try:
        extraction = agent.extract_mentions(transcript, observations, job)
    except agent.ExtractionFailed as e:
        log.warning("agent gave no usable answer", extra={"jobId": job_id, "reason": str(e)})
        _stop_for_review(
            job_id,
            "We heard the cook but couldn't reliably pick out the ingredients. Please check the transcript and try again.",
            {"errorCode": "REASONING_UNVALIDATED"},
        )
        return

    aligned = align_events(extraction["mentions"], observations)
    events = aligned["ingredientEvents"]
    summary = _summary(events)
    key = config.reconciled_key(job_id)
    document = {
        "jobId": job_id,
        "model": config.REASONING_MODEL_ID,
        "speechOnly": visual is None,
        "summary": summary,
        "ingredientEvents": events,
        "actions": aligned["actions"],
        "mentionCount": len(extraction["mentions"]),
        "rejected": extraction["rejected"],
        "attempts": extraction["attempts"],
    }
    aws.s3().put_object(
        Bucket=config.BUCKET_NAME,
        Key=key,
        Body=json.dumps(document, ensure_ascii=False).encode("utf-8"),
        ContentType="application/json; charset=utf-8",
    )
    aws.table().update_item(
        Key={"PK": job_pk(job_id)},
        UpdateExpression="SET reconciledS3Key = :k, ingredientEventCount = :n, conflictCount = :c",
        ExpressionAttributeValues={":k": key, ":n": summary["ingredients"], ":c": summary["conflicted"]},
    )
    log.info("reconciled", extra={"jobId": job_id, **summary, "rejected": len(extraction["rejected"]), "attempts": extraction["attempts"]})

    if not events:
        _stop_for_review(job_id, "We couldn't pick out any ingredients from what was said or seen.", {"errorCode": "NO_INGREDIENTS"})
        return

    if config.PIPELINE_LAST_STAGE == "RECONCILE":
        checks = f", {summary['conflicted']} to check" if summary["conflicted"] else ""
        _stop_for_review(
            job_id,
            f"We found {summary['ingredients']} ingredients ({summary['matched']} both heard and seen{checks}). "
            "Amounts and recipe writing are not switched on yet.",
        )
        return

    # Phase 6: deterministic quantity estimates (no model involved).
    counts = estimation.run(job, document)
    if config.PIPELINE_LAST_STAGE == "ESTIMATE":
        parts = [
            f"{counts['stated']} amounts the cook stated",
            f"{counts['estimated']} estimated",
            f"{counts['not_estimated']} kept as spoken",
        ]
        if counts["conflicted"]:
            parts.append(f"{counts['conflicted']} to check")
        _stop_for_review(
            job_id,
            f"We found {summary['ingredients']} ingredients: " + ", ".join(parts) + ". Recipe writing is not switched on yet.",
        )
        return

    # Phase 7: the recipe writer gets its own invocation (another agent call, full time budget).
    invoke.continue_pipeline(job_id, "write_recipe")


def load_reconciled(job: dict[str, Any]) -> dict[str, Any] | None:
    key = job.get("reconciledS3Key")
    if not key:
        return None
    return json.loads(aws.s3().get_object(Bucket=config.BUCKET_NAME, Key=key)["Body"].read())
