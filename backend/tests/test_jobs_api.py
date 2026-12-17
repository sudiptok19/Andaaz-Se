"""Phase 2 acceptance: create job -> signed upload -> verified completion -> persisted status."""

import uuid

import boto3
import pytest

BUCKET = "andaaz-test-videos"
VIDEO = {"fileName": "dida_biryani.mp4", "mimeType": "video/mp4", "fileSize": 2048, "title": "Dida's Biryani", "language": "hi-IN"}


def _upload(job_key: str, size: int = 2048, content_type: str = "video/mp4"):
    """Stand-in for the browser's direct-to-S3 POST."""
    boto3.client("s3", region_name="us-east-1").put_object(Bucket=BUCKET, Key=job_key, Body=b"\0" * size, ContentType=content_type)


def _job_item(job_id: str) -> dict:
    return boto3.resource("dynamodb", region_name="us-east-1").Table("andaaz-test").get_item(Key={"PK": f"JOB#{job_id}"})["Item"]


@pytest.mark.usefixtures("aws_env")
class TestCreateJob:
    def test_returns_signed_post_and_persists_pending_job(self, call, owner):
        status, body = call("POST /api/jobs", owner, VIDEO)
        assert status == 201
        assert body["jobId"].startswith("job_")
        assert body["upload"]["method"] == "POST"
        fields = body["upload"]["fields"]
        assert fields["key"] == f"uploads/{body['jobId']}/source.mp4"
        assert fields["Content-Type"] == "video/mp4"
        assert "policy" in fields  # size + type limits are enforced by S3 via the signed policy

        item = _job_item(body["jobId"])
        assert item["status"] == "UPLOAD_PENDING"
        assert item["ownerId"] == owner
        assert item["title"] == "Dida's Biryani"
        assert "ttl" in item  # abandoned uploads expire

    @pytest.mark.parametrize(
        "patch,code",
        [
            ({"fileName": "notes.pdf"}, "UNSUPPORTED_FILE_TYPE"),
            ({"fileSize": 50 * 1024 * 1024}, "FILE_TOO_LARGE"),
            ({"fileSize": 0}, "BAD_REQUEST"),
            ({"language": "xx-XX"}, "UNSUPPORTED_LANGUAGE"),
            ({"title": "x" * 200}, "BAD_REQUEST"),
        ],
    )
    def test_rejects_bad_input(self, call, owner, patch, code):
        status, body = call("POST /api/jobs", owner, {**VIDEO, **patch})
        assert status == 400
        assert body["error"]["code"] == code

    def test_requires_owner_header(self, call):
        status, body = call("POST /api/jobs", None, VIDEO)
        assert status == 400
        assert body["error"]["code"] == "MISSING_OWNER"

    def test_falls_back_to_extension_mime_type(self, call, owner):
        status, body = call("POST /api/jobs", owner, {**VIDEO, "fileName": "clip.MOV", "mimeType": ""})
        assert status == 201
        assert body["upload"]["fields"]["Content-Type"] == "video/quicktime"


@pytest.mark.usefixtures("aws_env")
class TestCompleteJob:
    def _create(self, call, owner):
        _, body = call("POST /api/jobs", owner, VIDEO)
        return body["jobId"], body["upload"]["fields"]["key"]

    def test_verified_upload_moves_job_to_queued(self, call, owner):
        job_id, key = self._create(call, owner)
        _upload(key)
        status, body = call("POST /api/jobs/{jobId}/complete", owner, path={"jobId": job_id})
        assert status == 200
        assert body["status"] == "QUEUED"
        assert "ttl" not in _job_item(job_id)

        status, body = call("GET /api/jobs/{jobId}", owner, path={"jobId": job_id})
        assert status == 200 and body["status"] == "QUEUED"

    def test_complete_is_idempotent(self, call, owner):
        job_id, key = self._create(call, owner)
        _upload(key)
        first = call("POST /api/jobs/{jobId}/complete", owner, path={"jobId": job_id})
        second = call("POST /api/jobs/{jobId}/complete", owner, path={"jobId": job_id})
        assert first[1]["status"] == second[1]["status"] == "QUEUED"
        assert _job_item(job_id)["updatedAt"] is not None

    def test_complete_without_upload_is_rejected(self, call, owner):
        job_id, _ = self._create(call, owner)
        status, body = call("POST /api/jobs/{jobId}/complete", owner, path={"jobId": job_id})
        assert status == 409
        assert body["error"]["code"] == "UPLOAD_NOT_FOUND"
        assert _job_item(job_id)["status"] == "UPLOAD_PENDING"  # can retry

    def test_size_mismatch_fails_job_and_deletes_object(self, call, owner):
        job_id, key = self._create(call, owner)
        _upload(key, size=999)
        status, body = call("POST /api/jobs/{jobId}/complete", owner, path={"jobId": job_id})
        assert status == 200
        assert body["status"] == "FAILED"
        assert body["error"]
        objects = boto3.client("s3", region_name="us-east-1").list_objects_v2(Bucket=BUCKET).get("Contents", [])
        assert objects == []

    def test_other_owner_cannot_see_or_complete_job(self, call, owner):
        job_id, key = self._create(call, owner)
        _upload(key)
        stranger = str(uuid.uuid4())
        assert call("GET /api/jobs/{jobId}", stranger, path={"jobId": job_id})[0] == 404
        assert call("POST /api/jobs/{jobId}/complete", stranger, path={"jobId": job_id})[0] == 404
        assert _job_item(job_id)["status"] == "UPLOAD_PENDING"

    def test_malformed_job_id(self, call, owner):
        status, body = call("GET /api/jobs/{jobId}", owner, path={"jobId": "../etc"})
        assert status == 400 and body["error"]["code"] == "INVALID_ID"


@pytest.mark.usefixtures("aws_env")
class TestRecipes:
    def test_empty_library(self, call, owner):
        status, body = call("GET /api/recipes", owner)
        assert status == 200 and body == {"items": []}

    def test_list_get_delete_scoped_to_owner(self, call, owner):
        table = boto3.resource("dynamodb", region_name="us-east-1").Table("andaaz-test")
        rid = "rcp_" + "a" * 24
        boto3.client("s3", region_name="us-east-1").put_object(Bucket=BUCKET, Key="uploads/x/source.mp4", Body=b"v")
        table.put_item(
            Item={
                "PK": f"RECIPE#{rid}",
                "GSI1PK": f"OWNER#{owner}",
                "GSI1SK": "RECIPE#2026-12-17T10:00:00Z",
                "entityType": "RECIPE",
                "recipeId": rid,
                "ownerId": owner,
                "jobId": "job_" + "b" * 24,
                "title": "Ma's Dal",
                "language": "bn-IN",
                "createdAt": "2026-12-17T10:00:00Z",
                "servings": 3,
                "ingredients": [{"ingredientId": "i1", "minQuantity": 170, "maxQuantity": 200}],
                "steps": [],
                "sourceVideoS3Key": "uploads/x/source.mp4",
            }
        )

        _, listing = call("GET /api/recipes", owner)
        assert [r["recipeId"] for r in listing["items"]] == [rid]

        status, recipe = call("GET /api/recipes/{recipeId}", owner, path={"recipeId": rid})
        assert status == 200
        assert recipe["servings"] == 3 and recipe["ingredients"][0]["minQuantity"] == 170
        assert recipe["sourceVideoUrl"].startswith("https://")

        stranger = str(uuid.uuid4())
        assert call("GET /api/recipes/{recipeId}", stranger, path={"recipeId": rid})[0] == 404
        call("DELETE /api/recipes/{recipeId}", stranger, path={"recipeId": rid})
        assert call("GET /api/recipes/{recipeId}", owner, path={"recipeId": rid})[0] == 200  # stranger's delete did nothing

        assert call("DELETE /api/recipes/{recipeId}", owner, path={"recipeId": rid})[0] == 200
        assert call("GET /api/recipes/{recipeId}", owner, path={"recipeId": rid})[0] == 404
        objects = boto3.client("s3", region_name="us-east-1").list_objects_v2(Bucket=BUCKET).get("Contents", [])
        assert objects == []


def test_unknown_route(call, owner):
    status, _ = call("GET /nope", owner)
    assert status == 404


def test_rejects_non_v4_owner_id(call):
    status, body = call("GET /api/recipes", "00000000-0000-1000-8000-000000000000")
    assert status == 400 and body["error"]["code"] == "MISSING_OWNER"
