"""API Gateway HTTP event parsing and JSON response helpers."""

from __future__ import annotations

import json
import logging
from decimal import Decimal
from typing import Any

from .config import get_settings
from .errors import AppError, ValidationError

logger = logging.getLogger("warmth_relay")


def _json_default(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def cors_headers() -> dict[str, str]:
    origin = get_settings().cors_allowed_origin
    return {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Headers": "Content-Type,Authorization,X-Requested-With",
        "Access-Control-Allow-Methods": "GET,POST,PUT,PATCH,DELETE,OPTIONS",
    }


def json_response(status_code: int, body: Any) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": cors_headers(),
        "body": json.dumps(body, default=_json_default),
    }


def parse_json_body(event: dict[str, Any]) -> dict[str, Any]:
    raw = event.get("body")
    if raw is None or raw == "":
        return {}
    if isinstance(raw, dict):
        return raw
    if event.get("isBase64Encoded"):
        import base64

        raw = base64.b64decode(raw).decode("utf-8")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValidationError("Request body must be valid JSON.") from exc
    if not isinstance(parsed, dict):
        raise ValidationError("Request body must be a JSON object.")
    return parsed


def extract_method_and_path(event: dict[str, Any]) -> tuple[str, str]:
    # Support both API Gateway HTTP API (v2) and REST API (v1) event formats
    http_ctx = event.get("requestContext", {}).get("http", {})
    method = (http_ctx.get("method") or event.get("httpMethod") or "GET").upper()
    path = http_ctx.get("path") or event.get("rawPath") or event.get("path") or "/"
    # Strip stage prefix if present in REST API v1
    stage = event.get("requestContext", {}).get("stage")
    if stage and stage != "$default" and path.startswith(f"/{stage}/"):
        path = path[len(stage) + 1 :]
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    return method, path


def extract_query_params(event: dict[str, Any]) -> dict[str, str]:
    params = event.get("queryStringParameters") or {}
    return {str(k): str(v) for k, v in params.items() if v is not None}


def handle_exceptions(fn):
    def wrapper(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
        method, _ = extract_method_and_path(event)
        if method == "OPTIONS":
            return {"statusCode": 204, "headers": cors_headers(), "body": ""}
        try:
            return fn(event, context)
        except AppError as exc:
            return json_response(
                exc.status_code,
                {"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
            )
        except Exception:
            logger.exception("Unhandled error in Lambda handler")
            return json_response(
                500,
                {
                    "error": {
                        "code": "internal_error",
                        "message": "An unexpected server error occurred. Please try again.",
                    }
                },
            )

    return wrapper
