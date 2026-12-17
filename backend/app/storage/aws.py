"""Lazily created AWS clients, so tests can patch AWS before first use."""

from functools import lru_cache

import boto3
from botocore.config import Config

from app import config

_retry = Config(retries={"max_attempts": 3, "mode": "standard"})


@lru_cache(maxsize=1)
def table():
    return boto3.resource("dynamodb", region_name=config.AWS_REGION, config=_retry).Table(config.TABLE_NAME)


@lru_cache(maxsize=1)
def s3():
    # Regional virtual-hosted endpoint + SigV4, so signed URLs work outside us-east-1 without redirects.
    return boto3.client(
        "s3",
        region_name=config.AWS_REGION,
        endpoint_url=f"https://s3.{config.AWS_REGION}.amazonaws.com",
        config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}, retries=_retry.retries),
    )


def reset_clients() -> None:
    """Used by tests between AWS mocks."""
    table.cache_clear()
    s3.cache_clear()
