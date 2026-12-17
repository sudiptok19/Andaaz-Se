"""Validation for API request bodies. Plain Python: no extra Lambda dependencies."""

import re
import uuid
from dataclasses import dataclass
from typing import Any

from app import config
from app.api.errors import bad_request


@dataclass(frozen=True)
class CreateJobInput:
    file_name: str
    extension: str
    mime_type: str
    file_size: int
    title: str | None
    cook_name: str | None
    language: str
    context: str | None
    duration_ms: int | None = None


def _optional_text(body: dict[str, Any], key: str, max_len: int) -> str | None:
    value = body.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise bad_request(f"'{key}' must be text.")
    value = " ".join(value.split())  # collapse whitespace / newlines
    if len(value) > max_len:
        raise bad_request(f"'{key}' must be at most {max_len} characters.")
    return value or None


def parse_create_job(body: Any) -> CreateJobInput:
    if not isinstance(body, dict):
        raise bad_request("Request body must be a JSON object.")

    file_name = body.get("fileName")
    if not isinstance(file_name, str) or not file_name.strip() or len(file_name) > 255:
        raise bad_request("A file name is required.")
    dot = file_name.rfind(".")
    extension = file_name[dot:].lower() if dot >= 0 else ""
    if extension not in config.ALLOWED_VIDEO_TYPES:
        raise bad_request("Please upload an MP4, MOV, M4V or WEBM video.", "UNSUPPORTED_FILE_TYPE")

    mime_type = body.get("mimeType")
    if mime_type not in config.ALLOWED_VIDEO_TYPES.values():
        # Some phones report an empty or odd type; fall back to the extension's type.
        mime_type = config.ALLOWED_VIDEO_TYPES[extension]

    file_size = body.get("fileSize")
    if not isinstance(file_size, int) or isinstance(file_size, bool) or file_size <= 0:
        raise bad_request("'fileSize' must be a positive whole number of bytes.")
    if file_size > config.MAX_UPLOAD_BYTES:
        mb = config.MAX_UPLOAD_BYTES // (1024 * 1024)
        raise bad_request(f"Videos must be {mb} MB or smaller.", "FILE_TOO_LARGE")

    language = body.get("language", "auto")
    if language not in config.ALLOWED_LANGUAGES:
        raise bad_request("That spoken language isn't supported yet.", "UNSUPPORTED_LANGUAGE")

    duration_ms = body.get("durationMs")
    if duration_ms is not None:
        # Reported by the browser; only used to sanity-check model timestamps.
        if isinstance(duration_ms, bool) or not isinstance(duration_ms, int | float) or duration_ms < 0:
            raise bad_request("'durationMs' must be a positive number of milliseconds.")
        if duration_ms > config.MAX_DURATION_MS:
            raise bad_request("Videos must be 10 minutes or shorter.", "VIDEO_TOO_LONG")
        duration_ms = int(duration_ms)

    return CreateJobInput(
        file_name=file_name.strip(),
        extension=extension,
        mime_type=mime_type,
        file_size=file_size,
        title=_optional_text(body, "title", config.MAX_TITLE_LEN),
        cook_name=_optional_text(body, "cookName", config.MAX_COOK_NAME_LEN),
        language=language,
        context=_optional_text(body, "context", config.MAX_CONTEXT_LEN),
        duration_ms=duration_ms,
    )


_ID_RE = re.compile(r"^(job|rcp)_[0-9a-f]{24}$")


def parse_owner_id(headers: dict[str, str]) -> str:
    """
    Demo identity: each browser keeps a random UUID and sends it as x-owner-id.
    It scopes jobs and recipes to that browser. It is not authentication.
    """
    raw = (headers or {}).get("x-owner-id", "")
    try:
        parsed = uuid.UUID(raw)
    except (ValueError, AttributeError, TypeError):
        parsed = None
    if parsed is None or parsed.version != 4:
        raise bad_request("Missing or invalid x-owner-id header.", "MISSING_OWNER")
    return str(parsed)


def parse_resource_id(value: str | None, prefix: str) -> str:
    if not value or not _ID_RE.match(value) or not value.startswith(prefix + "_"):
        raise bad_request("That ID doesn't look right.", "INVALID_ID")
    return value
