"""End-to-end Definition of Done workflow & concurrency consistency tests."""

from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from warmth_relay.errors import ConflictError, InsufficientInventoryError
from warmth_relay.local_repository import LocalRepository
from warmth_relay.service import WarmthRelayService


def _make_service(tmp_path: Path) -> WarmthRelayService:
    repo = LocalRepository(str(tmp_path / "test.db"))
    return WarmthRelayService(repo)


def test_complete_definition_of_done_workflow(tmp_path: Path):
    """Steps 1-9 of the Definition of Done."""
    svc = _make_service(tmp_path)

    # 1. Collection point registers 20 blankets
    cp = svc.create_collection_point({"name": "North Hall", "address": "1 Main St"})
    inv = svc.create_inventory_item(
        {
            "collection_point_id": cp["id"],
            "category": "Blankets",
            "item_name": "Wool Blankets",
            "available_qty": 20,
        }
    )
    assert inv["available_qty"] == 20
    assert inv["reserved_qty"] == 0

    # 2. Shelter submits request for 20 blankets
    shelter = svc.create_shelter({"name": "Cedar Shelter", "address": "99 Oak Ave"})
    req = svc.create_request(
        {
            "shelter_id": shelter["id"],
            "category": "Blankets",
            "required_qty": 20,
            "urgency": "High",
            "description": "Urgent overnight blankets",
        }
    )
    assert req["remaining_qty"] == 20
    assert req["delivered_qty"] == 0
    assert req["status"] == "Open"

    # 3. Matching engine identifies available stock
    matches = svc.get_matches()
    assert len(matches["matches"]) == 1
    match = matches["matches"][0]
    assert match["proposed_allocation_qty"] == 20
    assert match["remaining_shortage"] == 0

    # 4. Delivery allocation is created (Pending)
    created_deliveries = svc.create_deliveries_from_match({"request_id": req["id"]})
    assert len(created_deliveries) == 1
    delivery = created_deliveries[0]
    assert delivery["status"] == "Pending"
    assert delivery["quantity"] == 20

    # Request is still unfulfilled until delivered
    req_after_queue = svc.list_requests()[0]
    assert req_after_queue["delivered_qty"] == 0
    assert req_after_queue["pending_qty"] == 20

    # 5 & 6. Volunteer claims the delivery -> inventory reserved atomically
    vol = svc.create_volunteer({"name": "Alex Volunteer", "vehicle_type": "Van"})
    claimed = svc.claim_delivery(delivery["id"], {"volunteer_id": vol["id"]})
    assert claimed["status"] == "Claimed"
    assert claimed["volunteer_id"] == vol["id"]

    inv_after_claim = svc.list_inventory()[0]
    assert inv_after_claim["available_qty"] == 0
    assert inv_after_claim["reserved_qty"] == 20
    assert inv_after_claim["delivered_qty"] == 0

    req_after_claim = svc.list_requests()[0]
    assert req_after_claim["allocated_qty"] == 20
    assert req_after_claim["delivered_qty"] == 0
    assert req_after_claim["remaining_qty"] == 20  # NOT fulfilled yet!
    assert req_after_claim["status"] == "In Progress"

    # 7. Volunteer marks picked up
    picked_up = svc.pickup_delivery(delivery["id"], {"volunteer_id": vol["id"]})
    assert picked_up["status"] == "Picked Up"
    inv_after_pickup = svc.list_inventory()[0]
    assert inv_after_pickup["reserved_qty"] == 20

    # 8. Volunteer confirms delivery
    delivered = svc.confirm_delivery(delivery["id"], {"volunteer_id": vol["id"]})
    assert delivered["status"] == "Delivered"

    # 9. Inventory & shelter fulfilment statistics update accurately
    inv_final = svc.list_inventory()[0]
    assert inv_final["available_qty"] == 0
    assert inv_final["reserved_qty"] == 0
    assert inv_final["delivered_qty"] == 20

    req_final = svc.list_requests()[0]
    assert req_final["allocated_qty"] == 0
    assert req_final["delivered_qty"] == 20
    assert req_final["remaining_qty"] == 0
    assert req_final["fulfilment_pct"] == 100.0
    assert req_final["status"] == "Fulfilled"

    dashboard = svc.get_dashboard()
    assert dashboard["metrics"]["total_available_supplies"] == 0
    assert dashboard["metrics"]["completed_deliveries"] == 1
    assert dashboard["metrics"]["active_deliveries"] == 0
    assert dashboard["metrics"]["total_supplies_delivered"] == 20
    assert dashboard["metrics"]["outstanding_requests"] == 0


def test_concurrent_duplicate_claims_prevented(tmp_path: Path):
    """Two volunteers racing to claim the same delivery: exactly one wins."""
    svc = _make_service(tmp_path)
    cp = svc.create_collection_point({"name": "Hall", "address": "1 St"})
    inv = svc.create_inventory_item(
        {"collection_point_id": cp["id"], "category": "Blankets", "available_qty": 10}
    )
    sh = svc.create_shelter({"name": "Shelter", "address": "2 St"})
    req = svc.create_request(
        {"shelter_id": sh["id"], "category": "Blankets", "required_qty": 10, "urgency": "High"}
    )
    delivery = svc.create_delivery(
        {"request_id": req["id"], "inventory_item_id": inv["id"], "quantity": 10}
    )
    vol1 = svc.create_volunteer({"name": "Vol 1"})
    vol2 = svc.create_volunteer({"name": "Vol 2"})
    vol3 = svc.create_volunteer({"name": "Vol 3"})

    def attempt(vol_id: str) -> str:
        try:
            svc.claim_delivery(delivery["id"], {"volunteer_id": vol_id})
            return "claimed"
        except ConflictError:
            return "conflict"

    with ThreadPoolExecutor(max_workers=3) as pool:
        outcomes = list(pool.map(attempt, [vol1["id"], vol2["id"], vol3["id"]]))

    assert outcomes.count("claimed") == 1
    assert outcomes.count("conflict") == 2

    inv_after = svc.list_inventory()[0]
    assert inv_after["available_qty"] == 0
    assert inv_after["reserved_qty"] == 10


def test_concurrent_over_reservation_prevented(tmp_path: Path):
    """If inventory drops before claim, claiming fails without negative stock."""
    svc = _make_service(tmp_path)
    cp = svc.create_collection_point({"name": "Hall", "address": "1 St"})
    inv = svc.create_inventory_item(
        {"collection_point_id": cp["id"], "category": "Jackets", "available_qty": 10}
    )
    sh = svc.create_shelter({"name": "Shelter", "address": "2 St"})
    req = svc.create_request(
        {"shelter_id": sh["id"], "category": "Jackets", "required_qty": 10, "urgency": "High"}
    )
    delivery = svc.create_delivery(
        {"request_id": req["id"], "inventory_item_id": inv["id"], "quantity": 10}
    )
    vol = svc.create_volunteer({"name": "Vol"})

    # Reduce stock directly before volunteer claims
    svc.update_inventory_item(inv["id"], {"available_qty": 4})

    with pytest.raises(InsufficientInventoryError):
        svc.claim_delivery(delivery["id"], {"volunteer_id": vol["id"]})

    # Inventory remains untouched and non-negative
    inv_after = svc.list_inventory()[0]
    assert inv_after["available_qty"] == 4
    assert inv_after["reserved_qty"] == 0


def test_cancel_claimed_delivery_releases_reserved_inventory(tmp_path: Path):
    svc = _make_service(tmp_path)
    cp = svc.create_collection_point({"name": "Hall", "address": "1 St"})
    inv = svc.create_inventory_item(
        {"collection_point_id": cp["id"], "category": "Sweaters", "available_qty": 12}
    )
    sh = svc.create_shelter({"name": "Shelter", "address": "2 St"})
    req = svc.create_request(
        {"shelter_id": sh["id"], "category": "Sweaters", "required_qty": 8, "urgency": "Medium"}
    )
    delivery = svc.create_delivery(
        {"request_id": req["id"], "inventory_item_id": inv["id"], "quantity": 8}
    )
    vol = svc.create_volunteer({"name": "Vol"})

    svc.claim_delivery(delivery["id"], {"volunteer_id": vol["id"]})
    assert svc.list_inventory()[0]["available_qty"] == 4
    assert svc.list_inventory()[0]["reserved_qty"] == 8

    cancelled = svc.cancel_delivery(delivery["id"])
    assert cancelled["status"] == "Cancelled"
    assert svc.list_inventory()[0]["available_qty"] == 12
    assert svc.list_inventory()[0]["reserved_qty"] == 0
    assert svc.list_requests()[0]["allocated_qty"] == 0
    assert svc.list_requests()[0]["status"] == "Open"


def test_cannot_deactivate_inventory_with_reserved_stock(tmp_path: Path):
    svc = _make_service(tmp_path)
    cp = svc.create_collection_point({"name": "Hall", "address": "1 St"})
    inv = svc.create_inventory_item(
        {"collection_point_id": cp["id"], "category": "Blankets", "available_qty": 5}
    )
    sh = svc.create_shelter({"name": "Shelter", "address": "2 St"})
    req = svc.create_request(
        {"shelter_id": sh["id"], "category": "Blankets", "required_qty": 5, "urgency": "High"}
    )
    delivery = svc.create_delivery(
        {"request_id": req["id"], "inventory_item_id": inv["id"], "quantity": 5}
    )
    vol = svc.create_volunteer({"name": "Vol"})
    svc.claim_delivery(delivery["id"], {"volunteer_id": vol["id"]})

    with pytest.raises(ConflictError):
        svc.update_inventory_item(inv["id"], {"active": False})

    with pytest.raises(ConflictError):
        svc.update_collection_point(cp["id"], {"active": False})
