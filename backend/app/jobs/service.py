"""Job creation, upload signing and upload completion."""

import logging
import secrets
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from botocore.exceptions import ClientError

from app import config
from app.api.errors import conflict, not_found
from app.jobs import state
from app.jobs.model import STAGE_TEXT, job_pk, to_public
from app.pipeline.invoke import start_pipeline
from app.schemas.requests import CreateJobInput
from app.storage import aws

log = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z")


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(12)}"


def source_key(job_id: str, extension: str) -> str:
    return f"uploads/{job_id}/source{extension}"


def create_job(owner_id: str, req: CreateJobInput) -> dict[str, Any]:
    job_id = new_id("job")
    key = source_key(job_id, req.extension)
    now = _now()

    item = {
        "PK": job_pk(job_id),
        "entityType": "JOB",
        "jobId": job_id,
        "ownerId": owner_id,
        "status": "UPLOAD_PENDING",
        "stage": STAGE_TEXT["UPLOAD_PENDING"],
        "createdAt": _iso(now),
        "updatedAt": _iso(now),
        "sourceS3Key": key,
        "fileName": req.file_name,
        "mimeType": req.mime_type,
        "fileSize": req.file_size,
        "language": req.language,
        "ttl": int(time.time()) + config.PENDING_JOB_TTL_SECONDS,
    }
    if req.duration_ms is not None:
        item["durationMs"] = req.duration_ms
    for attr, value in (("title", req.title), ("cookName", req.cook_name), ("context", req.context)):
        if value:
            item[attr] = value

    aws.table().put_item(Item=item, ConditionExpression="attribute_not_exists(PK)")

    # Presigned POST: S3 itself rejects files over the size limit or with a different type.
    post = aws.s3().generate_presigned_post(
        Bucket=config.BUCKET_NAME,
        Key=key,
        Fields={"Content-Type": req.mime_type},
        Conditions=[
            {"Content-Type": req.mime_type},
            ["content-length-range", 1, config.MAX_UPLOAD_BYTES],
        ],
        ExpiresIn=config.UPLOAD_URL_TTL_SECONDS,
    )
    log.info("job created", extra={"jobId": job_id, "fileSize": req.file_size, "mimeType": req.mime_type})
    return {
        "jobId": job_id,
        "upload": {"method": "POST", "url": post["url"], "fields": post["fields"]},
        "expiresAt": _iso(now + timedelta(seconds=config.UPLOAD_URL_TTL_SECONDS)),
    }


def _get_owned_job(owner_id: str, job_id: str) -> dict[str, Any]:
    item = aws.table().get_item(Key={"PK": job_pk(job_id)}, ConsistentRead=True).get("Item")
    # Same answer for "missing" and "someone else's" so job IDs can't be probed.
    if not item or item.get("ownerId") != owner_id:
        raise not_found("We could not find that recipe job.")
    return item


def get_job(owner_id: str, job_id: str) -> dict[str, Any]:
    return to_public(_get_owned_job(owner_id, job_id))


def complete_job(owner_id: str, job_id: str) -> dict[str, Any]:
    """
    Called by the browser after its upload finishes. The browser's word is not
    trusted: the object is checked in S3 first. Safe to call repeatedly.
    """
    job = _get_owned_job(owner_id, job_id)
    if job["status"] != "UPLOAD_PENDING":
        return to_public(job)  # already completed (or failed) — idempotent

    try:
        head = aws.s3().head_object(Bucket=config.BUCKET_NAME, Key=job["sourceS3Key"])
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
            raise conflict("We haven't received the video yet. Please try the upload again.", "UPLOAD_NOT_FOUND") from None
        raise

    size = head.get("ContentLength", 0)
    content_type = head.get("ContentType", "")
    if size != int(job["fileSize"]) or content_type != job["mimeType"]:
        log.warning(
            "upload mismatch",
            extra={"jobId": job_id, "expectedSize": int(job["fileSize"]), "actualSize": size, "contentType": content_type},
        )
        aws.s3().delete_object(Bucket=config.BUCKET_NAME, Key=job["sourceS3Key"])
        state.fail(
            job_id, ("UPLOAD_PENDING",), "UPLOAD_MISMATCH", "The uploaded file didn't match what was expected. Please upload it again."
        )
        return get_job(owner_id, job_id)

    won = state.transition(job_id, ("UPLOAD_PENDING",), "QUEUED", remove_attrs=("ttl",))
    if won:
        log.info("upload verified, job queued", extra={"jobId": job_id, "fileSize": size})
        try:
            start_pipeline(job_id)
        except Exception:
            log.exception("could not start pipeline", extra={"jobId": job_id})
            state.fail(job_id, ("QUEUED",), "PIPELINE_START_FAILED", "We couldn't start making the recipe. Please upload the video again.")
    # If not won, a concurrent call already queued it; return whatever state it produced.
    return get_job(owner_id, job_id)


def get_transcript(owner_id: str, job_id: str) -> dict[str, Any]:
    """What we heard: the normalised speech events for a job (owner only)."""
    from app.transcription.service import load_transcript

    job = _get_owned_job(owner_id, job_id)
    transcript = load_transcript(job)
    if transcript is None:
        raise not_found("There is no transcript for this job yet.")
    return transcript


def get_observations(owner_id: str, job_id: str) -> dict[str, Any]:
    """What we saw: Nova's validated visual observations for a job (owner only)."""
    from app.video_analysis.service import load_observations

    job = _get_owned_job(owner_id, job_id)
    observations = load_observations(job)
    if observations is None:
        raise not_found("There are no video observations for this job yet.")
    return observations
