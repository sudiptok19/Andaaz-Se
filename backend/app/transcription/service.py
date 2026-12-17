"""Speech branch: start Transcribe for a queued job, and handle its completion event."""

import json
import logging
from typing import Any

from botocore.exceptions import ClientError

from app import config
from app.jobs import state
from app.storage import aws
from app.transcription.normalise import normalise
from app.transcription.request import build_start_request, job_id_from_transcribe_name, user_message_for_failure

log = logging.getLogger(__name__)


def _transcribe():
    import boto3

    return boto3.client("transcribe", region_name=config.AWS_REGION)


def describe(transcribe_job_name: str) -> dict:
    """Current state of a Transcribe job, in the same shape as the EventBridge event detail."""
    job = _transcribe().get_transcription_job(TranscriptionJobName=transcribe_job_name)["TranscriptionJob"]
    return {k: job[k] for k in ("TranscriptionJobName", "TranscriptionJobStatus", "FailureReason") if k in job}


def start(job_id: str) -> None:
    """QUEUED -> TRANSCRIBING. Safe to call twice."""
    job = state.load(job_id)
    if not job or job["status"] != "QUEUED":
        log.info("start skipped", extra={"jobId": job_id, "status": job and job["status"]})
        return

    request = build_start_request(job, config.BUCKET_NAME)
    try:
        _transcribe().start_transcription_job(**request)
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code")
        if code == "ConflictException":
            log.info("transcribe job already exists", extra={"jobId": job_id})  # a retry; carry on
        elif code == "BadRequestException":
            log.warning("transcribe rejected request", extra={"jobId": job_id, "reason": str(e)})
            error_code, message = user_message_for_failure(str(e), job["sourceS3Key"])
            state.fail(job_id, ("QUEUED",), error_code, message, failed_stage="TRANSCRIBING")
            return
        else:
            raise

    state.transition(
        job_id,
        ("QUEUED",),
        "TRANSCRIBING",
        set_attrs={"transcribeJobName": request["TranscriptionJobName"]},
    )


def _after_transcription(job_id: str) -> None:
    """Speech is done: wait for (or join with) the video branch, which runs in parallel."""
    from app.pipeline import join

    state.transition(job_id, ("TRANSCRIBING",), "ANALYSING_VIDEO")
    join.try_advance(job_id)


def on_transcribe_event(detail: dict[str, Any]) -> None:
    """Handles an EventBridge 'Transcribe Job State Change' event (COMPLETED or FAILED)."""
    name = detail.get("TranscriptionJobName", "")
    job_id = job_id_from_transcribe_name(name)
    if not job_id:
        return
    job = state.load(job_id)
    if not job or job["status"] != "TRANSCRIBING":
        log.info("event ignored", extra={"jobId": job_id, "status": job and job["status"]})  # duplicate or stale
        return

    status = detail.get("TranscriptionJobStatus")
    if status == "FAILED":
        reason = detail.get("FailureReason", "")
        log.warning("transcription failed", extra={"jobId": job_id, "reason": reason})
        code, message = user_message_for_failure(reason, job["sourceS3Key"])
        state.fail(job_id, ("TRANSCRIBING",), code, message, failed_stage="TRANSCRIBING")
        return
    if status != "COMPLETED":
        return

    raw_obj = aws.s3().get_object(Bucket=config.BUCKET_NAME, Key=config.transcribe_output_key(job_id))
    raw = json.loads(raw_obj["Body"].read())
    transcript = normalise(raw, job.get("language", "auto"))

    if not transcript["segments"]:
        state.fail(
            job_id,
            ("TRANSCRIBING",),
            "NO_SPEECH",
            "We couldn't hear any speech in this recording. Ask the cook to talk through what they're doing, then record again.",
            failed_stage="TRANSCRIBING",
        )
        return

    key = config.transcript_key(job_id)
    aws.s3().put_object(
        Bucket=config.BUCKET_NAME,
        Key=key,
        Body=json.dumps({"jobId": job_id, **transcript}, ensure_ascii=False).encode("utf-8"),
        ContentType="application/json; charset=utf-8",
    )
    aws.table().update_item(
        Key={"PK": job["PK"]},
        UpdateExpression="SET transcriptS3Key = :k, detectedLanguages = :l, speechSegmentCount = :n",
        ExpressionAttributeValues={":k": key, ":l": transcript["languages"], ":n": len(transcript["segments"])},
    )
    log.info(
        "transcript saved",
        extra={"jobId": job_id, "segments": len(transcript["segments"]), "languages": transcript["languages"]},
    )
    _after_transcription(job_id)


def load_transcript(job: dict[str, Any]) -> dict[str, Any] | None:
    key = job.get("transcriptS3Key")
    if not key:
        return None
    obj = aws.s3().get_object(Bucket=config.BUCKET_NAME, Key=key)
    return json.loads(obj["Body"].read())
