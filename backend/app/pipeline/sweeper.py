"""
Sweeper (playbook Phase 8): runs every few minutes and makes sure no job waits forever.

Each step of the pipeline is idempotent, so the sweeper can safely re-send a step that was lost:

  QUEUED            the API's invoke was lost              -> re-send start + analyse_video
  TRANSCRIBING      EventBridge's event was lost           -> ask Transcribe, replay the event
  ANALYSING_VIDEO   video branch crashed / never started   -> continue speech-only
                    both branches done but join missed     -> join again
  GENERATING_RECIPE reconcile / write_recipe lost or dead  -> re-send that step

A step is re-sent at most SWEEP_MAX_NUDGES times; after that the job fails with a clear message.
"""

import logging
import time
from datetime import UTC, datetime
from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from app import config
from app.jobs import state
from app.jobs.model import job_pk
from app.pipeline import invoke, join
from app.storage import aws
from app.transcription import service as transcription

log = logging.getLogger(__name__)

TIMEOUT_MESSAGE = "This took much longer than it should, so we stopped. Please upload the video again."


def _age_seconds(iso: str | None) -> float:
    if not iso:
        return 0.0
    then = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return (datetime.now(UTC) - then).total_seconds()


def _nudge(job: dict[str, Any], actions: tuple[str, ...], reason: str) -> str:
    """Re-send pipeline steps, or fail the job once the nudge budget is spent."""
    job_id = job["jobId"]
    if int(job.get("sweepNudges", 0)) >= config.SWEEP_MAX_NUDGES:
        state.fail(job_id, (job["status"],), "PIPELINE_TIMEOUT", TIMEOUT_MESSAGE, failed_stage=job["status"])
        log.warning("sweeper failed a stuck job", extra={"jobId": job_id, "status": job["status"], "reason": reason})
        return "failed"
    aws.table().update_item(
        Key={"PK": job_pk(job_id)},
        UpdateExpression="ADD sweepNudges :one",
        ExpressionAttributeValues={":one": 1},
    )
    for action in actions:
        invoke.continue_pipeline(job_id, action)
    log.info("sweeper re-sent steps", extra={"jobId": job_id, "actions": list(actions), "reason": reason})
    return "nudged"


def _stale(epoch: Any) -> bool:
    return epoch is not None and time.time() - int(epoch) > config.SWEEP_STEP_STALE_AFTER


def _check_transcribe(job: dict[str, Any], age: float) -> str:
    name = job.get("transcribeJobName")
    if not name:
        return _nudge(job, ("start",), "no transcription job recorded")
    try:
        detail = transcription.describe(name)
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") in ("BadRequestException", "NotFoundException"):
            return _nudge(job, ("start",), "transcription job not found")
        raise
    if detail["TranscriptionJobStatus"] in ("COMPLETED", "FAILED"):
        transcription.on_transcribe_event(detail)  # the EventBridge event never arrived: replay it
        log.info("sweeper replayed a Transcribe result", extra={"jobId": job["jobId"], "status": detail["TranscriptionJobStatus"]})
        return "replayed"
    if age > config.SWEEP_TRANSCRIBE_GIVE_UP_AFTER:
        state.fail(job["jobId"], ("TRANSCRIBING",), "TRANSCRIBE_TIMEOUT", TIMEOUT_MESSAGE, failed_stage="TRANSCRIBING")
        return "failed"
    return "waiting"


def _check_video(job: dict[str, Any], age: float) -> str:
    from app.video_analysis import service as video

    status = job.get("videoStatus")
    if status in ("DONE", "FAILED"):
        join.try_advance(job["jobId"])  # both halves are done; the join was missed
        return "joined"
    if (status == "RUNNING" and _stale(job.get("videoStartedAt"))) or (status is None and age > config.SWEEP_VIDEO_GIVE_UP_AFTER):
        video.mark_failed(job["jobId"], "VIDEO_TIMEOUT")  # continue speech-only rather than wait
        return "speech_only"
    return "waiting"


def _check_recipe(job: dict[str, Any], age: float) -> str:
    if not job.get("estimatesS3Key"):
        started = job.get("reconcileStartedAt")
        if _stale(started) or (started is None and age > config.SWEEP_QUEUED_AFTER):
            return _nudge(job, ("reconcile",), "reconciliation lost or timed out")
        return "waiting"
    started = job.get("recipeStartedAt")
    # recipe step: measured from when estimates were written (stage age is no help: reconcile ran first)
    if _stale(started) or (started is None and time.time() - int(job.get("reconcileStartedAt", 0)) > config.SWEEP_STEP_STALE_AFTER * 2):
        return _nudge(job, ("write_recipe",), "recipe writing lost or timed out")
    return "waiting"


def check_job(job_id: str) -> str:
    job = state.load(job_id)
    if not job or job["status"] not in state.ACTIVE_STATUSES:
        return "inactive"
    age = _age_seconds(job.get("GSI2SK") or job.get("updatedAt"))
    status = job["status"]
    if status == "QUEUED":
        return _nudge(job, ("start", "analyse_video"), "never started") if age > config.SWEEP_QUEUED_AFTER else "waiting"
    if status == "TRANSCRIBING":
        return _check_transcribe(job, age) if age > config.SWEEP_TRANSCRIBE_CHECK_AFTER else "waiting"
    if status == "ANALYSING_VIDEO":
        return _check_video(job, age)
    return _check_recipe(job, age)


def sweep() -> dict[str, int]:
    """Check every active job. One job's error never stops the rest."""
    counts: dict[str, int] = {}
    kwargs: dict[str, Any] = {"IndexName": "GSI2", "KeyConditionExpression": Key("GSI2PK").eq(state.ACTIVE_INDEX_PK)}
    while True:
        try:
            page = aws.table().query(**kwargs)
        except ClientError as e:
            message = e.response.get("Error", {}).get("Message", "")
            if "backfilling" in message:  # the index is still being built (first deploy): try next time
                log.info("sweep skipped: active-jobs index is still being built")
                return {"skipped": 1}
            raise
        for item in page.get("Items", []):
            job_id = item["PK"].removeprefix("JOB#")
            try:
                outcome = check_job(job_id)
            except Exception:
                log.exception("sweeper could not check a job", extra={"jobId": job_id})
                outcome = "error"
            counts[outcome] = counts.get(outcome, 0) + 1
        if "LastEvaluatedKey" not in page:
            break
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    log.info("sweep finished", extra={"counts": counts})
    return counts


def backfill_active_index() -> int:
    """One-off: add active jobs created before the index existed. Safe to run again."""
    added = 0
    kwargs: dict[str, Any] = {
        "FilterExpression": "entityType = :job AND #s IN (:q, :t, :a, :g) AND attribute_not_exists(GSI2PK)",
        "ExpressionAttributeNames": {"#s": "status"},
        "ExpressionAttributeValues": {
            ":job": "JOB",
            ":q": "QUEUED",
            ":t": "TRANSCRIBING",
            ":a": "ANALYSING_VIDEO",
            ":g": "GENERATING_RECIPE",
        },
    }
    while True:
        page = aws.table().scan(**kwargs)
        for item in page.get("Items", []):
            aws.table().update_item(
                Key={"PK": item["PK"]},
                UpdateExpression="SET GSI2PK = :a, GSI2SK = :t",
                ExpressionAttributeValues={":a": state.ACTIVE_INDEX_PK, ":t": item.get("updatedAt") or item.get("createdAt")},
            )
            added += 1
        if "LastEvaluatedKey" not in page:
            break
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    log.info("active index backfilled", extra={"added": added})
    return added
