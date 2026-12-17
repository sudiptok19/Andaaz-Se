"""How the API hands a queued job to the pipeline: an async Lambda invoke."""

import json
import logging

import boto3

from app import config

log = logging.getLogger(__name__)


def start_pipeline(job_id: str) -> None:
    """Fire-and-forget. The pipeline Lambda owns the job from QUEUED onwards."""
    boto3.client("lambda", region_name=config.AWS_REGION).invoke(
        FunctionName=config.PIPELINE_FUNCTION_NAME,
        InvocationType="Event",
        Payload=json.dumps({"action": "start", "jobId": job_id}).encode(),
    )
    log.info("pipeline invoked", extra={"jobId": job_id})
