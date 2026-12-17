"""
Processing pipeline Lambda. Triggers:

  {"action": "start", "jobId": ...}           async invoke from the API: start Transcribe
  {"action": "analyse_video", "jobId": ...}   async invoke from the API: Nova video branch (runs in parallel)
  {"action": "reconcile", "jobId": ...}       self-invoke after the join: Strands reconciliation + estimates
  {"action": "write_recipe", "jobId": ...}    self-invoke after estimates: recipe writer, save, complete
  EventBridge "Transcribe Job State Change"    when Amazon Transcribe finishes
  {"action": "sweep"}                         every 5 minutes: restart or fail stuck jobs
  {"action": "backfill_active_index"}         one-off, by hand: index jobs created before Phase 8

Unexpected errors never leave a job stuck: a speech-branch error fails the job;
a video-branch error marks only the video as failed so the recipe can go speech-only.
"""

import logging
from typing import Any

from app.jobs import state
from app.pipeline import sweeper
from app.reasoning import service as reasoning
from app.recipe import service as recipe
from app.transcription import service as transcription
from app.video_analysis import service as video

log = logging.getLogger()
log.setLevel(logging.INFO)

ACTIVE = ("QUEUED", "TRANSCRIBING", "ANALYSING_VIDEO", "GENERATING_RECIPE")


def _job_id_of(event: dict[str, Any]) -> str | None:
    if event.get("action") in ("start", "analyse_video", "reconcile", "write_recipe"):
        return event.get("jobId")
    name = (event.get("detail") or {}).get("TranscriptionJobName", "")
    return transcription.job_id_from_transcribe_name(name)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    action = event.get("action")
    if action == "sweep":
        return {"ok": True, "counts": sweeper.sweep()}
    if action == "backfill_active_index":
        return {"ok": True, "added": sweeper.backfill_active_index()}
    job_id = _job_id_of(event)
    try:
        if action == "start" and job_id:
            transcription.start(job_id)
        elif action == "reconcile" and job_id:
            reasoning.reconcile(job_id)
        elif action == "write_recipe" and job_id:
            recipe.write_recipe(job_id)
        elif action == "analyse_video" and job_id:
            video.analyse(job_id)
        elif event.get("source") == "aws.transcribe":
            transcription.on_transcribe_event(event.get("detail") or {})
        else:
            log.warning("unrecognised event", extra={"keys": sorted(event.keys())})
    except Exception:
        log.exception("pipeline step failed", extra={"jobId": job_id, "action": action})
        if not job_id:
            return {"ok": False}
        if action == "analyse_video":
            video.mark_failed(job_id, "VIDEO_PIPELINE_ERROR")
            return {"ok": False}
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
