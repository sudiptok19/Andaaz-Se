"""
Processing pipeline Lambda. Two kinds of trigger:

  {"action": "start", "jobId": ...}          async invoke from the API after upload verification
  EventBridge "Transcribe Job State Change"   when Amazon Transcribe finishes

Unexpected errors mark the job FAILED (with a safe message) instead of leaving it stuck.
"""

import logging
from typing import Any

from app.jobs import state
from app.transcription import service as transcription

log = logging.getLogger()
log.setLevel(logging.INFO)

ACTIVE = ("QUEUED", "TRANSCRIBING", "ANALYSING_VIDEO", "GENERATING_RECIPE")


def _job_id_of(event: dict[str, Any]) -> str | None:
    if event.get("action") == "start":
        return event.get("jobId")
    name = (event.get("detail") or {}).get("TranscriptionJobName", "")
    return transcription.job_id_from_transcribe_name(name)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    job_id = _job_id_of(event)
    try:
        if event.get("action") == "start" and job_id:
            transcription.start(job_id)
        elif event.get("source") == "aws.transcribe":
            transcription.on_transcribe_event(event.get("detail") or {})
        else:
            log.warning("unrecognised event", extra={"keys": sorted(event.keys())})
    except Exception:
        log.exception("pipeline step failed", extra={"jobId": job_id})
        if job_id:
            job = state.load(job_id)
            if job and job["status"] in ACTIVE:
                state.fail(
                    job_id,
                    ACTIVE,
                    "PIPELINE_ERROR",
                    "Something went wrong while making this recipe. Please upload the video again.",
                    failed_stage=job["status"] if job["status"] != "QUEUED" else "TRANSCRIBING",
                )
    return {"ok": True}
