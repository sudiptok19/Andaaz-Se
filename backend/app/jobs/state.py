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
    return transition(job_id, from_statuses, "FAILED", set_attrs=attrs)
