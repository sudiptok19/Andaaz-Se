"""Phase 4: Nova video request, output validation, and the speech/video join."""

import json

import boto3
import pytest
from botocore.exceptions import ClientError, ReadTimeoutError
from botocore.stub import Stubber

from app import config
from app.pipeline import handler as pipeline
from app.video_analysis.request import TOOL_NAME, build_converse_request
from app.video_analysis.validate import NoStructuredOutput, extract_tool_input, validate_observations

BUCKET = "andaaz-test-videos"
TABLE = "andaaz-test"


def _obs(**over):
    base = {
        "startSeconds": 12,
        "endSeconds": 15,
        "ingredientCandidates": ["rice"],
        "action": "added_to_pot",
        "actionDescription": "Two handfuls of rice go into the pot.",
        "utensil": "hand",
        "container": "pot",
        "visibleQuantityCue": "two hand transfers",
        "visibility": "clear",
        "limitations": [],
    }
    base.update(over)
    return base


def _tool_response(observations, notes="", text_only=False):
    payload = {"observations": observations, "overallNotes": notes}
    content = (
        [{"text": "Here you go: " + json.dumps(payload)}]
        if text_only
        else [{"toolUse": {"toolUseId": "t1", "name": TOOL_NAME, "input": payload}}]
    )
    return {
        "output": {"message": {"role": "assistant", "content": content}},
        "stopReason": "tool_use",
        "usage": {"inputTokens": 9000, "outputTokens": 300, "totalTokens": 9300},
        "metrics": {"latencyMs": 4000},
    }


# ---------------------------------------------------------------- request


class TestRequest:
    def _job(self, key="uploads/job_x/source.mov", **extra):
        return {"jobId": "job_" + "a" * 24, "sourceS3Key": key, **extra}

    def test_points_nova_at_the_private_s3_video(self):
        req = build_converse_request(self._job(), BUCKET)
        video = req["messages"][0]["content"][0]["video"]
        assert video == {"format": "mov", "source": {"s3Location": {"uri": f"s3://{BUCKET}/uploads/job_x/source.mov"}}}
        assert req["modelId"] == config.BEDROCK_VIDEO_MODEL_ID
        assert req["inferenceConfig"]["temperature"] == 0

    def test_forces_the_structured_tool_and_forbids_measurements(self):
        req = build_converse_request(self._job(key="uploads/j/source.webm"), BUCKET)
        assert req["messages"][0]["content"][0]["video"]["format"] == "webm"
        assert req["toolConfig"]["toolChoice"] == {"any": {}}
        assert [t["toolSpec"]["name"] for t in req["toolConfig"]["tools"]] == [TOOL_NAME]
        assert "NEVER state weights or volumes" in req["system"][0]["text"]

    def test_family_context_is_marked_as_not_seen(self):
        req = build_converse_request(self._job(title="Dida's khichdi", context="Steel katori = 1 cup"), BUCKET)
        text = req["messages"][0]["content"][1]["text"]
        assert "Dida's khichdi" in text and "do not treat it as something you saw" in text

    def test_request_matches_the_real_bedrock_api_shape(self):
        """botocore's Stubber validates every parameter against the published service model."""
        client = boto3.client("bedrock-runtime", region_name="us-east-1")
        req = build_converse_request(self._job(), BUCKET)
        with Stubber(client) as stub:
            stub.add_response("converse", _tool_response([_obs()]), req)
            client.converse(**req)


# ---------------------------------------------------------------- validation


class TestValidate:
    def test_valid_observation_becomes_an_event(self):
        obs, dropped = validate_observations({"observations": [_obs()]}, duration_ms=60_000)
        assert dropped == 0
        o = obs[0]
        assert o["observationId"] == "visual-001"
        assert (o["timestampMs"], o["endMs"]) == (12_000, 15_000)
        assert o["occlusion"] == "none"
        assert o["source"] == "nova_video_analysis"
        assert "no reliable mass measurement from video" in o["limitations"]

    def test_grams_from_the_model_are_discarded(self):
        obs, _ = validate_observations({"observations": [_obs(visibleQuantityCue="about 200 g of rice")]}, None)
        assert obs[0]["visibleQuantityCue"] is None
        assert any("discarded" in x for x in obs[0]["limitations"])

    @pytest.mark.parametrize("cue", ["2 cups", "1 tbsp oil", "30ml", "1.5 kg"])
    def test_other_measurements_are_discarded(self, cue):
        obs, _ = validate_observations({"observations": [_obs(visibleQuantityCue=cue)]}, None)
        assert obs[0]["visibleQuantityCue"] is None

    def test_word_cues_are_kept(self):
        obs, _ = validate_observations({"observations": [_obs(visibleQuantityCue="a steel bowl about half full")]}, None)
        assert obs[0]["visibleQuantityCue"] == "a steel bowl about half full"

    def test_invalid_entries_are_dropped_not_repaired(self):
        raw = [
            _obs(action="teleported"),
            _obs(startSeconds=-3),
            _obs(startSeconds="soon"),
            _obs(actionDescription=""),
            "not an object",
            _obs(startSeconds=500),  # beyond a 60 s video: invented
            _obs(startSeconds=5, endSeconds=2),  # end before start is clamped, still valid
        ]
        obs, dropped = validate_observations({"observations": raw}, duration_ms=60_000)
        assert dropped == 6
        assert len(obs) == 1 and obs[0]["endMs"] == obs[0]["timestampMs"] == 5000

    def test_sorted_by_time_and_capped(self):
        raw = [_obs(startSeconds=i) for i in range(60, 0, -1)]
        obs, _ = validate_observations({"observations": raw}, None)
        assert len(obs) == config.MAX_OBSERVATIONS
        assert [o["timestampMs"] for o in obs[:3]] == [1000, 2000, 3000]
        assert obs[-1]["observationId"] == f"visual-{config.MAX_OBSERVATIONS:03d}"

    def test_extracts_json_from_text_when_no_tool_call(self):
        assert extract_tool_input(_tool_response([_obs()], text_only=True))["observations"][0]["action"] == "added_to_pot"

    def test_no_structured_output_raises(self):
        with pytest.raises(NoStructuredOutput):
            extract_tool_input({"output": {"message": {"content": [{"text": "I see a kitchen."}]}}})


# ---------------------------------------------------------------- pipeline + join


def _create_queued_job(call, owner, duration_ms=60_000):
    body = {"fileName": "dal.mp4", "mimeType": "video/mp4", "fileSize": 1024, "language": "hi-IN", "durationMs": duration_ms}
    _, created = call("POST /api/jobs", owner, body)
    key = created["upload"]["fields"]["key"]
    boto3.client("s3", region_name="us-east-1").put_object(Bucket=BUCKET, Key=key, Body=b"\0" * 1024, ContentType="video/mp4")
    call("POST /api/jobs/{jobId}/complete", owner, path={"jobId": created["jobId"]})
    return created["jobId"]


def _item(job_id):
    return boto3.resource("dynamodb", region_name="us-east-1").Table(TABLE).get_item(Key={"PK": f"JOB#{job_id}"})["Item"]


class _FakeTranscribe:
    def start_transcription_job(self, **kwargs):
        return {}


class _FakeBedrock:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.requests = response, error, []

    def converse(self, **kwargs):
        self.requests.append(kwargs)
        if self.error:
            raise self.error
        return self.response


@pytest.fixture
def fakes(monkeypatch):
    holder = {"bedrock": _FakeBedrock(_tool_response([_obs(), _obs(startSeconds=30, action="stirred")]))}
    monkeypatch.setattr("app.transcription.service._transcribe", lambda: _FakeTranscribe())
    monkeypatch.setattr("app.video_analysis.service._bedrock", lambda: holder["bedrock"])
    return holder


def _finish_speech(job_id):
    pipeline.lambda_handler({"action": "start", "jobId": job_id}, None)
    raw = {
        "results": {
            "transcripts": [{"transcript": "Do mutthi chawal."}],
            "items": [
                {"type": "pronunciation", "start_time": "1", "end_time": "2", "alternatives": [{"content": "chawal", "confidence": "0.9"}]}
            ],
        }
    }
    boto3.client("s3", region_name="us-east-1").put_object(Bucket=BUCKET, Key=config.transcribe_output_key(job_id), Body=json.dumps(raw))
    pipeline.lambda_handler(
        {"source": "aws.transcribe", "detail": {"TranscriptionJobName": f"andaaz-{job_id}", "TranscriptionJobStatus": "COMPLETED"}}, None
    )


def _video(job_id):
    return pipeline.lambda_handler({"action": "analyse_video", "jobId": job_id}, None)


@pytest.mark.usefixtures("aws_env")
class TestJoin:
    @pytest.fixture(autouse=True)
    def _stop_after_video(self, monkeypatch):
        """These tests check the join itself, so the pipeline stops right after it."""
        monkeypatch.setattr(config, "PIPELINE_LAST_STAGE", "ANALYSING_VIDEO")

    def test_speech_first_then_video(self, call, owner, fakes):
        job_id = _create_queued_job(call, owner)
        _finish_speech(job_id)
        assert _item(job_id)["status"] == "ANALYSING_VIDEO"  # waits for the video branch

        _video(job_id)
        item = _item(job_id)
        assert item["status"] == "NEEDS_REVIEW" and item["videoStatus"] == "DONE"
        assert item["visualObservationCount"] == 2 and item["speechOnly"] is False

        _, job = call("GET /api/jobs/{jobId}", owner, path={"jobId": job_id})
        assert job["hasObservations"] is True and job["hasTranscript"] is True
        assert "saw 2 cooking moments" in job["error"]

        status, seen = call("GET /api/jobs/{jobId}/observations", owner, path={"jobId": job_id})
        assert status == 200 and [o["action"] for o in seen["observations"]] == ["added_to_pot", "stirred"]

    def test_video_first_then_speech(self, call, owner, fakes):
        job_id = _create_queued_job(call, owner)
        _video(job_id)
        assert _item(job_id)["status"] == "QUEUED"  # the video branch never moves the main status
        _finish_speech(job_id)
        assert _item(job_id)["status"] == "NEEDS_REVIEW"

    def test_video_runs_once(self, call, owner, fakes):
        job_id = _create_queued_job(call, owner)
        _video(job_id)
        _video(job_id)  # Lambda retry / duplicate invoke
        assert len(fakes["bedrock"].requests) == 1

    def test_bedrock_refusal_falls_back_to_speech_only(self, call, owner, fakes):
        fakes["bedrock"] = _FakeBedrock(error=ClientError({"Error": {"Code": "AccessDeniedException", "Message": "no"}}, "Converse"))
        job_id = _create_queued_job(call, owner)
        _video(job_id)
        _finish_speech(job_id)
        item = _item(job_id)
        assert item["status"] == "NEEDS_REVIEW" and item["speechOnly"] is True
        assert item["videoErrorCode"] == "BEDROCK_AccessDeniedException"
        _, job = call("GET /api/jobs/{jobId}", owner, path={"jobId": job_id})
        assert job["speechOnly"] is True and job["hasObservations"] is False

    def test_timeout_falls_back_to_speech_only(self, call, owner, fakes):
        fakes["bedrock"] = _FakeBedrock(error=ReadTimeoutError(endpoint_url="https://bedrock"))
        job_id = _create_queued_job(call, owner)
        _finish_speech(job_id)
        _video(job_id)
        item = _item(job_id)
        assert item["status"] == "NEEDS_REVIEW" and item["videoErrorCode"] == "VIDEO_PIPELINE_ERROR"

    def test_unusable_model_output_falls_back(self, call, owner, fakes):
        fakes["bedrock"] = _FakeBedrock({"output": {"message": {"content": [{"text": "A nice kitchen."}]}}, "usage": {}})
        job_id = _create_queued_job(call, owner)
        _finish_speech(job_id)
        _video(job_id)
        assert _item(job_id)["videoErrorCode"] == "NO_STRUCTURED_OUTPUT"

    def test_speech_failure_still_fails_the_job(self, call, owner, fakes):
        job_id = _create_queued_job(call, owner)
        _video(job_id)
        pipeline.lambda_handler({"action": "start", "jobId": job_id}, None)
        pipeline.lambda_handler(
            {
                "source": "aws.transcribe",
                "detail": {
                    "TranscriptionJobName": f"andaaz-{job_id}",
                    "TranscriptionJobStatus": "FAILED",
                    "FailureReason": "audioTooShort",
                },
            },
            None,
        )
        assert _item(job_id)["status"] == "FAILED"

    def test_observations_are_owner_only(self, call, owner, fakes):
        job_id = _create_queued_job(call, owner)
        _video(job_id)
        import uuid

        assert call("GET /api/jobs/{jobId}/observations", str(uuid.uuid4()), path={"jobId": job_id})[0] == 404

    def test_invalid_duration_is_rejected(self, call, owner):
        body = {"fileName": "dal.mp4", "mimeType": "video/mp4", "fileSize": 1024, "language": "hi-IN", "durationMs": 11 * 60 * 1000}
        status, err = call("POST /api/jobs", owner, body)
        assert status == 400 and err["error"]["code"] == "VIDEO_TOO_LONG"
