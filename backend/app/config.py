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
