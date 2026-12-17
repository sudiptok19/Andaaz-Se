"""
Single Lambda behind API Gateway HTTP API (payload format 2.0).
Routes are matched on the API Gateway routeKey, e.g. "POST /api/jobs".
"""

import base64
import json
import logging
from collections.abc import Callable
from typing import Any

from app.api.errors import ApiError, bad_request
from app.jobs import service as jobs
from app.recipes import service as recipes
from app.schemas.requests import parse_create_job, parse_owner_id, parse_resource_id

log = logging.getLogger()
log.setLevel(logging.INFO)


def _json(status: int, body: Any) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json", "cache-control": "no-store"},
        "body": json.dumps(body),
    }


def _body(event: dict[str, Any]) -> Any:
    raw = event.get("body")
    if not raw:
        return {}
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise bad_request("Request body must be valid JSON.") from None


def _path(event: dict[str, Any], name: str) -> str | None:
    return (event.get("pathParameters") or {}).get(name)


def create_job(event, owner):
    return 201, jobs.create_job(owner, parse_create_job(_body(event)))


def complete_job(event, owner):
    return 200, jobs.complete_job(owner, parse_resource_id(_path(event, "jobId"), "job"))


def get_job(event, owner):
    return 200, jobs.get_job(owner, parse_resource_id(_path(event, "jobId"), "job"))


def get_transcript(event, owner):
    return 200, jobs.get_transcript(owner, parse_resource_id(_path(event, "jobId"), "job"))


def get_observations(event, owner):
    return 200, jobs.get_observations(owner, parse_resource_id(_path(event, "jobId"), "job"))


def list_recipes(event, owner):
    return 200, {"items": recipes.list_recipes(owner)}


def get_recipe(event, owner):
    return 200, recipes.get_recipe(owner, parse_resource_id(_path(event, "recipeId"), "rcp"))


def delete_recipe(event, owner):
    recipes.delete_recipe(owner, parse_resource_id(_path(event, "recipeId"), "rcp"))
    return 200, {"deleted": True}


ROUTES: dict[str, Callable[[dict[str, Any], str], tuple[int, Any]]] = {
    "POST /api/jobs": create_job,
    "POST /api/jobs/{jobId}/complete": complete_job,
    "GET /api/jobs/{jobId}": get_job,
    "GET /api/jobs/{jobId}/transcript": get_transcript,
    "GET /api/jobs/{jobId}/observations": get_observations,
    "GET /api/recipes": list_recipes,
    "GET /api/recipes/{recipeId}": get_recipe,
    "DELETE /api/recipes/{recipeId}": delete_recipe,
}


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    route = event.get("routeKey", "")
    request_id = getattr(context, "aws_request_id", "local")
    handler = ROUTES.get(route)
    if handler is None:
        return _json(404, {"error": {"code": "NO_ROUTE", "message": "Not found."}})
    try:
        owner = parse_owner_id(event.get("headers") or {})
        status, body = handler(event, owner)
        log.info("request ok", extra={"route": route, "status": status})
        return _json(status, body)
    except ApiError as e:
        log.info("request rejected", extra={"route": route, "status": e.status, "code": e.code})
        return _json(e.status, {"error": {"code": e.code, "message": e.message}})
    except Exception:
        # Full detail goes to CloudWatch; the user gets a safe message and a diagnostic ID.
        log.exception("unhandled error", extra={"route": route})
        return _json(
            500,
            {
                "error": {
                    "code": "INTERNAL",
                    "message": "Something went wrong on our side. Please try again.",
                    "diagnosticId": request_id,
                }
            },
        )
