"""
The Strands agent: reads the cook's words (and what the camera saw) and points at every
moment an ingredient is named, quoting the ingredient and quantity words exactly.

The model's job is narrow on purpose (playbook §6): it cannot do arithmetic, invent
amounts or call AWS. Its only tool is the ingredient lexicon. Everything it returns is
checked against the transcript by ordinary code: words that are not really in the
transcript are rejected, and the agent gets one chance to correct them (§6 step 9).
"""

import logging
import re
from typing import Any

from botocore.config import Config
from pydantic import BaseModel, Field

from app import config
from app.reasoning import lexicon
from app.reasoning.quantity_phrase import classify_quantity
from app.reasoning.text import NOT_WORD_AFTER, NOT_WORD_BEFORE, WORD, nfc, words

log = logging.getLogger(__name__)

MAX_MENTIONS = 80
PRONOUNS = {"yeh", "ye", "yah", "ise", "isko", "this", "that", "it", "these", "eta", "eita", "ita", "idhu", "idi", "यह", "ये", "इसे", "এটা"}


class Mention(BaseModel):
    speechEventId: str = Field(description="Id of the transcript line, e.g. speech-003")
    ingredientWords: str = Field(description="Words naming the ingredient, copied exactly from that line (same spelling and script)")
    quantityWords: str = Field(
        default="",
        description=(
            "Words giving the amount, copied exactly from that line (e.g. 'do mutthi', 'thoda sa', 'swaad anusaar'). Empty if none."
        ),
    )
    canonicalName: str = Field(description="Plain English name of the ingredient, e.g. rice, salt, turmeric, mustard oil")
    visualRef: str | None = Field(
        default=None,
        description="Only when the words just point at something ('yeh', 'this'): the id of the video moment that shows what it is",
    )


class Mentions(BaseModel):
    """Every moment in the transcript where the cook names an ingredient being used."""

    mentions: list[Mention] = Field(default_factory=list, max_length=MAX_MENTIONS)


SYSTEM_PROMPT = """You help turn a home cooking video into a recipe. You get:
- TRANSCRIPT: what the cook said, line by line, with ids and times. Often Hindi, Bengali, Tamil or another
  Indian language mixed with English, sometimes in Latin letters.
- VIDEO: short notes on what a camera saw, with ids and times. The camera cannot hear.

Find every moment the cook names an ingredient that is added or used. For each one give:
- speechEventId: the line id.
- ingredientWords: the words that name the ingredient, COPIED EXACTLY from that line. Do not translate,
  correct spelling or change the script.
- quantityWords: the words that give the amount, COPIED EXACTLY from that line, e.g. "do mutthi", "ek chutki",
  "thoda sa", "aadha kilo", "swaad anusaar". Leave empty if the cook gave no amount.
- canonicalName: a plain English name (rice, salt, turmeric, mustard oil, green chilli ...). You may call the
  normalise_ingredient tool to check a name.
- visualRef: only if the cook says just "this"/"yeh" and the VIDEO shows what was added at that moment, give that video note's id.

Rules:
- Never estimate or convert amounts. Never write grams, ml or cups unless the cook said them.
- If the same ingredient is named on several lines, list each line; repeated mentions are merged later.
- Ignore ingredients that are only talked about and not used (e.g. "we don't add sugar")."""


def find_verbatim(phrase: str, text: str) -> str | None:
    """The exact substring of `text` that matches `phrase`, ignoring case, spacing and punctuation between words."""
    parts = words(phrase)
    if not parts:
        return None
    gap = r"(?:(?!" + WORD + r").)*?"  # spaces / punctuation between words, nothing else
    pattern = NOT_WORD_BEFORE + gap.join(re.escape(w) for w in parts) + NOT_WORD_AFTER
    m = re.search(pattern, nfc(text), flags=re.IGNORECASE)
    return m.group(0) if m else None


def _fmt(ms: int) -> str:
    s = ms // 1000
    return f"{s // 60:02d}:{s % 60:02d}"


def build_prompt(transcript: dict[str, Any], observations: list[dict[str, Any]], job: dict[str, Any]) -> str:
    lines = [f"{s['eventId']} [{_fmt(s['startMs'])}] {s['text']}" for s in transcript["segments"]]
    seen = [
        f"{o['observationId']} [{_fmt(o['timestampMs'])}-{_fmt(o['endMs'])}] {o['action']}: "
        f"{' or '.join(o['ingredientCandidates']) or 'unknown'} - {o['actionDescription']}"
        for o in observations
    ]
    parts = []
    if job.get("title"):
        parts.append(f"DISH (named by the family): {job['title']}")
    if job.get("context"):
        parts.append(f"FAMILY NOTE: {job['context']}")
    parts.append("TRANSCRIPT:\n" + "\n".join(lines))
    parts.append("VIDEO:\n" + ("\n".join(seen) if seen else "(no video notes; work from the words only)"))
    return "\n\n".join(parts)


def validate_mentions(
    raw: Mentions, transcript: dict[str, Any], observations: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[str]]:
    """Check every quoted word against the transcript. Returns (valid mentions, problems for the agent)."""
    segments = transcript["segments"]
    index = {s["eventId"]: i for i, s in enumerate(segments)}
    observation_ids = {o["observationId"] for o in observations}
    valid: list[dict[str, Any]] = []
    errors: list[str] = []
    seen_keys: set[tuple[str, str, str]] = set()

    for m in raw.mentions:
        if m.speechEventId not in index:
            errors.append(f"{m.speechEventId}: there is no transcript line with this id")
            continue
        i = index[m.speechEventId]
        # Exact words first on the cited line, then on its neighbours (an off-by-one line reference is safe to fix).
        seg, spoken = None, None
        for j in (i, i - 1, i + 1):
            if 0 <= j < len(segments):
                spoken = find_verbatim(m.ingredientWords, segments[j]["text"])
                if spoken:
                    seg = segments[j]
                    break
        if seg is None or spoken is None:
            errors.append(f'{m.speechEventId}: "{m.ingredientWords}" is not in that line; copy the words exactly as written')
            continue

        quantity_words = None
        if m.quantityWords.strip():
            quantity_words = find_verbatim(m.quantityWords, seg["text"])
            if quantity_words is None:
                errors.append(f'{seg["eventId"]}: amount "{m.quantityWords}" is not in that line; copy it exactly or leave it empty')

        visual_ref = m.visualRef if m.visualRef in observation_ids else None
        if m.visualRef and visual_ref is None:
            errors.append(f"{seg['eventId']}: there is no video note with id {m.visualRef}")

        canonical = lexicon.lookup(spoken)
        source = "lexicon"
        if canonical is None:
            canonical = lexicon.lookup(m.canonicalName)
            source = "lexicon" if canonical else "model"
        if canonical is None:
            canonical = lexicon.clean_free_name(m.canonicalName)
        if not canonical:
            errors.append(f'{seg["eventId"]}: no ingredient name given for "{spoken}"')
            continue
        if spoken.casefold() in PRONOUNS and visual_ref is None:
            errors.append(f'{seg["eventId"]}: "{spoken}" does not name an ingredient; give visualRef or leave it out')
            continue

        key = (seg["eventId"], canonical, (quantity_words or "").casefold())
        if key in seen_keys:
            continue
        seen_keys.add(key)
        valid.append(
            {
                "speechEventId": seg["eventId"],
                "startMs": seg["startMs"],
                "endMs": seg["endMs"],
                "excerpt": seg["text"],
                "language": seg.get("language"),
                "spokenName": spoken,
                "canonicalName": canonical,
                "canonicalSource": source,
                "quantity": classify_quantity(quantity_words),
                "visualRef": visual_ref,
            }
        )
    return valid, errors


def _model():
    from strands.models import BedrockModel

    return BedrockModel(
        model_id=config.REASONING_MODEL_ID,
        region_name=config.AWS_REGION,
        temperature=0,
        max_tokens=4000,
        streaming=False,
        boto_client_config=Config(read_timeout=config.REASONING_CALL_TIMEOUT_SECONDS, retries={"max_attempts": 2, "mode": "standard"}),
    )


def _normalise_tool():
    from strands import tool

    @tool
    def normalise_ingredient(phrase: str, language: str = "und") -> dict:
        """Look up an ingredient phrase (any Indian language or English) in the kitchen lexicon.

        Args:
            phrase: The ingredient words as spoken, e.g. "chawal" or "sarson ka tel".
            language: Language code of the line, e.g. hi-IN. Optional.
        """
        return lexicon.normalise_ingredient(phrase, language)

    return normalise_ingredient


class ExtractionFailed(Exception):
    pass


def extract_mentions(transcript: dict[str, Any], observations: list[dict[str, Any]], job: dict[str, Any]) -> dict[str, Any]:
    """Runs the agent (at most one correction round). Returns mentions plus an audit of what was rejected."""
    from strands import Agent

    agent = Agent(
        model=_model(),
        tools=[_normalise_tool()],
        system_prompt=SYSTEM_PROMPT,
        callback_handler=None,
        name="andaaz-evidence-reader",
    )
    limits = {"turns": 6, "structured_output_attempts": 2, "total_tokens": config.REASONING_TOKEN_BUDGET}
    prompt = build_prompt(transcript, observations, job)

    result = agent(prompt, structured_output_model=Mentions, limits=limits)
    raw = result.structured_output
    if not isinstance(raw, Mentions):
        raise ExtractionFailed(f"no structured output (stop reason: {getattr(result, 'stop_reason', None)})")
    valid, errors = validate_mentions(raw, transcript, observations)
    attempts = 1

    if errors and (not valid or len(errors) > len(valid)):
        attempts = 2
        log.info("asking the agent to correct its answer", extra={"errors": len(errors), "valid": len(valid)})
        retry = agent(
            "Some answers could not be checked against the transcript:\n- "
            + "\n- ".join(errors[:20])
            + "\nGive the complete corrected list.",
            structured_output_model=Mentions,
            limits=limits,
        )
        if isinstance(retry.structured_output, Mentions):
            valid, errors = validate_mentions(retry.structured_output, transcript, observations)

    return {"mentions": valid, "rejected": errors, "attempts": attempts}
