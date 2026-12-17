"""Recipe reads and deletes. Recipes are written by the processing pipeline (Phase 7)."""

import logging
from decimal import Decimal
from typing import Any

from boto3.dynamodb.conditions import Key

from app import config
from app.api.errors import ApiError, not_found
from app.storage import aws

log = logging.getLogger(__name__)

LIST_LIMIT = 50


def recipe_pk(recipe_id: str) -> str:
    return f"RECIPE#{recipe_id}"


def owner_index_pk(owner_id: str) -> str:
    return f"OWNER#{owner_id}"


def _plain(value: Any) -> Any:
    """DynamoDB returns Decimals; convert to int/float for JSON."""
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return value


def _get_owned(owner_id: str, recipe_id: str) -> dict[str, Any]:
    item = aws.table().get_item(Key={"PK": recipe_pk(recipe_id)}).get("Item")
    if not item or item.get("ownerId") != owner_id:
        raise not_found("This recipe is not in your cookbook.")
    return item


def to_public(item: dict[str, Any], video_url: str | None) -> dict[str, Any]:
    item = _plain(item)
    return {
        "recipeId": item["recipeId"],
        "jobId": item["jobId"],
        "title": item["title"],
        "cookName": item.get("cookName"),
        "language": item["language"],
        "createdAt": item["createdAt"],
        "servings": item.get("servings"),
        "durationMs": item.get("durationMs"),
        "ingredients": item.get("ingredients", []),
        "steps": item.get("steps", []),
        "kitchenQuotes": item.get("kitchenQuotes", []),
        "sourceVideoUrl": video_url,
        "reviewRequired": bool(item.get("reviewRequired", False)),
        "reviewReasons": item.get("reviewReasons", []),
        "isSample": bool(item.get("isSample", False)),
    }


def get_recipe(owner_id: str, recipe_id: str) -> dict[str, Any]:
    item = _get_owned(owner_id, recipe_id)
    video_url = None
    if item.get("sourceVideoS3Key"):
        # Short-lived playback link, issued per read; never stored.
        video_url = aws.s3().generate_presigned_url(
            "get_object",
            Params={"Bucket": config.BUCKET_NAME, "Key": item["sourceVideoS3Key"]},
            ExpiresIn=config.PLAYBACK_URL_TTL_SECONDS,
        )
    return to_public(item, video_url)


def list_recipes(owner_id: str) -> list[dict[str, Any]]:
    resp = aws.table().query(
        IndexName="GSI1",
        KeyConditionExpression=Key("GSI1PK").eq(owner_index_pk(owner_id)) & Key("GSI1SK").begins_with("RECIPE#"),
        ScanIndexForward=False,  # newest first
        Limit=LIST_LIMIT,
    )
    out = []
    for raw in resp.get("Items", []):
        item = _plain(raw)
        out.append(
            {
                "recipeId": item["recipeId"],
                "title": item["title"],
                "cookName": item.get("cookName"),
                "language": item["language"],
                "createdAt": item["createdAt"],
                "ingredientCount": len(item.get("ingredients", [])),
                "stepCount": len(item.get("steps", [])),
                "reviewRequired": bool(item.get("reviewRequired", False)),
                "isSample": bool(item.get("isSample", False)),
            }
        )
    return out


def _delete_prefix(prefix: str) -> int:
    s3 = aws.s3()
    deleted = 0
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=config.BUCKET_NAME, Prefix=prefix):
        keys = [{"Key": o["Key"]} for o in page.get("Contents", [])]
        if keys:
            s3.delete_objects(Bucket=config.BUCKET_NAME, Delete={"Objects": keys, "Quiet": True})
            deleted += len(keys)
    return deleted


def delete_recipe(owner_id: str, recipe_id: str) -> None:
    """
    Deletes the recipe and everything made from the family's video: the video itself, the
    transcript, video notes and intermediate files, and the job record. Idempotent for the owner.
    """
    try:
        item = _get_owned(owner_id, recipe_id)
    except ApiError:
        # Already gone (or never theirs): report success without revealing which.
        return
    job_id = item.get("jobId")
    if item.get("sourceVideoS3Key"):
        aws.s3().delete_object(Bucket=config.BUCKET_NAME, Key=item["sourceVideoS3Key"])
    files = 0
    if job_id:
        for prefix in (f"uploads/{job_id}/", f"jobs/{job_id}/", f"work/{job_id}/"):
            files += _delete_prefix(prefix)
        aws.table().delete_item(Key={"PK": f"JOB#{job_id}"})
    aws.table().delete_item(Key={"PK": recipe_pk(recipe_id)})
    log.info("recipe deleted", extra={"recipeId": recipe_id, "filesDeleted": files})
