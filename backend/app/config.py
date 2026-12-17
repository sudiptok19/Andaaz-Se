"""Runtime configuration, read once from the Lambda environment."""

import os

TABLE_NAME = os.environ.get("TABLE_NAME", "")
BUCKET_NAME = os.environ.get("BUCKET_NAME", "")
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")

MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_BYTES", str(300 * 1024 * 1024)))
UPLOAD_URL_TTL_SECONDS = int(os.environ.get("UPLOAD_URL_TTL_SECONDS", "900"))
PLAYBACK_URL_TTL_SECONDS = 900

# Jobs that never finish uploading are cleaned up by DynamoDB TTL.
PENDING_JOB_TTL_SECONDS = 24 * 3600

# Extension -> canonical MIME type. The browser's reported type must be one of these.
ALLOWED_VIDEO_TYPES: dict[str, str] = {
    ".mp4": "video/mp4",
    ".m4v": "video/x-m4v",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
}

# Amazon Transcribe language codes offered in the UI ("auto" = identify language).
# Phase 3 re-verifies these against the deployed region.
ALLOWED_LANGUAGES = {
    "auto",
    "hi-IN",
    "bn-IN",
    "ta-IN",
    "te-IN",
    "mr-IN",
    "gu-IN",
    "kn-IN",
    "ml-IN",
    "pa-IN",
    "en-IN",
}

MAX_TITLE_LEN = 80
MAX_COOK_NAME_LEN = 40
MAX_CONTEXT_LEN = 300
MAX_DURATION_MS = 10 * 60 * 1000 + 5000  # 10 minutes, plus slack for container rounding

# ---- Phase 3: processing pipeline
PIPELINE_FUNCTION_NAME = os.environ.get("PIPELINE_FUNCTION_NAME", "")
TRANSCRIBE_JOB_PREFIX = "andaaz-"

# The last stage switched on. Jobs that finish this stage stop with NEEDS_REVIEW
# until later phases add the remaining stages.
PIPELINE_LAST_STAGE = os.environ.get("PIPELINE_LAST_STAGE", "RECIPE")


# S3 layout:  uploads/{jobId}/source.ext   (original video, kept until deleted)
#             work/{jobId}/...             (raw service output, expires after 7 days)
#             jobs/{jobId}/...             (normalised artefacts the recipe is built from)
def transcribe_output_key(job_id: str) -> str:
    return f"work/{job_id}/transcribe/raw.json"


def transcript_key(job_id: str) -> str:
    return f"jobs/{job_id}/transcript.json"


# ---- Phase 4: video branch (Amazon Bedrock / Nova)
# Nova 2 Lite reads MP4/MOV/WebM straight from S3 (<= 1 GB), sampling ~1 frame/second.
# In us-east-1 it is offered through the "us." cross-region inference profile.
BEDROCK_VIDEO_MODEL_ID = os.environ.get("BEDROCK_VIDEO_MODEL_ID", "us.amazon.nova-2-lite-v1:0")
# 2 attempts x 120 s stays inside the 300 s Lambda timeout, so a hung call is always caught.
VIDEO_CALL_TIMEOUT_SECONDS = int(os.environ.get("VIDEO_CALL_TIMEOUT_SECONDS", "120"))
# A RUNNING claim older than this is treated as abandoned (e.g. a Lambda timeout) and may be retried.
VIDEO_CLAIM_STALE_SECONDS = 300  # = the pipeline Lambda timeout
MAX_OBSERVATIONS = 40


def visual_key(job_id: str) -> str:
    return f"jobs/{job_id}/visual.json"


# ---- Phase 5: reconciliation (Strands agent on Bedrock)
REASONING_MODEL_ID = os.environ.get("REASONING_MODEL_ID", "us.amazon.nova-2-lite-v1:0")
REASONING_CALL_TIMEOUT_SECONDS = 60  # text-only calls on a short transcript
REASONING_TOKEN_BUDGET = 60_000  # hard cap per reconciliation, across both attempts' turns
PIPELINE_TIMEOUT_SECONDS = 300  # = the pipeline Lambda timeout; older claims are treated as abandoned


def reconciled_key(job_id: str) -> str:
    return f"jobs/{job_id}/reconciled.json"


def estimates_key(job_id: str) -> str:
    return f"jobs/{job_id}/estimates.json"


# ---- Phase 8: hardening
FAILED_TAG_KEY = "andaaz-status"  # failed jobs' videos get this tag; a lifecycle rule deletes them
FAILED_TAG_VALUE = "failed"
SWEEP_MAX_NUDGES = 2  # times the sweeper restarts a stuck step before failing the job
SWEEP_QUEUED_AFTER = 5 * 60  # seconds in a stage before the sweeper looks at it
SWEEP_TRANSCRIBE_CHECK_AFTER = 3 * 60
SWEEP_TRANSCRIBE_GIVE_UP_AFTER = 75 * 60  # Transcribe handles <= 1 h audio; our clips are <= 10 min
SWEEP_VIDEO_GIVE_UP_AFTER = 10 * 60
SWEEP_STEP_STALE_AFTER = 330  # a claimed step older than the Lambda timeout (+30 s) is dead
