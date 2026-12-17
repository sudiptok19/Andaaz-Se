"""Job record shape and status vocabulary (playbook §7)."""

from typing import Any

STATUSES = (
    "UPLOAD_PENDING",
    "QUEUED",
    "TRANSCRIBING",
    "ANALYSING_VIDEO",
    "GENERATING_RECIPE",
    "COMPLETED",
    "NEEDS_REVIEW",
    "FAILED",
)
TERMINAL = {"COMPLETED", "NEEDS_REVIEW", "FAILED"}

# The human-readable stage shown while each status is current.
STAGE_TEXT = {
    "UPLOAD_PENDING": "Waiting for the video",
    "QUEUED": "Waiting for a free kitchen helper",
    "TRANSCRIBING": "Listening to the cook's words",
    "ANALYSING_VIDEO": "Watching ingredients and actions",
    "GENERATING_RECIPE": "Matching words to moments and writing the recipe",
    "COMPLETED": "Recipe ready",
    "NEEDS_REVIEW": "Recipe ready — some parts need a family check",
    "FAILED": "Stopped",
}


def job_pk(job_id: str) -> str:
    return f"JOB#{job_id}"


def to_public(item: dict[str, Any]) -> dict[str, Any]:
    """The job as the frontend sees it. Never exposes S3 keys or internal error detail."""
    status = item["status"]
    return {
        "jobId": item["jobId"],
        "status": status,
        "stage": item.get("stage") or STAGE_TEXT[status],
        "createdAt": item["createdAt"],
        "recipeId": item.get("recipeId"),
        "error": item.get("userFacingError") if status in ("FAILED", "NEEDS_REVIEW") else None,
        "failedStage": item.get("failedStage"),
        "hasTranscript": bool(item.get("transcriptS3Key")),
        "hasObservations": bool(item.get("visualObservationsS3Key")),
        "speechOnly": bool(item.get("speechOnly", False)),
        "title": item.get("title"),
    }
