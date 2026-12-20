"""Deterministic, transparent smart matching engine for Warmth Relay.

No LLM is used. Requests are prioritized deterministically by:
  1. Urgency (High -> Medium -> Low)
  2. Creation time (oldest first)
  3. Request ID (ascending tie-breaker)

For each request with remaining unassigned need, matching inventory items are
selected from active collection points with the same category, preferring
larger available lots first (to minimize volunteer pickup stops), with
deterministic tie-breakers on name and ID.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .models import URGENCY_RANK


def compute_matches(
    *,
    requests: list[dict[str, Any]],
    inventory_items: list[dict[str, Any]],
    collection_points: list[dict[str, Any]],
    deliveries: list[dict[str, Any]],
    include_fully_covered: bool = True,
) -> dict[str, Any]:
    cp_by_id = {cp["id"]: cp for cp in collection_points}

    # Track quantities tied to Pending (unclaimed) deliveries so the matcher
    # does not propose duplicate allocations for the same request or same stock.
    pending_by_request: dict[str, int] = defaultdict(int)
    pending_by_item: dict[str, int] = defaultdict(int)
    for delivery in deliveries:
        if delivery.get("status") == "Pending":
            qty = int(delivery.get("quantity", 0))
            pending_by_request[delivery["request_id"]] += qty
            pending_by_item[delivery["inventory_item_id"]] += qty

    # Build working stock pool from active inventory at active collection points.
    total_category_available: dict[str, int] = defaultdict(int)
    pool_by_category: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for item in inventory_items:
        if not item.get("active", True):
            continue
        cp = cp_by_id.get(item["collection_point_id"])
        if not cp or not cp.get("active", True):
            continue
        raw_available = int(item.get("available_qty", 0))
        if raw_available <= 0:
            continue
        cat = item["category"]
        total_category_available[cat] += raw_available
        uncommitted = max(0, raw_available - pending_by_item.get(item["id"], 0))
        pool_by_category[cat].append(
            {
                "inventory_item_id": item["id"],
                "item_name": item.get("item_name") or cat,
                "category": cat,
                "collection_point_id": cp["id"],
                "collection_point_name": cp["name"],
                "collection_point_address": cp.get("address", ""),
                "raw_available_qty": raw_available,
                "remaining_pool_qty": uncommitted,
                "is_demo": bool(item.get("is_demo", False)),
            }
        )

    # Sort each category pool deterministically: largest lot first to minimize stops.
    for cat in pool_by_category:
        pool_by_category[cat].sort(
            key=lambda entry: (
                -entry["remaining_pool_qty"],
                entry["collection_point_name"].lower(),
                entry["collection_point_id"],
                entry["inventory_item_id"],
            )
        )

    # Consider outstanding (non-fulfilled, non-closed) requests in priority order.
    open_requests = [
        req
        for req in requests
        if req.get("status") not in ("Fulfilled", "Closed")
        and int(req.get("delivered_qty", 0)) < int(req.get("required_qty", 0))
    ]
    open_requests.sort(
        key=lambda req: (
            URGENCY_RANK.get(req.get("urgency", "Low"), 99),
            req.get("created_at", ""),
            req.get("id", ""),
        )
    )

    matches: list[dict[str, Any]] = []
    total_proposed_units = 0
    total_shortage_units = 0
    total_net_need_units = 0

    for req in open_requests:
        required_qty = int(req.get("required_qty", 0))
        allocated_qty = int(req.get("allocated_qty", 0))
        delivered_qty = int(req.get("delivered_qty", 0))
        pending_qty = pending_by_request.get(req["id"], 0)
        unfulfilled_qty = max(0, required_qty - delivered_qty)
        net_need = max(0, unfulfilled_qty - allocated_qty - pending_qty)
        category = req["category"]

        pool = pool_by_category.get(category, [])
        # Re-sort pool dynamically by remaining quantity descending for best multi-point split.
        pool.sort(
            key=lambda entry: (
                -entry["remaining_pool_qty"],
                entry["collection_point_name"].lower(),
                entry["collection_point_id"],
                entry["inventory_item_id"],
            )
        )
        pool_available_before = sum(entry["remaining_pool_qty"] for entry in pool)

        allocations: list[dict[str, Any]] = []
        proposed_qty = 0
        need_left = net_need

        if need_left > 0:
            for entry in pool:
                if need_left <= 0:
                    break
                take = min(need_left, entry["remaining_pool_qty"])
                if take <= 0:
                    continue
                entry["remaining_pool_qty"] -= take
                proposed_qty += take
                need_left -= take
                allocations.append(
                    {
                        "collection_point_id": entry["collection_point_id"],
                        "collection_point_name": entry["collection_point_name"],
                        "collection_point_address": entry["collection_point_address"],
                        "inventory_item_id": entry["inventory_item_id"],
                        "item_name": entry["item_name"],
                        "category": category,
                        "available_qty": entry["raw_available_qty"],
                        "proposed_qty": take,
                    }
                )

        remaining_shortage = max(0, net_need - proposed_qty)
        current_fulfilment_pct = (
            round(min(100.0, (delivered_qty / required_qty) * 100.0), 1)
            if required_qty > 0
            else 0.0
        )
        projected_covered = delivered_qty + allocated_qty + pending_qty + proposed_qty
        projected_fulfilment_pct = (
            round(min(100.0, (projected_covered / required_qty) * 100.0), 1)
            if required_qty > 0
            else 0.0
        )

        if net_need == 0:
            match_status = "Already Allocated"
        elif proposed_qty == net_need:
            match_status = "Full Match"
        elif proposed_qty > 0:
            match_status = "Partial Match"
        else:
            match_status = "No Stock"

        if not include_fully_covered and net_need == 0:
            continue

        total_net_need_units += net_need
        total_proposed_units += proposed_qty
        total_shortage_units += remaining_shortage

        matches.append(
            {
                "request_id": req["id"],
                "shelter_id": req["shelter_id"],
                "shelter_name": req["shelter_name"],
                "delivery_location": req.get("delivery_location", ""),
                "category": category,
                "urgency": req.get("urgency", "Low"),
                "description": req.get("description", ""),
                "request_status": req.get("status", "Open"),
                "required_qty": required_qty,
                "delivered_qty": delivered_qty,
                "allocated_qty": allocated_qty,
                "pending_qty": pending_qty,
                "remaining_qty": unfulfilled_qty,
                "net_need_qty": net_need,
                "total_category_available_qty": total_category_available.get(category, 0),
                "available_pool_qty": pool_available_before,
                "proposed_allocation_qty": proposed_qty,
                "remaining_shortage": remaining_shortage,
                "current_fulfilment_pct": current_fulfilment_pct,
                "projected_fulfilment_pct": projected_fulfilment_pct,
                "match_status": match_status,
                "suggested_allocations": allocations,
                "is_demo": bool(req.get("is_demo", False)),
                "created_at": req.get("created_at", ""),
            }
        )

    shortages_by_category: dict[str, int] = defaultdict(int)
    for m in matches:
        if m["remaining_shortage"] > 0:
            shortages_by_category[m["category"]] += m["remaining_shortage"]

    return {
        "matches": matches,
        "summary": {
            "outstanding_requests": len(matches),
            "full_matches": sum(1 for m in matches if m["match_status"] == "Full Match"),
            "partial_matches": sum(1 for m in matches if m["match_status"] == "Partial Match"),
            "no_stock": sum(1 for m in matches if m["match_status"] == "No Stock"),
            "already_allocated": sum(1 for m in matches if m["match_status"] == "Already Allocated"),
            "total_net_need_units": total_net_need_units,
            "total_proposed_units": total_proposed_units,
            "total_shortage_units": total_shortage_units,
            "shortages_by_category": dict(sorted(shortages_by_category.items())),
        },
        "algorithm": {
            "name": "Deterministic Priority-First Multi-Point Allocation",
            "priority_order": ["urgency (High > Medium > Low)", "oldest request first", "request ID"],
            "source_selection": "largest available lot first to minimize volunteer pickup stops",
        },
    }
