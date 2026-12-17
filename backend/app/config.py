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

# ---- Phase 3: processing pipeline
PIPELINE_FUNCTION_NAME = os.environ.get("PIPELINE_FUNCTION_NAME", "")
TRANSCRIBE_JOB_PREFIX = "andaaz-"

# The last stage switched on. Jobs that finish this stage stop with NEEDS_REVIEW
# until later phases add the remaining stages.
PIPELINE_LAST_STAGE = os.environ.get("PIPELINE_LAST_STAGE", "TRANSCRIBING")


# S3 layout:  uploads/{jobId}/source.ext   (original video, kept until deleted)
#             work/{jobId}/...             (raw service output, expires after 7 days)
#             jobs/{jobId}/...             (normalised artefacts the recipe is built from)
def transcribe_output_key(job_id: str) -> str:
    return f"work/{job_id}/transcribe/raw.json"


def transcript_key(job_id: str) -> str:
    return f"jobs/{job_id}/transcript.json"
