"""Phase 7: recipe writer checks, fallback, saving, and the whole pipeline from upload to recipe."""

import json

import boto3
import pytest
from botocore.stub import Stubber

from app import config
from app.pipeline import handler as pipeline
from app.recipe import service as recipe_service
from app.recipe import writer
from app.recipe.service import fallback_steps, servings_from_note
from app.recipe.writer import DraftStep, RecipeDraft, validate_draft

BUCKET = "andaaz-test-videos"
TABLE = "andaaz-test"

TRANSCRIPT = {
    "durationMs": 60000,
    "segments": [
        {
            "eventId": "speech-001",
            "startMs": 2000,
            "endMs": 5000,
            "text": "Pehle kadhai mein thoda sa tel garam karo.",
            "language": "hi-IN",
        },
        {"eventId": "speech-002", "startMs": 10000, "endMs": 13000, "text": "Ab do mutthi chawal daal do.", "language": "hi-IN"},
        {"eventId": "speech-003", "startMs": 20000, "endMs": 23000, "text": "Namak andaaz se, baad mein chakh lena.", "language": "hi-IN"},
    ],
}


def _ing(iid, name, start, expr, status="not_estimated"):
    return {
        "ingredientId": iid,
        "canonicalName": name.lower(),
        "displayName": name,
        "originalExpression": expr,
        "quantityStatus": status,
        "minQuantity": None,
        "maxQuantity": None,
        "unit": None,
        "confidence": None,
        "method": "none",
        "evidenceRefs": [{"type": "speech", "ref": f"speech-00{iid[-1]}", "startMs": start, "excerpt": expr or ""}],
        "assumptions": [],
        "userFacingNote": None,
        "reviewRequired": status == "conflicted",
        "startMs": start,
        "endMs": start + 3000,
    }


INGREDIENTS = [
    _ing("ing_1", "Oil", 2000, "thoda sa tel"),
    _ing("ing_2", "Rice", 10000, "do mutthi chawal"),
    _ing("ing_3", "Salt", 20000, "Namak andaaz se"),
]
ACTIONS = [
    {
        "visualEventId": "vevent-004",
        "action": "stirred",
        "startMs": 30000,
        "endMs": 34000,
        "candidates": ["rice"],
        "description": "stirs",
        "observationRefs": ["visual-004"],
    }
]


def _draft(**over):
    steps = over.pop(
        "steps",
        [
            DraftStep(instruction="Heat the oil in a kadhai.", speechEventIds=["speech-001"], ingredientIds=["ing_1"]),
            DraftStep(instruction="Add the rice.", speechEventIds=["speech-002"], ingredientIds=["ing_2"], quoteWords="do mutthi chawal"),
            DraftStep(instruction="Add salt and stir.", ingredientIds=["ing_3"], visualEventIds=["vevent-004"]),
        ],
    )
    return RecipeDraft(title=over.pop("title", "Khichdi"), steps=steps, kitchenQuoteIds=over.pop("kitchenQuoteIds", ["speech-003"]))


class TestValidateDraft:
    def test_good_draft(self):
        parts, errors = validate_draft(_draft(), TRANSCRIPT, INGREDIENTS, ACTIONS)
        assert errors == []
        assert [s["order"] for s in parts["steps"]] == [1, 2, 3]
        assert parts["steps"][1]["quote"] == "do mutthi chawal"
        # times come from the cited evidence, not the model
        assert (parts["steps"][2]["startMs"], parts["steps"][2]["endMs"]) == (20000, 34000)
        assert "visual-004" in parts["steps"][2]["evidenceRefs"]
        assert parts["kitchenQuotes"] == [{"text": "Namak andaaz se, baad mein chakh lena.", "startMs": 20000}]

    @pytest.mark.parametrize("instruction", ["Add 200 g rice.", "Add two handfuls of rice.", "Add 1 cup water.", "Add a pinch of salt."])
    def test_amounts_are_not_allowed_in_steps(self, instruction):
        draft = _draft(steps=[DraftStep(instruction=instruction, ingredientIds=["ing_2"])])
        parts, errors = validate_draft(draft, TRANSCRIPT, INGREDIENTS, ACTIONS)
        assert parts is None and "amount" in errors[0]

    def test_cooking_time_is_fine(self):
        draft = _draft(steps=[DraftStep(instruction="Cook for 10 minutes on low flame.", speechEventIds=["speech-003"])])
        parts, _ = validate_draft(draft, TRANSCRIPT, INGREDIENTS, ACTIONS)
        assert parts is not None

    def test_unknown_ids_and_uncited_steps_are_rejected(self):
        steps = [DraftStep(instruction="Add ghee.", ingredientIds=["ing_9"]), DraftStep(instruction="Rest.")]
        parts, errors = validate_draft(_draft(steps=steps), TRANSCRIPT, INGREDIENTS, ACTIONS)
        assert parts is None and len(errors) == 2

    def test_invented_quote_is_dropped(self):
        steps = [
            DraftStep(instruction="Add the rice.", speechEventIds=["speech-002"], ingredientIds=["ing_2"], quoteWords="ek katori chawal")
        ]
        parts, errors = validate_draft(_draft(steps=steps), TRANSCRIPT, INGREDIENTS, ACTIONS)
        assert "quote" not in parts["steps"][0] and any("quote" in e for e in errors)

    def test_unused_ingredients_are_reported(self):
        steps = [DraftStep(instruction="Add the rice.", ingredientIds=["ing_2"])]
        _, errors = validate_draft(_draft(steps=steps), TRANSCRIPT, INGREDIENTS, ACTIONS)
        assert errors == ["these ingredients are in no step: Oil, Salt"]


class TestHelpers:
    @pytest.mark.parametrize(
        "note, n", [("Serves four.", 4), ("for 6 people", 6), ("4 logon ke liye", 4), ("Dida's recipe", None), (None, None)]
    )
    def test_servings_only_from_the_family_note(self, note, n):
        assert servings_from_note(note) == n

    def test_fallback_steps_follow_the_timeline(self):
        steps = fallback_steps(INGREDIENTS, ACTIONS)
        assert [s["instruction"] for s in steps] == ["Add oil.", "Add rice.", "Add salt.", "Stir."]
        assert steps[1]["quote"] == "do mutthi chawal" and steps[-1]["evidenceRefs"] == ["visual-004"]


class TestWriterAgent:
    def test_real_strands_agent_with_stubbed_bedrock(self, monkeypatch):
        model = writer._model()
        monkeypatch.setattr(writer, "_model", lambda: model)
        reply = {
            "output": {
                "message": {
                    "role": "assistant",
                    "content": [{"toolUse": {"toolUseId": "t1", "name": "RecipeDraft", "input": _draft().model_dump()}}],
                }
            },
            "stopReason": "tool_use",
            "usage": {"inputTokens": 900, "outputTokens": 200, "totalTokens": 1100},
            "metrics": {"latencyMs": 900},
        }
        with Stubber(model.client) as stub:
            stub.add_response("converse", reply)
            parts, errors, attempts = writer.write_steps({"title": "Khichdi"}, TRANSCRIPT, INGREDIENTS, ACTIONS)
        assert errors == [] and attempts == 1 and len(parts["steps"]) == 3


# ---------------------------------------------------------------- whole pipeline


class _FakeTranscribe:
    def start_transcription_job(self, **kwargs):
        return {}


class _FakeBedrockVideo:
    def converse(self, **kwargs):
        obs = [
            {"startSeconds": 11, "endSeconds": 13, "ingredientCandidates": ["rice"], "action": "added_to_pot",
             "actionDescription": "Rice goes into the pot by hand.",
             "visibleQuantityCue": "two hand transfers", "visibility": "clear", "limitations": []},
            {"startSeconds": 40, "endSeconds": 45, "ingredientCandidates": ["rice"], "action": "stirred",
             "actionDescription": "The rice is stirred.", "visibility": "clear", "limitations": []},
        ]  # fmt: skip
        payload = {"observations": obs, "overallNotes": ""}
        return {
            "output": {"message": {"content": [{"toolUse": {"toolUseId": "v", "name": "record_observations", "input": payload}}]}},
            "usage": {},
        }


@pytest.fixture
def full_fakes(monkeypatch):
    from app.reasoning import agent
    from app.reasoning.agent import Mention, Mentions, validate_mentions

    monkeypatch.setattr("app.transcription.service._transcribe", lambda: _FakeTranscribe())
    monkeypatch.setattr("app.video_analysis.service._bedrock", lambda: _FakeBedrockVideo())

    def extract(transcript, observations, job):
        raw = Mentions(
            mentions=[
                Mention(speechEventId="speech-001", ingredientWords="tel", quantityWords="thoda sa", canonicalName="oil"),
                Mention(speechEventId="speech-002", ingredientWords="chawal", quantityWords="do mutthi", canonicalName="rice"),
                Mention(speechEventId="speech-003", ingredientWords="Namak", quantityWords="andaaz se", canonicalName="salt"),
            ]
        )
        valid, errors = validate_mentions(raw, transcript, observations)
        return {"mentions": valid, "rejected": errors, "attempts": 1}

    monkeypatch.setattr(agent, "extract_mentions", extract)
    holder = {"writer": None}

    def write_steps(job, transcript, ingredients, actions):
        if holder["writer"]:
            raise holder["writer"]
        steps = [
            DraftStep(
                instruction="Heat the oil in a kadhai.", speechEventIds=["speech-001"], ingredientIds=[ingredients[0]["ingredientId"]]
            ),
            DraftStep(instruction="Add the rice and stir.", speechEventIds=["speech-002"], ingredientIds=[ingredients[1]["ingredientId"]]),
            DraftStep(instruction="Add salt; taste later.", speechEventIds=["speech-003"], ingredientIds=[ingredients[2]["ingredientId"]]),
        ]
        return (*validate_draft(RecipeDraft(title="", steps=steps), transcript, ingredients, actions), 1)

    monkeypatch.setattr(writer, "write_steps", write_steps)
    return holder


def _upload(call, owner, title="Dida's khichdi", context="Serves four. Dida's mutthi is about half a cup of rice."):
    body = {
        "fileName": "khichdi.mp4",
        "mimeType": "video/mp4",
        "fileSize": 1024,
        "language": "hi-IN",
        "durationMs": 60000,
        "title": title,
        "context": context,
    }
    _, created = call("POST /api/jobs", owner, body)
    boto3.client("s3", region_name="us-east-1").put_object(
        Bucket=BUCKET, Key=created["upload"]["fields"]["key"], Body=b"\0" * 1024, ContentType="video/mp4"
    )
    call("POST /api/jobs/{jobId}/complete", owner, path={"jobId": created["jobId"]})
    return created["jobId"]


def _transcribe_done(job_id):
    items = []
    for seg in TRANSCRIPT["segments"]:
        words = seg["text"].rstrip(".").split()
        step = (seg["endMs"] - seg["startMs"]) / 1000 / len(words)
        for k, w in enumerate(words):
            s = seg["startMs"] / 1000 + k * step
            items.append(
                {
                    "type": "pronunciation",
                    "start_time": f"{s:.2f}",
                    "end_time": f"{s + step:.2f}",
                    "alternatives": [{"content": w.rstrip(","), "confidence": "0.95"}],
                }
            )
            if w.endswith(","):
                items.append({"type": "punctuation", "alternatives": [{"content": ",", "confidence": "0"}]})
        items.append({"type": "punctuation", "alternatives": [{"content": ".", "confidence": "0"}]})
    raw = {"results": {"transcripts": [{"transcript": " ".join(s["text"] for s in TRANSCRIPT["segments"])}], "items": items}}
    boto3.client("s3", region_name="us-east-1").put_object(Bucket=BUCKET, Key=config.transcribe_output_key(job_id), Body=json.dumps(raw))
    pipeline.lambda_handler(
        {"source": "aws.transcribe", "detail": {"TranscriptionJobName": f"andaaz-{job_id}", "TranscriptionJobStatus": "COMPLETED"}}, None
    )


def _run_continuations(continued):
    """Play the pipeline's self-invocations like Lambda would."""
    while continued:
        job_id, action = continued.pop(0)
        pipeline.lambda_handler({"action": action, "jobId": job_id}, None)


@pytest.mark.usefixtures("aws_env")
class TestEndToEnd:
    def test_upload_to_recipe(self, call, owner, full_fakes, pipeline_calls, continued):
        job_id = _upload(call, owner)
        assert pipeline_calls == [job_id]
        pipeline.lambda_handler({"action": "start", "jobId": job_id}, None)
        pipeline.lambda_handler({"action": "analyse_video", "jobId": job_id}, None)
        _transcribe_done(job_id)
        assert continued == [(job_id, "reconcile")]
        _run_continuations(continued)

        _, job = call("GET /api/jobs/{jobId}", owner, path={"jobId": job_id})
        assert job["status"] == "COMPLETED"  # the cook said two handfuls and the video shows two: nothing to review
        recipe_id = job["recipeId"]
        status, recipe = call("GET /api/recipes/{recipeId}", owner, path={"recipeId": recipe_id})
        assert status == 200 and recipe["title"] == "Dida's khichdi" and recipe["servings"] == 4
        by_name = {i["canonicalName"]: i for i in recipe["ingredients"]}
        assert by_name["rice"]["quantityStatus"] == "estimated" and by_name["rice"]["unit"] == "ml"
        assert by_name["rice"]["originalExpression"] == "do mutthi chawal"
        assert by_name["salt"]["quantityStatus"] == "not_estimated"
        assert [s["order"] for s in recipe["steps"]] == [1, 2, 3]
        assert recipe["steps"][1]["startMs"] == 10000
        assert recipe["sourceVideoUrl"].startswith("https://") and "X-Amz-Signature" in recipe["sourceVideoUrl"]

        status, listing = call("GET /api/recipes", owner)
        assert [r["recipeId"] for r in listing["items"]] == [recipe_id]

        # A late duplicate invocation changes nothing.
        pipeline.lambda_handler({"action": "write_recipe", "jobId": job_id}, None)
        assert call("GET /api/recipes", owner)[1]["items"][0]["recipeId"] == recipe_id

    def test_clean_recipe_completes(self, call, owner, full_fakes, continued):
        job_id = _upload(call, owner, context="Serves four.")
        pipeline.lambda_handler({"action": "start", "jobId": job_id}, None)
        pipeline.lambda_handler({"action": "analyse_video", "jobId": job_id}, None)
        _transcribe_done(job_id)
        _run_continuations(continued)
        _, job = call("GET /api/jobs/{jobId}", owner, path={"jobId": job_id})
        assert job["status"] == "COMPLETED" and job["recipeId"]
        _, recipe = call("GET /api/recipes/{recipeId}", owner, path={"recipeId": job["recipeId"]})
        assert recipe["reviewRequired"] is False

    def test_writer_failure_still_saves_a_recipe_for_review(self, call, owner, full_fakes, continued):
        full_fakes["writer"] = RuntimeError("bedrock unavailable")
        job_id = _upload(call, owner, context=None)
        pipeline.lambda_handler({"action": "start", "jobId": job_id}, None)
        pipeline.lambda_handler({"action": "analyse_video", "jobId": job_id}, None)
        _transcribe_done(job_id)
        _run_continuations(continued)
        _, job = call("GET /api/jobs/{jobId}", owner, path={"jobId": job_id})
        assert job["status"] == "NEEDS_REVIEW" and "timeline" in job["error"]
        _, recipe = call("GET /api/recipes/{recipeId}", owner, path={"recipeId": job["recipeId"]})
        assert recipe["reviewRequired"] is True and recipe["steps"][0]["instruction"].startswith("Add ")

    def test_other_owner_cannot_read_the_recipe(self, call, owner, full_fakes, continued):
        import uuid

        job_id = _upload(call, owner)
        pipeline.lambda_handler({"action": "start", "jobId": job_id}, None)
        pipeline.lambda_handler({"action": "analyse_video", "jobId": job_id}, None)
        _transcribe_done(job_id)
        _run_continuations(continued)
        recipe_id = recipe_service.recipe_id_for(job_id)
        assert call("GET /api/recipes/{recipeId}", str(uuid.uuid4()), path={"recipeId": recipe_id})[0] == 404
