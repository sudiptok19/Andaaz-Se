"""
Builds the StartTranscriptionJob request for a job. Pure function — easy to test.

Language handling (verified against the Transcribe docs, Dec 2026):
- All ten offered languages support batch transcription.
- Multi-language identification (code-switching, e.g. Hinglish) supports only
  hi-IN, ta-IN, te-IN and en-IN, so those are paired with en-IN.
- Other languages are transcribed with a fixed LanguageCode.
- "auto" uses single-language identification over all offered languages.
Supported batch formats include MP4 and WebM, but not MOV.
"""

from typing import Any

from app import config

# Cooks commonly switch into English mid-sentence. Only these support multi-language ID.
CODE_SWITCH_PAIRS: dict[str, list[str]] = {
    "hi-IN": ["hi-IN", "en-IN"],
    "ta-IN": ["ta-IN", "en-IN"],
    "te-IN": ["te-IN", "en-IN"],
}

AUTO_LANGUAGE_OPTIONS = sorted(config.ALLOWED_LANGUAGES - {"auto"})

# Extension -> Transcribe MediaFormat. MOV is not a documented Transcribe format; it is a
# QuickTime container like MP4, so we try it as "mp4" and report a clear error if rejected.
MEDIA_FORMAT = {".mp4": "mp4", ".m4v": "mp4", ".mov": "mp4", ".webm": "webm"}


def transcribe_job_name(job_id: str) -> str:
    return f"{config.TRANSCRIBE_JOB_PREFIX}{job_id}"


def job_id_from_transcribe_name(name: str) -> str | None:
    if not name.startswith(config.TRANSCRIBE_JOB_PREFIX):
        return None
    return name[len(config.TRANSCRIBE_JOB_PREFIX) :]


def build_start_request(job: dict[str, Any], bucket: str) -> dict[str, Any]:
    key: str = job["sourceS3Key"]
    extension = key[key.rfind(".") :].lower()
    request: dict[str, Any] = {
        "TranscriptionJobName": transcribe_job_name(job["jobId"]),
        "Media": {"MediaFileUri": f"s3://{bucket}/{key}"},
        "MediaFormat": MEDIA_FORMAT.get(extension, "mp4"),
        "OutputBucketName": bucket,
        "OutputKey": config.transcribe_output_key(job["jobId"]),
        "Tags": [{"Key": "app", "Value": "andaaz-se"}],
    }
    language = job.get("language", "auto")
    if language == "auto":
        request["IdentifyLanguage"] = True
        request["LanguageOptions"] = AUTO_LANGUAGE_OPTIONS
    elif language in CODE_SWITCH_PAIRS:
        request["IdentifyMultipleLanguages"] = True
        request["LanguageOptions"] = CODE_SWITCH_PAIRS[language]
    else:
        request["LanguageCode"] = language
    return request


def user_message_for_failure(reason: str, source_key: str) -> tuple[str, str]:
    """Map Transcribe's FailureReason to (errorCode, safe user-facing message)."""
    r = reason.lower()
    if "format" in r or "codec" in r or "unsupported" in r:
        if source_key.lower().endswith(".mov"):
            return (
                "UNSUPPORTED_MOV",
                "We couldn't read the sound from this .mov video. On iPhone, share it as MP4 "
                "(or set Camera → Formats → Most Compatible) and upload again.",
            )
        return ("UNSUPPORTED_MEDIA", "We couldn't read the sound in this video file. Please try an MP4 recording.")
    if "too short" in r or "audiotooshort" in r:
        return ("AUDIO_TOO_SHORT", "This recording is too short to hear anything. Please record at least a few seconds of cooking.")
    if "too long" in r or "audiotoolong" in r:
        return ("AUDIO_TOO_LONG", "This recording is too long. Please trim it to under 10 minutes.")
    if "language" in r:
        return (
            "LANGUAGE_NOT_DETECTED",
            "We couldn't tell which language the cook is speaking. Please pick the spoken language and upload again.",
        )
    return ("TRANSCRIBE_FAILED", "We couldn't make out the speech in this recording. Try a clip where the cook is closer to the phone.")
