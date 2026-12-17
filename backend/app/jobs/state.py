"""
Guarded job status transitions. Every stage change goes through `transition`,
which only succeeds if the job is currently in one of the expected statuses.
This makes duplicate events and retries harmless (playbook §9: idempotency).
"""

import logging
from datetime import UTC, datetime
from typing import Any

from botocore.exceptions import ClientError

from app.jobs.model import STAGE_TEXT, job_pk
from app.storage import aws

log = logging.getLogger(__name__)

# Jobs in these statuses carry GSI2PK/GSI2SK, a small sparse index the sweeper reads to find
# jobs that stopped moving. Terminal statuses remove the keys, so the index only holds live work.
ACTIVE_STATUSES = ("QUEUED", "TRANSCRIBING", "ANALYSING_VIDEO", "GENERATING_RECIPE")
ACTIVE_INDEX_PK = "ACTIVE"


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def load(job_id: str) -> dict[str, Any] | None:
    return aws.table().get_item(Key={"PK": job_pk(job_id)}, ConsistentRead=True).get("Item")


def transition(
    job_id: str,
    from_statuses: tuple[str, ...],
    to_status: str,
    *,
    set_attrs: dict[str, Any] | None = None,
    remove_attrs: tuple[str, ...] = (),
) -> bool:
    """Move a job to `to_status` if it is in `from_statuses`. Returns False if another actor got there first."""
    names = {"#s": "status"}
    values: dict[str, Any] = {":to": to_status, ":stage": STAGE_TEXT[to_status], ":now": now_iso()}
    sets = ["#s = :to", "stage = :stage", "updatedAt = :now"]
    remove_attrs = tuple(remove_attrs)
    if to_status in ACTIVE_STATUSES:
        values[":active"] = ACTIVE_INDEX_PK
        sets += ["GSI2PK = :active", "GSI2SK = :now"]  # GSI2SK = when this stage began
    else:
        remove_attrs += ("GSI2PK", "GSI2SK")
    for i, (key, value) in enumerate((set_attrs or {}).items()):
        names[f"#a{i}"] = key
        values[f":a{i}"] = value
        sets.append(f"#a{i} = :a{i}")
    conds = []
    for i, status in enumerate(from_statuses):
        values[f":f{i}"] = status
        conds.append(f":f{i}")
    expr = "SET " + ", ".join(sets)
    if remove_attrs:
        removes = []
        for i, key in enumerate(remove_attrs):
            names[f"#r{i}"] = key
            removes.append(f"#r{i}")
        expr += " REMOVE " + ", ".join(removes)
    try:
        aws.table().update_item(
            Key={"PK": job_pk(job_id)},
            UpdateExpression=expr,
            ConditionExpression=f"#s IN ({', '.join(conds)})",
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
        )
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            log.info("transition skipped", extra={"jobId": job_id, "to": to_status, "expectedFrom": list(from_statuses)})
            return False
        raise
    log.info("job transition", extra={"jobId": job_id, "to": to_status})
    return True


def fail(job_id: str, from_statuses: tuple[str, ...], code: str, message: str, failed_stage: str | None = None) -> bool:
    attrs: dict[str, Any] = {"errorCode": code, "userFacingError": message}
    if failed_stage:
        attrs["failedStage"] = failed_stage
    won = transition(job_id, from_statuses, "FAILED", set_attrs=attrs)
    if won:
        _mark_source_for_expiry(job_id)
    return won


def _mark_source_for_expiry(job_id: str) -> None:
    """A failed job's video is not needed: tag it so the bucket lifecycle deletes it after a few days."""
    from app import config

    job = load(job_id)
    key = (job or {}).get("sourceS3Key")
    if not key:
        return
    try:
        aws.s3().put_object_tagging(
            Bucket=config.BUCKET_NAME, Key=key, Tagging={"TagSet": [{"Key": config.FAILED_TAG_KEY, "Value": config.FAILED_TAG_VALUE}]}
        )
    except ClientError as e:  # the object may already be gone; never let cleanup hide the real failure
        log.warning("could not tag failed upload", extra={"jobId": job_id, "code": e.response.get("Error", {}).get("Code")})
