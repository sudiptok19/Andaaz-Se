"""How the API hands a queued job to the pipeline: async Lambda invokes, one per branch."""

import json
import logging

import boto3

from app import config

log = logging.getLogger(__name__)


def start_pipeline(job_id: str) -> None:
    """Fire-and-forget. Speech and video branches run in parallel and join later."""
    client = boto3.client("lambda", region_name=config.AWS_REGION)
    for action in ("start", "analyse_video"):
        client.invoke(
            FunctionName=config.PIPELINE_FUNCTION_NAME,
            InvocationType="Event",
            Payload=json.dumps({"action": action, "jobId": job_id}).encode(),
        )
    log.info("pipeline invoked", extra={"jobId": job_id})
