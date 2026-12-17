"""
Builds the Bedrock Converse request that asks Nova to watch the cooking video.

Nova sees frames only (no audio), so its observations are independent of what
the cook said. It is asked for observations, not measurements (playbook §4.3).
"""

from typing import Any

from app import config

# S3 key extension -> Converse VideoBlock "format"
VIDEO_FORMAT = {".mp4": "mp4", ".m4v": "mp4", ".mov": "mov", ".webm": "webm"}

ACTIONS = [
    "added_to_pot",
    "poured",
    "stirred",
    "mixed",
    "chopped",
    "ground",
    "kneaded",
    "rolled",
    "fried",
    "boiled",
    "covered",
    "served",
    "measured",
    "other",
]

TOOL_NAME = "record_observations"

SYSTEM_PROMPT = f"""You are a careful observer watching a home cooking video. You see the video frames only; you cannot hear anything.

Record what is VISIBLY happening, as a list of cooking actions:
- One entry per distinct action. Merge consecutive moments of the same action into one entry (do not list every frame).
- Give approximate start and end times in seconds from the start of the video.
- Ingredient names are candidates. If you are unsure (for example cardamom vs cloves), list each possibility.
- Describe visible quantity cues in words only, such as "two hand transfers",
  "a steel bowl filled about half", "a short pour from a bottle".
- NEVER state weights or volumes (no grams, ml, cups, spoons as measurements). A camera cannot measure mass.
- Say what makes an observation uncertain: hands or steam blocking the view, a lid, the camera angle, blur, items out of frame.
- If you cannot tell what something is, say so. Do not guess beyond what is visible.
- At most {config.MAX_OBSERVATIONS} entries.

Always answer by calling the {TOOL_NAME} tool."""

OBSERVATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "observations": {
            "type": "array",
            "maxItems": config.MAX_OBSERVATIONS,
            "items": {
                "type": "object",
                "properties": {
                    "startSeconds": {"type": "number", "description": "Approximate start time, seconds from video start"},
                    "endSeconds": {"type": "number", "description": "Approximate end time, seconds from video start"},
                    "ingredientCandidates": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "What the ingredient could be, most likely first. Empty if no ingredient is involved.",
                    },
                    "action": {"type": "string", "enum": ACTIONS},
                    "actionDescription": {"type": "string", "description": "One short sentence describing what is seen"},
                    "utensil": {"type": "string", "description": "Hand, spoon, ladle, katori, measuring cup... or empty"},
                    "container": {"type": "string", "description": "Pot, kadhai, pan, bowl... or empty"},
                    "visibleQuantityCue": {"type": "string", "description": "Quantity in words only, never grams or ml. Empty if none."},
                    "visibility": {"type": "string", "enum": ["clear", "partial", "poor"]},
                    "limitations": {"type": "array", "items": {"type": "string"}},
                },
                "required": [
                    "startSeconds",
                    "endSeconds",
                    "ingredientCandidates",
                    "action",
                    "actionDescription",
                    "visibility",
                    "limitations",
                ],
            },
        },
        "overallNotes": {"type": "string", "description": "Anything about the video quality overall (lighting, angle, framing)"},
    },
    "required": ["observations"],
}


def build_converse_request(job: dict[str, Any], bucket: str) -> dict[str, Any]:
    key: str = job["sourceS3Key"]
    extension = key[key.rfind(".") :].lower()
    context_lines = []
    if job.get("title"):
        context_lines.append(f"Dish name given by the family: {job['title']}")
    if job.get("context"):
        context_lines.append(f"Note from the family: {job['context']}")
    instruction = "Describe the cooking actions you can see in this video."
    if context_lines:
        instruction += "\n\nContext (may help with naming; do not treat it as something you saw):\n" + "\n".join(context_lines)

    return {
        "modelId": config.BEDROCK_VIDEO_MODEL_ID,
        "system": [{"text": SYSTEM_PROMPT}],
        "messages": [
            {
                "role": "user",
                "content": [
                    {"video": {"format": VIDEO_FORMAT.get(extension, "mp4"), "source": {"s3Location": {"uri": f"s3://{bucket}/{key}"}}}},
                    {"text": instruction},
                ],
            }
        ],
        "inferenceConfig": {"temperature": 0, "maxTokens": 4000},
        "toolConfig": {
            "tools": [
                {
                    "toolSpec": {
                        "name": TOOL_NAME,
                        "description": "Record the visible cooking actions in the video.",
                        "inputSchema": {"json": OBSERVATION_SCHEMA},
                    }
                }
            ],
            # A single tool + "any" forces the model to answer through it.
            "toolChoice": {"any": {}},
        },
    }
