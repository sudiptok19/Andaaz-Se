"""Phase 6 step: reconciled events -> validated quantity results (jobs/{jobId}/estimates.json)."""

import json
import logging
from typing import Any

from app import config
from app.estimation.calibration import parse_calibrations
from app.estimation.estimator import estimate_quantity
from app.estimation.schema import EstimateSet
from app.jobs.model import job_pk
from app.storage import aws

log = logging.getLogger(__name__)


def estimate_all(job: dict[str, Any], reconciled: dict[str, Any]) -> dict[str, Any]:
    calibrations = parse_calibrations(job.get("context"))
    items = []
    for i, event in enumerate(reconciled["ingredientEvents"], start=1):
        item = estimate_quantity(event, calibrations)
        items.append({"ingredientId": f"ing_{i}", **item})
    result = EstimateSet(
        jobId=job["jobId"],
        ingredients=items,
        calibrations=[{**c, "perUnit": list(c["perUnit"])} for c in calibrations],
        reviewRequired=any(x["reviewRequired"] for x in items),
    )
    return result.model_dump()


def summary(estimates: dict[str, Any]) -> dict[str, int]:
    counts = {"stated": 0, "estimated": 0, "not_estimated": 0, "conflicted": 0}
    for item in estimates["ingredients"]:
        counts[item["quantityStatus"]] += 1
    return counts


def run(job: dict[str, Any], reconciled: dict[str, Any]) -> dict[str, int]:
    estimates = estimate_all(job, reconciled)
    key = config.estimates_key(job["jobId"])
    aws.s3().put_object(
        Bucket=config.BUCKET_NAME,
        Key=key,
        Body=json.dumps(estimates, ensure_ascii=False).encode("utf-8"),
        ContentType="application/json; charset=utf-8",
    )
    counts = summary(estimates)
    aws.table().update_item(
        Key={"PK": job_pk(job["jobId"])},
        UpdateExpression="SET estimatesS3Key = :k, reviewRequired = :r",
        ExpressionAttributeValues={":k": key, ":r": estimates["reviewRequired"]},
    )
    log.info("quantities estimated", extra={"jobId": job["jobId"], **counts, "calibrations": len(estimates["calibrations"])})
    return counts
