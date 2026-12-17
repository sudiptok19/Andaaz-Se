"""Phase 8: active-jobs index, sweeper recovery, failed-upload tagging and full cleanup on delete."""

import json
import time
from datetime import UTC, datetime, timedelta

import boto3
import boto3.dynamodb.conditions
import pytest

from app import config
from app.jobs import state
from app.pipeline import handler as pipeline
from app.pipeline import sweeper

BUCKET = "andaaz-test-videos"
TABLE = "andaaz-test"


def _table():
    return boto3.resource("dynamodb", region_name="us-east-1").Table(TABLE)


def _s3():
    return boto3.client("s3", region_name="us-east-1")


def _item(job_id):
    return _table().get_item(Key={"PK": f"JOB#{job_id}"})["Item"]


def _set(job_id, **attrs):
    _table().update_item(
        Key={"PK": f"JOB#{job_id}"},
        UpdateExpression="SET " + ", ".join(f"#k{i} = :v{i}" for i in range(len(attrs))),
        ExpressionAttributeNames={f"#k{i}": k for i, k in enumerate(attrs)},
        ExpressionAttributeValues={f":v{i}": v for i, v in enumerate(attrs.values())},
    )


def _ago(**kw):
    return (datetime.now(UTC) - timedelta(**kw)).isoformat(timespec="seconds").replace("+00:00", "Z")


def _queued_job(call, owner):
    body = {"fileName": "dal.mp4", "mimeType": "video/mp4", "fileSize": 1024, "language": "hi-IN"}
    _, created = call("POST /api/jobs", owner, body)
    _s3().put_object(Bucket=BUCKET, Key=created["upload"]["fields"]["key"], Body=b"\0" * 1024, ContentType="video/mp4")
    call("POST /api/jobs/{jobId}/complete", owner, path={"jobId": created["jobId"]})
    return created["jobId"]


class _FakeTranscribe:
    def __init__(self, status="COMPLETED", reason=None):
        self.status, self.reason = status, reason

    def start_transcription_job(self, **kwargs):
        return {}

    def get_transcription_job(self, TranscriptionJobName):
        job = {"TranscriptionJobName": TranscriptionJobName, "TranscriptionJobStatus": self.status}
        if self.reason:
            job["FailureReason"] = self.reason
        return {"TranscriptionJob": job}


@pytest.fixture
def transcribe(monkeypatch):
    fake = _FakeTranscribe()
    monkeypatch.setattr("app.transcription.service._transcribe", lambda: fake)
    return fake


@pytest.mark.usefixtures("aws_env")
class TestActiveIndex:
    def test_active_jobs_are_indexed_and_terminal_ones_are_not(self, call, owner):
        job_id = _queued_job(call, owner)
        assert _item(job_id)["GSI2PK"] == "ACTIVE"
        state.fail(job_id, ("QUEUED",), "X", "stopped")
        assert "GSI2PK" not in _item(job_id) and "GSI2SK" not in _item(job_id)

    def test_failed_jobs_video_is_tagged_for_expiry(self, call, owner):
        job_id = _queued_job(call, owner)
        state.fail(job_id, ("QUEUED",), "X", "stopped")
        tags = _s3().get_object_tagging(Bucket=BUCKET, Key=_item(job_id)["sourceS3Key"])["TagSet"]
        assert {"Key": config.FAILED_TAG_KEY, "Value": "failed"} in tags

    def test_backfill_indexes_jobs_from_before_phase_8(self, call, owner):
        job_id = _queued_job(call, owner)
        _table().update_item(Key={"PK": f"JOB#{job_id}"}, UpdateExpression="REMOVE GSI2PK, GSI2SK")
        assert pipeline.lambda_handler({"action": "backfill_active_index"}, None)["added"] == 1
        assert _item(job_id)["GSI2PK"] == "ACTIVE"
        assert pipeline.lambda_handler({"action": "backfill_active_index"}, None)["added"] == 0


@pytest.mark.usefixtures("aws_env")
class TestSweeper:
    def test_recent_jobs_are_left_alone(self, call, owner, continued):
        job_id = _queued_job(call, owner)
        assert sweeper.check_job(job_id) == "waiting" and continued == []

    def test_lost_start_is_resent_then_given_up(self, call, owner, continued):
        job_id = _queued_job(call, owner)
        _set(job_id, GSI2SK=_ago(minutes=10))
        assert sweeper.check_job(job_id) == "nudged"
        assert continued == [(job_id, "start"), (job_id, "analyse_video")]
        sweeper.check_job(job_id)
        assert sweeper.check_job(job_id) == "failed"
        item = _item(job_id)
        assert item["status"] == "FAILED" and item["errorCode"] == "PIPELINE_TIMEOUT"

    def test_lost_transcribe_event_is_replayed(self, call, owner, transcribe):
        job_id = _queued_job(call, owner)
        pipeline.lambda_handler({"action": "start", "jobId": job_id}, None)
        word = {"type": "pronunciation", "start_time": "1", "end_time": "2", "alternatives": [{"content": "chawal", "confidence": "0.9"}]}
        raw = {"results": {"transcripts": [{"transcript": "chawal"}], "items": [word]}}
        _s3().put_object(Bucket=BUCKET, Key=config.transcribe_output_key(job_id), Body=json.dumps(raw))
        _set(job_id, GSI2SK=_ago(minutes=5))
        assert sweeper.check_job(job_id) == "replayed"
        assert _item(job_id)["status"] == "ANALYSING_VIDEO" and _item(job_id)["speechSegmentCount"] == 1

    def test_transcribe_failure_is_replayed_too(self, call, owner, transcribe):
        job_id = _queued_job(call, owner)
        pipeline.lambda_handler({"action": "start", "jobId": job_id}, None)
        transcribe.status, transcribe.reason = "FAILED", "The media is too short (audioTooShort)."
        _set(job_id, GSI2SK=_ago(minutes=5))
        sweeper.check_job(job_id)
        assert _item(job_id)["status"] == "FAILED"

    def test_transcribe_that_never_finishes_fails(self, call, owner, transcribe):
        job_id = _queued_job(call, owner)
        pipeline.lambda_handler({"action": "start", "jobId": job_id}, None)
        transcribe.status = "IN_PROGRESS"
        _set(job_id, GSI2SK=_ago(minutes=10))
        assert sweeper.check_job(job_id) == "waiting"
        _set(job_id, GSI2SK=_ago(minutes=80))
        assert sweeper.check_job(job_id) == "failed" and _item(job_id)["errorCode"] == "TRANSCRIBE_TIMEOUT"

    def test_dead_video_branch_continues_speech_only(self, call, owner, continued):
        job_id = _queued_job(call, owner)
        state.transition(job_id, ("QUEUED",), "ANALYSING_VIDEO")
        _set(job_id, videoStatus="RUNNING", videoStartedAt=int(time.time()) - 400)
        assert sweeper.check_job(job_id) == "speech_only"
        item = _item(job_id)
        assert item["videoErrorCode"] == "VIDEO_TIMEOUT" and item["status"] == "GENERATING_RECIPE"
        assert continued == [(job_id, "reconcile")]

    def test_video_branch_that_never_started(self, call, owner):
        job_id = _queued_job(call, owner)
        state.transition(job_id, ("QUEUED",), "ANALYSING_VIDEO")
        assert sweeper.check_job(job_id) == "waiting"
        _set(job_id, GSI2SK=_ago(minutes=15))
        assert sweeper.check_job(job_id) == "speech_only"

    def test_missed_join_is_redone(self, call, owner, continued):
        job_id = _queued_job(call, owner)
        state.transition(job_id, ("QUEUED",), "ANALYSING_VIDEO")
        _set(job_id, videoStatus="DONE")
        assert sweeper.check_job(job_id) == "joined" and _item(job_id)["status"] == "GENERATING_RECIPE"

    def test_lost_reconcile_is_resent(self, call, owner, continued):
        job_id = _queued_job(call, owner)
        state.transition(job_id, ("QUEUED",), "GENERATING_RECIPE")
        _set(job_id, GSI2SK=_ago(minutes=10))
        assert sweeper.check_job(job_id) == "nudged" and continued == [(job_id, "reconcile")]

    def test_dead_recipe_writer_is_resent(self, call, owner, continued):
        job_id = _queued_job(call, owner)
        state.transition(job_id, ("QUEUED",), "GENERATING_RECIPE")
        _set(
            job_id,
            estimatesS3Key="jobs/x/estimates.json",
            reconcileStartedAt=int(time.time()) - 900,
            recipeStartedAt=int(time.time()) - 400,
        )
        assert sweeper.check_job(job_id) == "nudged" and continued == [(job_id, "write_recipe")]

    def test_sweep_checks_every_active_job_and_survives_errors(self, call, owner, continued, monkeypatch):
        a, b = _queued_job(call, owner), _queued_job(call, owner)
        _set(a, GSI2SK=_ago(minutes=10))
        _set(b, GSI2SK=_ago(minutes=10))
        real = sweeper.check_job
        monkeypatch.setattr(sweeper, "check_job", lambda j: (_ for _ in ()).throw(RuntimeError("boom")) if j == a else real(j))
        out = pipeline.lambda_handler({"action": "sweep"}, None)
        assert out["counts"] == {"error": 1, "nudged": 1}


@pytest.mark.usefixtures("aws_env")
class TestDeleteCleanup:
    def test_deleting_a_recipe_removes_everything_from_the_video(self, call, owner):
        job_id = _queued_job(call, owner)
        recipe_id = "rcp_" + job_id.removeprefix("job_")
        for key in (f"jobs/{job_id}/transcript.json", f"jobs/{job_id}/estimates.json", f"work/{job_id}/transcribe/raw.json"):
            _s3().put_object(Bucket=BUCKET, Key=key, Body=b"{}")
        source = _item(job_id)["sourceS3Key"]
        _table().put_item(
            Item={"PK": f"RECIPE#{recipe_id}", "recipeId": recipe_id, "jobId": job_id, "ownerId": owner, "title": "t",
                  "language": "hi-IN", "createdAt": "2026-12-17T00:00:00Z", "sourceVideoS3Key": source}
        )  # fmt: skip

        assert call("DELETE /api/recipes/{recipeId}", owner, path={"recipeId": recipe_id})[0] in (200, 204)
        left = _s3().list_objects_v2(Bucket=BUCKET).get("Contents", [])
        assert [o["Key"] for o in left if job_id in o["Key"]] == []
        assert "Item" not in _table().get_item(Key={"PK": f"JOB#{job_id}"})
        assert "Item" not in _table().get_item(Key={"PK": f"RECIPE#{recipe_id}"})

    def test_someone_elses_delete_changes_nothing(self, call, owner):
        import uuid

        job_id = _queued_job(call, owner)
        recipe_id = "rcp_" + job_id.removeprefix("job_")
        _table().put_item(Item={"PK": f"RECIPE#{recipe_id}", "recipeId": recipe_id, "jobId": job_id, "ownerId": owner, "title": "t"})
        call("DELETE /api/recipes/{recipeId}", str(uuid.uuid4()), path={"recipeId": recipe_id})
        assert "Item" in _table().get_item(Key={"PK": f"RECIPE#{recipe_id}"})
        assert "Item" in _table().get_item(Key={"PK": f"JOB#{job_id}"})


class TestEstimatorFixesFoundBySeed:
    def test_counted_pieces_keep_the_spoken_unit(self):
        from app.estimation.estimator import estimate_quantity
        from tests.test_estimation import _event

        item = estimate_quantity(_event("garlic", "lahsun", "chaar kaliyan", "Phir lahsun ki chaar kaliyan"), [])
        assert (item["quantityStatus"], item["minQuantity"], item["unit"]) == ("stated", 4, "cloves")
        item = estimate_quantity(_event("bay leaf", "tez patta", "do tez patta", "Do tez patta daalo"), [])
        assert item["unit"] == "leaves"

    def test_kali_mirch_is_not_a_clove(self):
        from app.reasoning.quantity_phrase import classify_quantity

        assert classify_quantity("do kali mirch")["unit"] == "piece"

    def test_liquids_stay_in_millilitres(self):
        from app.estimation.calibration import parse_calibrations
        from app.estimation.estimator import estimate_quantity
        from tests.test_estimation import _event

        cal = parse_calibrations("The steel katori holds 150 ml.")
        item = estimate_quantity(_event("water", "paani", "teen katori", "Teen katori paani daalo"), cal)
        assert item["unit"] == "ml" and item["method"] == "family_calibration"
        assert item["minQuantity"] <= 450 <= item["maxQuantity"]


@pytest.mark.usefixtures("aws_env")
class TestDemoSeed:
    OWNER = "1b4e28ba-2fa1-4d3b-a3f5-ef19b5a7633b"

    def test_sample_is_built_by_the_real_checks(self):
        from app.demo import seed

        item = seed.build(self.OWNER)
        assert item["isSample"] is True and item["sourceVideoS3Key"] is None and item["servings"] == 4
        by_name = {i["canonicalName"]: i for i in item["ingredients"]}
        assert by_name["salt"]["quantityStatus"] == "not_estimated"  # "andaaz se" is never turned into grams
        assert by_name["turmeric"]["quantityStatus"] == "not_estimated"  # a pinch, no calibration
        assert by_name["masoor dal"]["method"] == "family_calibration" and by_name["masoor dal"]["unit"] == "ml"
        assert by_name["garlic"]["unit"] == "cloves"
        assert all(s["evidenceRefs"] for s in item["steps"])

    def test_seed_remove_and_reseed(self, capsys):
        from app.demo import seed

        assert seed.main(["--owner", self.OWNER]) == 0
        assert seed.main(["--owner", self.OWNER]) == 0  # re-running keeps one sample
        recipes = _table().query(
            IndexName="GSI1", KeyConditionExpression=boto3.dynamodb.conditions.Key("GSI1PK").eq(f"OWNER#{self.OWNER}")
        )["Items"]
        assert len(recipes) == 1
        other = "2c5ea4c0-4067-41fa-b1c5-a6d6b1e0d3b8"
        assert seed.main(["--owner", other]) == 1  # never moves a sample between cookbooks
        assert seed.main(["--owner", self.OWNER, "--remove"]) == 0
        assert "Item" not in _table().get_item(Key={"PK": recipes[0]["PK"]})

    def test_sample_shows_through_the_api(self, call):
        from app.demo import seed

        seed.main(["--owner", self.OWNER])
        status, listing = call("GET /api/recipes", self.OWNER)
        assert status == 200 and listing["items"][0]["isSample"] is True
        status, recipe = call("GET /api/recipes/{recipeId}", self.OWNER, path={"recipeId": listing["items"][0]["recipeId"]})
        assert status == 200, recipe
        assert recipe["isSample"] and recipe["sourceVideoUrl"] is None and recipe["reviewReasons"] == []


@pytest.mark.usefixtures("aws_env")
def test_sweep_skips_while_the_index_is_being_built(monkeypatch):
    """Found live: right after deploy, DynamoDB refuses reads from an index that is still backfilling."""
    from botocore.exceptions import ClientError

    class _Table:
        def query(self, **kwargs):
            msg = "Cannot read from backfilling global secondary index: GSI2"
            raise ClientError({"Error": {"Code": "ValidationException", "Message": msg}}, "Query")

    import types

    monkeypatch.setattr(sweeper, "aws", types.SimpleNamespace(table=lambda: _Table()))
    assert sweeper.sweep() == {"skipped": 1}
