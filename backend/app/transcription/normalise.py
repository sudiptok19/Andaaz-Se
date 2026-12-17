"""
Turns raw Amazon Transcribe output into timestamped speech events (playbook §4.2):

    {"eventId": "speech-001", "startMs": 12000, "endMs": 15800,
     "text": "Do mutthi chawal daal do", "language": "hi-IN",
     "speaker": "cook", "source": "transcribe", "confidence": 0.93}

The original words are kept exactly as recognised — nothing is translated.
"""

from typing import Any

SENTENCE_END = {".", "?", "!", "।", "॥"}
MAX_GAP_MS = 1200  # a pause longer than this starts a new event
MAX_WORDS = 24  # keep events short enough to align with video moments


def _ms(seconds: str | float | None) -> int | None:
    if seconds is None or seconds == "":
        return None
    return int(round(float(seconds) * 1000))


def _detected_language(results: dict[str, Any], requested: str) -> str:
    """Single-language ID reports scores; otherwise fall back to what was requested."""
    scores = results.get("language_identification") or []
    best = max(scores, key=lambda s: float(s.get("score", 0)), default=None)
    if best and best.get("code"):
        return best["code"]
    return requested if requested != "auto" else "und"


def normalise(raw: dict[str, Any], requested_language: str) -> dict[str, Any]:
    results = raw.get("results") or {}
    items = results.get("items") or []
    default_language = _detected_language(results, requested_language)

    events: list[dict[str, Any]] = []
    words: list[str] = []
    confidences: list[float] = []
    start = end = None
    language = default_language
    ended_sentence = False

    def flush() -> None:
        nonlocal words, confidences, start, end
        if words and start is not None and end is not None:
            events.append(
                {
                    "eventId": f"speech-{len(events) + 1:03d}",
                    "startMs": start,
                    "endMs": end,
                    "text": " ".join(words),
                    "language": language,
                    "speaker": "cook",
                    "source": "transcribe",
                    "confidence": round(sum(confidences) / len(confidences), 3) if confidences else None,
                }
            )
        words, confidences, start, end = [], [], None, None

    for item in items:
        alt = (item.get("alternatives") or [{}])[0]
        content = (alt.get("content") or "").strip()
        if not content:
            continue

        if item.get("type") == "punctuation":
            if words:
                words[-1] += content
            if content in SENTENCE_END:
                ended_sentence = True
            continue

        w_start, w_end = _ms(item.get("start_time")), _ms(item.get("end_time"))
        w_lang = item.get("language_code") or default_language
        if words and (
            ended_sentence
            or len(words) >= MAX_WORDS
            or w_lang != language
            or (w_start is not None and end is not None and w_start - end > MAX_GAP_MS)
        ):
            flush()
        ended_sentence = False

        if not words:
            start, language = w_start, w_lang
        words.append(content)
        end = w_end if w_end is not None else end
        try:
            confidences.append(float(alt.get("confidence")))
        except (TypeError, ValueError):
            pass

    flush()

    transcripts = results.get("transcripts") or [{}]
    languages = sorted({e["language"] for e in events}) or [default_language]
    return {
        "languages": languages,
        "fullText": (transcripts[0].get("transcript") or "").strip(),
        "durationMs": events[-1]["endMs"] if events else 0,
        "segments": events,
    }
