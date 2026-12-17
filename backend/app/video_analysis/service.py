"""
Video branch: ask Nova for structured visual observations of the cooking video.

The branch never changes the job's main status. It records videoStatus
(RUNNING -> DONE | FAILED) and then asks the join step to move the job on.
If it fails, the recipe continues from speech alone (playbook §4.3, §8).
"""

import json
import logging
import time
from typing import Any

from botocore.config import Config
from botocore.exceptions import ClientError

from app import config
from app.jobs import state
from app.jobs.model import job_pk
from app.pipeline import join
from app.storage import aws
from app.video_analysis.request import build_converse_request
from app.video_analysis.validate import NoStructuredOutput, extract_tool_input, validate_observations

log = logging.getLogger(__name__)

STOPPED = ("FAILED", "NEEDS_REVIEW", "COMPLETED")


def _bedrock():
    import boto3

    return boto3.client(
        "bedrock-runtime",
        region_name=config.AWS_REGION,
        config=Config(read_timeout=config.VIDEO_CALL_TIMEOUT_SECONDS, retries={"max_attempts": 2, "mode": "standard"}),
    )


def _claim(job_id: str) -> bool:
    """Mark the branch RUNNING unless it already ran (or is running and not stale)."""
    now = int(time.time())
    try:
        aws.table().update_item(
            Key={"PK": job_pk(job_id)},
            UpdateExpression="SET videoStatus = :running, videoStartedAt = :now",
            ConditionExpression="attribute_not_exists(videoStatus) OR (videoStatus = :running AND videoStartedAt < :stale)",
            ExpressionAttributeValues={":running": "RUNNING", ":now": now, ":stale": now - config.VIDEO_CLAIM_STALE_SECONDS},
        )
        return True
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False
        raise


def _finish(job_id: str, status: str, attrs: dict[str, Any]) -> None:
    names = {"#vs": "videoStatus"}
    values: dict[str, Any] = {":s": status, ":done": "DONE"}
    sets = ["#vs = :s"]
    for i, (k, v) in enumerate(attrs.items()):
        names[f"#a{i}"] = k
        values[f":a{i}"] = v
        sets.append(f"#a{i} = :a{i}")
    try:
        aws.table().update_item(
            Key={"PK": job_pk(job_id)},
            UpdateExpression="SET " + ", ".join(sets),
            # A finished result is never overwritten (e.g. by a late error or a duplicate run).
            ConditionExpression="attribute_exists(PK) AND (attribute_not_exists(#vs) OR #vs <> :done)",
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
        )
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise
    join.try_advance(job_id)


def mark_failed(job_id: str, code: str) -> None:
    """Video failed: record it and let the job continue speech-only."""
    log.warning("video branch failed; continuing speech-only", extra={"jobId": job_id, "code": code})
    _finish(job_id, "FAILED", {"videoErrorCode": code})


def analyse(job_id: str) -> None:
    job = state.load(job_id)
    if not job or job["status"] in STOPPED:
        log.info("video analysis skipped", extra={"jobId": job_id, "status": job and job["status"]})
        return
    if not _claim(job_id):
        log.info("video analysis already claimed", extra={"jobId": job_id})
        return

    request = build_converse_request(job, config.BUCKET_NAME)
    try:
        response = _bedrock().converse(**request)
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code", "ClientError")
        log.warning("bedrock call failed", extra={"jobId": job_id, "code": code, "reason": str(e)[:300]})
        mark_failed(job_id, f"BEDROCK_{code}")
        return

    usage = response.get("usage") or {}
    try:
        tool_input = extract_tool_input(response)
        duration = job.get("durationMs")
        observations, dropped = validate_observations(tool_input, int(duration) if duration else None)
    except NoStructuredOutput as e:
        log.warning("no structured output", extra={"jobId": job_id, "reason": str(e)})
        mark_failed(job_id, "NO_STRUCTURED_OUTPUT")
        return

    key = config.visual_key(job_id)
    document = {
        "jobId": job_id,
        "model": config.BEDROCK_VIDEO_MODEL_ID,
        "observations": observations,
        "overallNotes": (tool_input.get("overallNotes") or "")[:500] if isinstance(tool_input.get("overallNotes"), str) else "",
        "droppedCount": dropped,
    }
    aws.s3().put_object(
        Bucket=config.BUCKET_NAME,
        Key=key,
        Body=json.dumps(document, ensure_ascii=False).encode("utf-8"),
        ContentType="application/json; charset=utf-8",
    )
    log.info(
        "visual observations saved",
        extra={
            "jobId": job_id,
            "observations": len(observations),
            "dropped": dropped,
            "inputTokens": usage.get("inputTokens"),
            "outputTokens": usage.get("outputTokens"),
        },
    )
    _finish(job_id, "DONE", {"visualObservationsS3Key": key, "visualObservationCount": len(observations)})


def load_observations(job: dict[str, Any]) -> dict[str, Any] | None:
    key = job.get("visualObservationsS3Key")
    if not key:
        return None
    obj = aws.s3().get_object(Bucket=config.BUCKET_NAME, Key=key)
    return json.loads(obj["Body"].read())
