"""
Joins the speech and video branches. Both branches call `try_advance` when they
finish; only the call that sees both results moves the job on, and the guarded
transition makes that happen exactly once.

Ordering that makes this safe (all reads are strongly consistent):
  video branch:   write videoStatus  -> then read job status
  speech branch:  write status       -> then read videoStatus
"""

import logging

from app import config
from app.jobs import state
from app.pipeline.invoke import continue_pipeline

log = logging.getLogger(__name__)

VIDEO_FINISHED = ("DONE", "FAILED")


def try_advance(job_id: str) -> None:
    job = state.load(job_id)
    if not job or job["status"] != "ANALYSING_VIDEO":
        return
    video = job.get("videoStatus")
    if video not in VIDEO_FINISHED:
        log.info("waiting for video branch", extra={"jobId": job_id, "videoStatus": video})
        return

    speech_only = video == "FAILED"
    if config.PIPELINE_LAST_STAGE == "ANALYSING_VIDEO":
        heard = int(job.get("speechSegmentCount", 0))
        if speech_only:
            message = f"We heard the cook ({heard} lines), but couldn't analyse the video, so this would be a speech-only recipe."
        else:
            seen = int(job.get("visualObservationCount", 0))
            message = f"We heard the cook ({heard} lines) and saw {seen} cooking moments."
        state.transition(
            job_id,
            ("ANALYSING_VIDEO",),
            "NEEDS_REVIEW",
            set_attrs={"userFacingError": message + " Recipe writing is not switched on yet.", "speechOnly": speech_only},
        )
    else:
        won = state.transition(job_id, ("ANALYSING_VIDEO",), "GENERATING_RECIPE", set_attrs={"speechOnly": speech_only})
        if won:
            # Reconciliation gets its own invocation (and full time budget), whichever branch got here last.
            continue_pipeline(job_id, "reconcile")
