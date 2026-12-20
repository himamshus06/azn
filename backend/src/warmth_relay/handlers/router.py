"""Unified API Gateway Lambda router and domain-specific Lambda entrypoints.

Each AWS Lambda function defined in template.yaml can point directly to its
domain handler (e.g., warmth_relay.handlers.deliveries.lambda_handler) OR to
warmth_relay.handlers.router.lambda_handler. Keeping thin, per-domain handlers
keeps cold starts light while reusing WarmthRelayService cleanly.
"""

from __future__ import annotations

import re
from typing import Any

from ..errors import NotFoundError
from ..factory import get_repository
from ..http_utils import (
    extract_method_and_path,
    extract_query_params,
    handle_exceptions,
    json_response,
    parse_json_body,
)
from ..models import CATEGORIES, URGENCIES
from ..service import WarmthRelayService


def _svc() -> WarmthRelayService:
    return WarmthRelayService(get_repository())


def _match_route(pattern: str, path: str) -> dict[str, str] | None:
    regex = "^" + re.sub(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}", r"(?P<\1>[^/]+)", pattern) + "$"
    m = re.match(regex, path)
    return m.groupdict() if m else None


@handle_exceptions
def lambda_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    method, path = extract_method_and_path(event)
    query = extract_query_params(event)
    svc = _svc()

    # Health & metadata
    if method == "GET" and path in ("/", "/health", "/api/health"):
        return json_response(
            200,
            {
                "status": "ok",
                "service": "warmth-relay",
                "categories": list(CATEGORIES),
                "urgencies": list(URGENCIES),
            },
        )

    # Dashboard & Impact
    if method == "GET" and path == "/api/dashboard":
        return json_response(200, svc.get_dashboard())
    if method == "GET" and path == "/api/impact":
        return json_response(200, svc.get_impact())
    if method == "GET" and path == "/api/activity":
        limit = int(query.get("limit", "25"))
        return json_response(200, {"items": svc.repo.list_activity(limit=max(1, min(limit, 100)))})

    # Collection Points
    if path == "/api/collection-points":
        if method == "GET":
            include_inactive = query.get("include_inactive", "true").lower() != "false"
            return json_response(200, {"items": svc.list_collection_points(include_inactive=include_inactive)})
        if method == "POST":
            return json_response(201, svc.create_collection_point(parse_json_body(event)))

    if (params := _match_route("/api/collection-points/{cp_id}", path)) is not None:
        cp_id = params["cp_id"]
        if method == "GET":
            cp = svc.repo.get_collection_point(cp_id)
            if not cp:
                raise NotFoundError(f"Collection point '{cp_id}' not found.")
            return json_response(200, cp)
        if method in ("PATCH", "PUT"):
            return json_response(200, svc.update_collection_point(cp_id, parse_json_body(event)))

    # Inventory
    if path == "/api/inventory":
        if method == "GET":
            include_inactive = query.get("include_inactive", "true").lower() != "false"
            items = svc.list_inventory(
                category=query.get("category") or None,
                collection_point_id=query.get("collection_point_id") or None,
                include_inactive=include_inactive,
            )
            return json_response(200, {"items": items})
        if method == "POST":
            return json_response(201, svc.create_inventory_item(parse_json_body(event)))

    if (params := _match_route("/api/inventory/{item_id}", path)) is not None:
        item_id = params["item_id"]
        if method in ("PATCH", "PUT"):
            return json_response(200, svc.update_inventory_item(item_id, parse_json_body(event)))
        if method == "DELETE":
            return json_response(200, svc.update_inventory_item(item_id, {"active": False}))

    # Shelters
    if path == "/api/shelters":
        if method == "GET":
            return json_response(200, {"items": svc.list_shelters()})
        if method == "POST":
            return json_response(201, svc.create_shelter(parse_json_body(event)))

    # Requests
    if path == "/api/requests":
        if method == "GET":
            items = svc.list_requests(
                status=query.get("status") or None,
                urgency=query.get("urgency") or None,
                category=query.get("category") or None,
            )
            return json_response(200, {"items": items})
        if method == "POST":
            return json_response(201, svc.create_request(parse_json_body(event)))

    if (params := _match_route("/api/requests/{request_id}", path)) is not None:
        request_id = params["request_id"]
        if method in ("PATCH", "PUT"):
            return json_response(200, svc.update_request(request_id, parse_json_body(event)))

    # Smart Matching
    if path == "/api/matching" and method == "GET":
        include_covered = query.get("include_covered", "true").lower() != "false"
        return json_response(200, svc.get_matches(include_fully_covered=include_covered))
    if path == "/api/matching/allocate" and method == "POST":
        created = svc.create_deliveries_from_match(parse_json_body(event))
        return json_response(201, {"items": created})

    # Volunteers
    if path == "/api/volunteers":
        if method == "GET":
            return json_response(200, {"items": svc.list_volunteers()})
        if method == "POST":
            return json_response(201, svc.create_volunteer(parse_json_body(event)))

    # Deliveries
    if path == "/api/deliveries":
        if method == "GET":
            items = svc.list_deliveries(
                status=query.get("status") or None,
                volunteer_id=query.get("volunteer_id") or None,
            )
            return json_response(200, {"items": items})
        if method == "POST":
            return json_response(201, svc.create_delivery(parse_json_body(event)))

    if (params := _match_route("/api/deliveries/{delivery_id}/claim", path)) is not None and method == "POST":
        return json_response(200, svc.claim_delivery(params["delivery_id"], parse_json_body(event)))
    if (params := _match_route("/api/deliveries/{delivery_id}/pickup", path)) is not None and method == "POST":
        return json_response(200, svc.pickup_delivery(params["delivery_id"], parse_json_body(event)))
    if (params := _match_route("/api/deliveries/{delivery_id}/deliver", path)) is not None and method == "POST":
        return json_response(200, svc.confirm_delivery(params["delivery_id"], parse_json_body(event)))
    if (params := _match_route("/api/deliveries/{delivery_id}/cancel", path)) is not None and method == "POST":
        return json_response(200, svc.cancel_delivery(params["delivery_id"]))

    raise NotFoundError(f"Route {method} {path} not found.")
