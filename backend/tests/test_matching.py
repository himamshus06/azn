"""Tests for the deterministic Smart Matching engine."""

from __future__ import annotations

import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from warmth_relay.matching import compute_matches


def test_multi_collection_point_allocation_exact_example():
    """Prompt example: Shelter needs 20 blankets; CP A has 12, CP B has 8 -> total 20."""
    cps = [
        {"id": "cp_a", "name": "Collection Point A", "address": "A St", "active": True},
        {"id": "cp_b", "name": "Collection Point B", "address": "B St", "active": True},
    ]
    inventory = [
        {
            "id": "inv_a",
            "collection_point_id": "cp_a",
            "collection_point_name": "Collection Point A",
            "category": "Blankets",
            "item_name": "Wool Blankets",
            "available_qty": 12,
            "active": True,
        },
        {
            "id": "inv_b",
            "collection_point_id": "cp_b",
            "collection_point_name": "Collection Point B",
            "category": "Blankets",
            "item_name": "Fleece Blankets",
            "available_qty": 8,
            "active": True,
        },
    ]
    requests = [
        {
            "id": "req_1",
            "shelter_id": "sh_a",
            "shelter_name": "Shelter A",
            "delivery_location": "River Rd",
            "category": "Blankets",
            "required_qty": 20,
            "allocated_qty": 0,
            "delivered_qty": 0,
            "urgency": "High",
            "status": "Open",
            "created_at": "2026-12-01T10:00:00.000Z",
        }
    ]

    result = compute_matches(
        requests=requests,
        inventory_items=inventory,
        collection_points=cps,
        deliveries=[],
    )
    assert len(result["matches"]) == 1
    m = result["matches"][0]
    assert m["proposed_allocation_qty"] == 20
    assert m["remaining_shortage"] == 0
    assert m["match_status"] == "Full Match"
    assert m["projected_fulfilment_pct"] == 100.0
    assert [(a["collection_point_id"], a["proposed_qty"]) for a in m["suggested_allocations"]] == [
        ("cp_a", 12),
        ("cp_b", 8),
    ]


def test_urgency_priority_and_shortage_detection():
    """High-urgency request receives scarce stock before Medium-urgency request."""
    cps = [{"id": "cp_a", "name": "CP A", "address": "A", "active": True}]
    inventory = [
        {
            "id": "inv_s",
            "collection_point_id": "cp_a",
            "category": "Sweaters",
            "item_name": "Sweaters",
            "available_qty": 10,
            "active": True,
        }
    ]
    requests = [
        {
            "id": "req_med",
            "shelter_id": "sh_1",
            "shelter_name": "Medium Shelter",
            "category": "Sweaters",
            "required_qty": 10,
            "allocated_qty": 0,
            "delivered_qty": 0,
            "urgency": "Medium",
            "status": "Open",
            "created_at": "2026-12-01T08:00:00.000Z",  # older, but lower urgency
        },
        {
            "id": "req_high",
            "shelter_id": "sh_2",
            "shelter_name": "High Shelter",
            "category": "Sweaters",
            "required_qty": 15,
            "allocated_qty": 0,
            "delivered_qty": 0,
            "urgency": "High",
            "status": "Open",
            "created_at": "2026-12-01T12:00:00.000Z",  # newer, higher urgency
        },
    ]

    result = compute_matches(
        requests=requests,
        inventory_items=inventory,
        collection_points=cps,
        deliveries=[],
    )
    high_match, med_match = result["matches"]
    assert high_match["request_id"] == "req_high"
    assert high_match["proposed_allocation_qty"] == 10
    assert high_match["remaining_shortage"] == 5
    assert high_match["match_status"] == "Partial Match"

    assert med_match["request_id"] == "req_med"
    assert med_match["proposed_allocation_qty"] == 0
    assert med_match["remaining_shortage"] == 10
    assert med_match["match_status"] == "No Stock"
    assert result["summary"]["shortages_by_category"] == {"Sweaters": 15}


def test_pending_deliveries_not_double_proposed():
    """Inventory already queued in Pending delivery must not be double-suggested."""
    cps = [{"id": "cp_a", "name": "CP A", "address": "A", "active": True}]
    inventory = [
        {
            "id": "inv_1",
            "collection_point_id": "cp_a",
            "category": "Blankets",
            "item_name": "Blankets",
            "available_qty": 20,
            "active": True,
        }
    ]
    requests = [
        {
            "id": "req_1",
            "shelter_id": "sh_1",
            "shelter_name": "Shelter 1",
            "category": "Blankets",
            "required_qty": 20,
            "allocated_qty": 0,
            "delivered_qty": 0,
            "urgency": "High",
            "status": "Open",
            "created_at": "2026-12-01T09:00:00.000Z",
        },
        {
            "id": "req_2",
            "shelter_id": "sh_2",
            "shelter_name": "Shelter 2",
            "category": "Blankets",
            "required_qty": 10,
            "allocated_qty": 0,
            "delivered_qty": 0,
            "urgency": "Medium",
            "status": "Open",
            "created_at": "2026-12-01T10:00:00.000Z",
        },
    ]
    deliveries = [
        {
            "id": "del_1",
            "request_id": "req_1",
            "inventory_item_id": "inv_1",
            "quantity": 20,
            "status": "Pending",
        }
    ]

    result = compute_matches(
        requests=requests,
        inventory_items=inventory,
        collection_points=cps,
        deliveries=deliveries,
    )
    m1, m2 = result["matches"]
    assert m1["match_status"] == "Already Allocated"
    assert m1["proposed_allocation_qty"] == 0
    assert m2["match_status"] == "No Stock"
    assert m2["proposed_allocation_qty"] == 0
    assert m2["remaining_shortage"] == 10
