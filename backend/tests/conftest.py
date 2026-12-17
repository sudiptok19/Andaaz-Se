"""Test setup: fake AWS (moto) with the same bucket/table shape as template.yaml."""

import json
import os
import uuid

import boto3
import pytest

# Must be set before app.config is imported.
os.environ.update(
    {
        "AWS_REGION": "us-east-1",
        "AWS_DEFAULT_REGION": "us-east-1",
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "TABLE_NAME": "andaaz-test",
        "BUCKET_NAME": "andaaz-test-videos",
        "MAX_UPLOAD_BYTES": str(10 * 1024 * 1024),
    }
)

from moto import mock_aws  # noqa: E402

from app.api import handler  # noqa: E402
from app.storage import aws  # noqa: E402


@pytest.fixture
def aws_env():
    with mock_aws():
        aws.reset_clients()
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="andaaz-test-videos")
        boto3.client("dynamodb", region_name="us-east-1").create_table(
            TableName="andaaz-test",
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "GSI1PK", "AttributeType": "S"},
                {"AttributeName": "GSI1SK", "AttributeType": "S"},
                {"AttributeName": "GSI2PK", "AttributeType": "S"},
                {"AttributeName": "GSI2SK", "AttributeType": "S"},
            ],
            KeySchema=[{"AttributeName": "PK", "KeyType": "HASH"}],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": "GSI1",
                    "KeySchema": [
                        {"AttributeName": "GSI1PK", "KeyType": "HASH"},
                        {"AttributeName": "GSI1SK", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
                {
                    "IndexName": "GSI2",
                    "KeySchema": [
                        {"AttributeName": "GSI2PK", "KeyType": "HASH"},
                        {"AttributeName": "GSI2SK", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "KEYS_ONLY"},
                },
            ],
        )
        yield
        aws.reset_clients()


@pytest.fixture(autouse=True)
def pipeline_calls(monkeypatch):
    """Record pipeline starts instead of invoking a real Lambda."""
    calls: list[str] = []
    monkeypatch.setattr("app.jobs.service.start_pipeline", calls.append)
    return calls


@pytest.fixture(autouse=True)
def continued(monkeypatch):
    """Record the pipeline handing itself the next step instead of invoking a real Lambda."""
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr("app.pipeline.invoke.continue_pipeline", lambda job_id, action: calls.append((job_id, action)))
    return calls


@pytest.fixture
def owner() -> str:
    return str(uuid.uuid4())


class _Ctx:
    aws_request_id = "test-request"


@pytest.fixture
def call():
    """Invoke the Lambda like API Gateway would. Returns (status, parsed_body)."""

    def _call(route: str, owner: str | None, body=None, path=None):
        headers = {"x-owner-id": owner} if owner else {}
        event = {
            "routeKey": route,
            "headers": headers,
            "pathParameters": path,
            "body": json.dumps(body) if body is not None else None,
            "isBase64Encoded": False,
        }
        resp = handler.lambda_handler(event, _Ctx())
        return resp["statusCode"], json.loads(resp["body"])

    return _call
