"""Business logic layer for Warmth Relay.

Keeps validation, orchestration, and aggregation separate from Lambda/HTTP handlers.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .errors import ConflictError, InsufficientInventoryError, NotFoundError, ValidationError
from .matching import compute_matches
from .models import (
    CATEGORIES,
    compute_request_status,
    enrich_inventory,
    enrich_request,
    new_id,
    optional_str,
    require_bool,
    require_category,
    require_int,
    require_non_empty_str,
    require_urgency,
    utc_now_iso,
)
from .repository import WarmthRelayRepository


class WarmthRelayService:
    def __init__(self, repo: WarmthRelayRepository) -> None:
        self.repo = repo

    def _build_activity(
        self,
        *,
        event_type: str,
        summary: str,
        entity_type: str,
        entity_id: str,
        quantity: int | None = None,
        category: str | None = None,
        is_demo: bool = False,
    ) -> dict[str, Any]:
        return {
            "id": new_id("act"),
            "event_type": event_type,
            "summary": summary,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "quantity": quantity,
            "category": category,
            "is_demo": is_demo,
            "created_at": utc_now_iso(),
        }

    def _pending_by_request(self, deliveries: list[dict[str, Any]]) -> dict[str, int]:
        counts: dict[str, int] = defaultdict(int)
        for d in deliveries:
            if d.get("status") == "Pending":
                counts[d["request_id"]] += int(d.get("quantity", 0))
        return counts

    # ------------------------------------------------------------------
    # Collection Points
    # ------------------------------------------------------------------
    def list_collection_points(self, *, include_inactive: bool = True) -> list[dict[str, Any]]:
        cps = self.repo.list_collection_points()
        inv = self.repo.list_inventory_items()
        totals: dict[str, dict[str, int]] = defaultdict(
            lambda: {"available_qty": 0, "reserved_qty": 0, "delivered_qty": 0, "active_listings": 0}
        )
        for item in inv:
            if not item.get("active", True):
                continue
            bucket = totals[item["collection_point_id"]]
            bucket["available_qty"] += int(item.get("available_qty", 0))
            bucket["reserved_qty"] += int(item.get("reserved_qty", 0))
            bucket["delivered_qty"] += int(item.get("delivered_qty", 0))
            bucket["active_listings"] += 1

        results: list[dict[str, Any]] = []
        for cp in cps:
            if not include_inactive and not cp.get("active", True):
                continue
            results.append({**cp, **totals[cp["id"]]})
        return results

    def create_collection_point(self, payload: dict[str, Any]) -> dict[str, Any]:
        now = utc_now_iso()
        is_demo = require_bool(payload.get("is_demo"), "is_demo", default=False)
        record = {
            "id": new_id("cp"),
            "name": require_non_empty_str(payload.get("name"), "name", max_len=120),
            "address": require_non_empty_str(payload.get("address"), "address", max_len=240),
            "contact_name": optional_str(payload.get("contact_name"), "contact_name", max_len=120),
            "contact_phone": optional_str(payload.get("contact_phone"), "contact_phone", max_len=40),
            "notes": optional_str(payload.get("notes"), "notes", max_len=500),
            "active": True,
            "is_demo": is_demo,
            "created_at": now,
            "updated_at": now,
        }
        created = self.repo.create_collection_point(record)
        self.repo.add_activity(
            self._build_activity(
                event_type="collection_point_created",
                summary=f"Registered collection point {created['name']}",
                entity_type="collection_point",
                entity_id=created["id"],
                is_demo=is_demo,
            )
        )
        return {**created, "available_qty": 0, "reserved_qty": 0, "delivered_qty": 0, "active_listings": 0}

    def update_collection_point(self, cp_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        existing = self.repo.get_collection_point(cp_id)
        if not existing:
            raise NotFoundError(f"Collection point '{cp_id}' not found.")
        updates: dict[str, Any] = {}
        if "name" in payload:
            updates["name"] = require_non_empty_str(payload.get("name"), "name", max_len=120)
        if "address" in payload:
            updates["address"] = require_non_empty_str(payload.get("address"), "address", max_len=240)
        if "contact_name" in payload:
            updates["contact_name"] = optional_str(payload.get("contact_name"), "contact_name", max_len=120)
        if "contact_phone" in payload:
            updates["contact_phone"] = optional_str(payload.get("contact_phone"), "contact_phone", max_len=40)
        if "notes" in payload:
            updates["notes"] = optional_str(payload.get("notes"), "notes", max_len=500)
        if "active" in payload:
            active_val = require_bool(payload.get("active"), "active")
            if not active_val:
                reserved_total = sum(
                    int(item.get("reserved_qty", 0))
                    for item in self.repo.list_inventory_items()
                    if item["collection_point_id"] == cp_id
                )
                if reserved_total > 0:
                    raise ConflictError(
                        f"Cannot deactivate collection point while {reserved_total} units are reserved in active deliveries."
                    )
            updates["active"] = active_val
        if not updates:
            raise ValidationError("No valid fields provided for update.")
        updated = self.repo.update_collection_point(cp_id, updates)
        if "active" in updates and updates["active"] != existing.get("active", True):
            action = "Activated" if updates["active"] else "Deactivated"
            self.repo.add_activity(
                self._build_activity(
                    event_type="collection_point_status",
                    summary=f"{action} collection point {updated['name']}",
                    entity_type="collection_point",
                    entity_id=cp_id,
                    is_demo=bool(updated.get("is_demo", False)),
                )
            )
        return updated

    # ------------------------------------------------------------------
    # Inventory
    # ------------------------------------------------------------------
    def list_inventory(
        self,
        *,
        category: str | None = None,
        collection_point_id: str | None = None,
        include_inactive: bool = True,
    ) -> list[dict[str, Any]]:
        items = self.repo.list_inventory_items()
        results: list[dict[str, Any]] = []
        for item in items:
            if not include_inactive and not item.get("active", True):
                continue
            if category and item.get("category", "").lower() != category.lower():
                continue
            if collection_point_id and item.get("collection_point_id") != collection_point_id:
                continue
            results.append(enrich_inventory(item))
        return results

    def create_inventory_item(self, payload: dict[str, Any]) -> dict[str, Any]:
        cp_id = require_non_empty_str(payload.get("collection_point_id"), "collection_point_id", max_len=64)
        cp = self.repo.get_collection_point(cp_id)
        if not cp:
            raise NotFoundError(f"Collection point '{cp_id}' not found.")
        if not cp.get("active", True):
            raise ConflictError("Cannot add inventory to an inactive collection point.")

        category = require_category(payload.get("category"))
        available_qty = require_int(payload.get("available_qty"), "available_qty", min_value=1)
        item_name = optional_str(payload.get("item_name"), "item_name", max_len=120) or category
        is_demo = require_bool(payload.get("is_demo"), "is_demo", default=bool(cp.get("is_demo", False)))
        now = utc_now_iso()

        record = {
            "id": new_id("inv"),
            "collection_point_id": cp_id,
            "collection_point_name": cp["name"],
            "category": category,
            "item_name": item_name,
            "available_qty": available_qty,
            "reserved_qty": 0,
            "delivered_qty": 0,
            "notes": optional_str(payload.get("notes"), "notes", max_len=500),
            "active": True,
            "is_demo": is_demo,
            "created_at": now,
            "updated_at": now,
        }
        created = self.repo.create_inventory_item(record)
        self.repo.add_activity(
            self._build_activity(
                event_type="inventory_added",
                summary=f"Added {available_qty} {item_name.lower()} at {cp['name']}",
                entity_type="inventory",
                entity_id=created["id"],
                quantity=available_qty,
                category=category,
                is_demo=is_demo,
            )
        )
        return enrich_inventory(created)

    def update_inventory_item(self, item_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        existing = self.repo.find_inventory_item(item_id)
        if not existing:
            raise NotFoundError(f"Inventory item '{item_id}' not found.")
        updates: dict[str, Any] = {}
        if "item_name" in payload:
            updates["item_name"] = require_non_empty_str(payload.get("item_name"), "item_name", max_len=120)
        if "category" in payload:
            updates["category"] = require_category(payload.get("category"))
        if "available_qty" in payload:
            updates["available_qty"] = require_int(payload.get("available_qty"), "available_qty", min_value=0)
        if "notes" in payload:
            updates["notes"] = optional_str(payload.get("notes"), "notes", max_len=500)
        if "active" in payload:
            active_val = require_bool(payload.get("active"), "active")
            if not active_val and int(existing.get("reserved_qty", 0)) > 0:
                raise ConflictError(
                    f"Cannot deactivate listing while {existing['reserved_qty']} units are reserved in active deliveries."
                )
            updates["active"] = active_val
        if not updates:
            raise ValidationError("No valid fields provided for update.")

        updated = self.repo.update_inventory_item(existing["collection_point_id"], item_id, updates)
        if "available_qty" in updates and updates["available_qty"] != existing.get("available_qty"):
            self.repo.add_activity(
                self._build_activity(
                    event_type="inventory_updated",
                    summary=(
                        f"Updated {updated['item_name']} at {updated['collection_point_name']} "
                        f"from {existing['available_qty']} to {updated['available_qty']} available"
                    ),
                    entity_type="inventory",
                    entity_id=item_id,
                    quantity=int(updated["available_qty"]),
                    category=updated["category"],
                    is_demo=bool(updated.get("is_demo", False)),
                )
            )
        elif "active" in updates and updates["active"] != existing.get("active", True):
            action = "Reactivated" if updates["active"] else "Deactivated"
            self.repo.add_activity(
                self._build_activity(
                    event_type="inventory_status",
                    summary=f"{action} {updated['item_name']} listing at {updated['collection_point_name']}",
                    entity_type="inventory",
                    entity_id=item_id,
                    category=updated["category"],
                    is_demo=bool(updated.get("is_demo", False)),
                )
            )
        return enrich_inventory(updated)

    # ------------------------------------------------------------------
    # Shelters
    # ------------------------------------------------------------------
    def list_shelters(self) -> list[dict[str, Any]]:
        shelters = self.repo.list_shelters()
        requests = self.repo.list_requests()
        stats: dict[str, dict[str, int]] = defaultdict(
            lambda: {"request_count": 0, "open_requests": 0, "required_qty": 0, "delivered_qty": 0}
        )
        for req in requests:
            bucket = stats[req["shelter_id"]]
            bucket["request_count"] += 1
            if req.get("status") not in ("Fulfilled", "Closed"):
                bucket["open_requests"] += 1
            bucket["required_qty"] += int(req.get("required_qty", 0))
            bucket["delivered_qty"] += int(req.get("delivered_qty", 0))
        return [{**sh, **stats[sh["id"]]} for sh in shelters]

    def create_shelter(self, payload: dict[str, Any]) -> dict[str, Any]:
        now = utc_now_iso()
        is_demo = require_bool(payload.get("is_demo"), "is_demo", default=False)
        record = {
            "id": new_id("sh"),
            "name": require_non_empty_str(payload.get("name"), "name", max_len=120),
            "address": require_non_empty_str(payload.get("address"), "address", max_len=240),
            "contact_name": optional_str(payload.get("contact_name"), "contact_name", max_len=120),
            "contact_phone": optional_str(payload.get("contact_phone"), "contact_phone", max_len=40),
            "notes": optional_str(payload.get("notes"), "notes", max_len=500),
            "active": True,
            "is_demo": is_demo,
            "created_at": now,
            "updated_at": now,
        }
        created = self.repo.create_shelter(record)
        self.repo.add_activity(
            self._build_activity(
                event_type="shelter_created",
                summary=f"Registered shelter {created['name']}",
                entity_type="shelter",
                entity_id=created["id"],
                is_demo=is_demo,
            )
        )
        return {**created, "request_count": 0, "open_requests": 0, "required_qty": 0, "delivered_qty": 0}

    # ------------------------------------------------------------------
    # Requests
    # ------------------------------------------------------------------
    def list_requests(
        self,
        *,
        status: str | None = None,
        urgency: str | None = None,
        category: str | None = None,
    ) -> list[dict[str, Any]]:
        requests = self.repo.list_requests()
        deliveries = self.repo.list_deliveries()
        pending_map = self._pending_by_request(deliveries)
        results: list[dict[str, Any]] = []
        for req in requests:
            if status and req.get("status", "").lower() != status.lower():
                continue
            if urgency and req.get("urgency", "").lower() != urgency.lower():
                continue
            if category and req.get("category", "").lower() != category.lower():
                continue
            results.append(enrich_request(req, pending_qty=pending_map.get(req["id"], 0)))
        return results

    def create_request(self, payload: dict[str, Any]) -> dict[str, Any]:
        shelter_id = require_non_empty_str(payload.get("shelter_id"), "shelter_id", max_len=64)
        shelter = self.repo.get_shelter(shelter_id)
        if not shelter:
            raise NotFoundError(f"Shelter '{shelter_id}' not found.")

        category = require_category(payload.get("category"))
        required_qty = require_int(payload.get("required_qty"), "required_qty", min_value=1)
        urgency = require_urgency(payload.get("urgency"))
        delivery_location = (
            optional_str(payload.get("delivery_location"), "delivery_location", max_len=240)
            or shelter["address"]
        )
        description = optional_str(payload.get("description"), "description", max_len=500)
        is_demo = require_bool(payload.get("is_demo"), "is_demo", default=bool(shelter.get("is_demo", False)))
        now = utc_now_iso()

        record = {
            "id": new_id("req"),
            "shelter_id": shelter_id,
            "shelter_name": shelter["name"],
            "delivery_location": delivery_location,
            "category": category,
            "required_qty": required_qty,
            "allocated_qty": 0,
            "delivered_qty": 0,
            "urgency": urgency,
            "status": "Open",
            "description": description,
            "is_demo": is_demo,
            "created_at": now,
            "updated_at": now,
        }
        created = self.repo.create_request(record)
        self.repo.add_activity(
            self._build_activity(
                event_type="request_created",
                summary=f"{shelter['name']} requested {required_qty} {category.lower()} ({urgency} urgency)",
                entity_type="request",
                entity_id=created["id"],
                quantity=required_qty,
                category=category,
                is_demo=is_demo,
            )
        )
        return enrich_request(created, pending_qty=0)

    def update_request(self, request_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        existing = self.repo.find_request(request_id)
        if not existing:
            raise NotFoundError(f"Request '{request_id}' not found.")
        updates: dict[str, Any] = {}
        if "urgency" in payload:
            updates["urgency"] = require_urgency(payload.get("urgency"))
        if "description" in payload:
            updates["description"] = optional_str(payload.get("description"), "description", max_len=500)
        if "delivery_location" in payload:
            updates["delivery_location"] = require_non_empty_str(
                payload.get("delivery_location"), "delivery_location", max_len=240
            )
        if "required_qty" in payload:
            new_required = require_int(payload.get("required_qty"), "required_qty", min_value=1)
            min_allowed = int(existing.get("delivered_qty", 0)) + int(existing.get("allocated_qty", 0))
            if new_required < min_allowed:
                raise ConflictError(
                    f"Required quantity cannot be less than {min_allowed} (already delivered or reserved)."
                )
            updates["required_qty"] = new_required
            updates["status"] = compute_request_status(
                new_required,
                int(existing.get("allocated_qty", 0)),
                int(existing.get("delivered_qty", 0)),
                existing.get("status"),
            )
        if "status" in payload and payload["status"] == "Closed":
            if int(existing.get("allocated_qty", 0)) > 0:
                raise ConflictError("Cannot close a request while deliveries are currently in progress.")
            updates["status"] = "Closed"
        if not updates:
            raise ValidationError("No valid fields provided for update.")

        updated = self.repo.update_request(existing["shelter_id"], request_id, updates)
        pending_map = self._pending_by_request(self.repo.list_deliveries())
        return enrich_request(updated, pending_qty=pending_map.get(request_id, 0))

    # ------------------------------------------------------------------
    # Smart Matching
    # ------------------------------------------------------------------
    def get_matches(self, *, include_fully_covered: bool = True) -> dict[str, Any]:
        return compute_matches(
            requests=self.repo.list_requests(),
            inventory_items=self.repo.list_inventory_items(),
            collection_points=self.repo.list_collection_points(),
            deliveries=self.repo.list_deliveries(),
            include_fully_covered=include_fully_covered,
        )

    def create_deliveries_from_match(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        """Create Pending delivery task(s) from a matched request allocation."""
        request_id = require_non_empty_str(payload.get("request_id"), "request_id", max_len=64)
        allocations = payload.get("allocations")
        if allocations is None:
            # Auto-compute using deterministic matcher for this request
            match_result = self.get_matches(include_fully_covered=True)
            target = next((m for m in match_result["matches"] if m["request_id"] == request_id), None)
            if not target:
                raise NotFoundError(f"No outstanding match found for request '{request_id}'.")
            allocations = [
                {"inventory_item_id": a["inventory_item_id"], "quantity": a["proposed_qty"]}
                for a in target["suggested_allocations"]
            ]
        if not isinstance(allocations, list) or not allocations:
            raise ValidationError("At least one allocation is required to create deliveries.")

        created: list[dict[str, Any]] = []
        for alloc in allocations:
            item_id = require_non_empty_str(alloc.get("inventory_item_id"), "inventory_item_id", max_len=64)
            qty = require_int(alloc.get("quantity"), "quantity", min_value=1)
            created.append(
                self.create_delivery(
                    {
                        "request_id": request_id,
                        "inventory_item_id": item_id,
                        "quantity": qty,
                        "notes": optional_str(payload.get("notes"), "notes", max_len=500),
                    }
                )
            )
        return created

    # ------------------------------------------------------------------
    # Volunteers
    # ------------------------------------------------------------------
    def list_volunteers(self) -> list[dict[str, Any]]:
        volunteers = self.repo.list_volunteers()
        deliveries = self.repo.list_deliveries()
        stats: dict[str, dict[str, int]] = defaultdict(
            lambda: {"active_deliveries": 0, "completed_deliveries": 0, "units_delivered": 0}
        )
        for d in deliveries:
            vid = d.get("volunteer_id")
            if not vid:
                continue
            if d["status"] in ("Claimed", "Picked Up"):
                stats[vid]["active_deliveries"] += 1
            elif d["status"] == "Delivered":
                stats[vid]["completed_deliveries"] += 1
                stats[vid]["units_delivered"] += int(d.get("quantity", 0))
        return [{**v, **stats[v["id"]]} for v in volunteers]

    def create_volunteer(self, payload: dict[str, Any]) -> dict[str, Any]:
        now = utc_now_iso()
        is_demo = require_bool(payload.get("is_demo"), "is_demo", default=False)
        record = {
            "id": new_id("vol"),
            "name": require_non_empty_str(payload.get("name"), "name", max_len=120),
            "phone": optional_str(payload.get("phone"), "phone", max_len=40),
            "email": optional_str(payload.get("email"), "email", max_len=160),
            "vehicle_type": optional_str(payload.get("vehicle_type"), "vehicle_type", max_len=60) or "Car",
            "active": True,
            "is_demo": is_demo,
            "created_at": now,
            "updated_at": now,
        }
        created = self.repo.create_volunteer(record)
        self.repo.add_activity(
            self._build_activity(
                event_type="volunteer_registered",
                summary=f"Volunteer {created['name']} joined Warmth Relay",
                entity_type="volunteer",
                entity_id=created["id"],
                is_demo=is_demo,
            )
        )
        return {**created, "active_deliveries": 0, "completed_deliveries": 0, "units_delivered": 0}

    # ------------------------------------------------------------------
    # Deliveries
    # ------------------------------------------------------------------
    def list_deliveries(self, *, status: str | None = None, volunteer_id: str | None = None) -> list[dict[str, Any]]:
        deliveries = self.repo.list_deliveries()
        results: list[dict[str, Any]] = []
        for d in deliveries:
            if status and d.get("status", "").lower() != status.lower():
                continue
            if volunteer_id and d.get("volunteer_id") != volunteer_id:
                continue
            results.append(d)
        return results

    def create_delivery(self, payload: dict[str, Any]) -> dict[str, Any]:
        request_id = require_non_empty_str(payload.get("request_id"), "request_id", max_len=64)
        item_id = require_non_empty_str(payload.get("inventory_item_id"), "inventory_item_id", max_len=64)
        quantity = require_int(payload.get("quantity"), "quantity", min_value=1)

        req = self.repo.find_request(request_id)
        if not req:
            raise NotFoundError(f"Request '{request_id}' not found.")
        if req.get("status") in ("Fulfilled", "Closed"):
            raise ConflictError(f"Request is already '{req['status']}' and cannot accept new deliveries.")

        inv = self.repo.find_inventory_item(item_id)
        if not inv:
            raise NotFoundError(f"Inventory item '{item_id}' not found.")
        if not inv.get("active", True):
            raise ConflictError("Selected inventory listing is inactive.")

        cp = self.repo.get_collection_point(inv["collection_point_id"])
        if not cp or not cp.get("active", True):
            raise ConflictError("Selected collection point is inactive.")

        if inv["category"] != req["category"]:
            raise ValidationError(
                f"Category mismatch: request needs {req['category']}, selected item is {inv['category']}."
            )

        # Ensure quantity does not exceed available stock minus other pending deliveries for this item
        all_deliveries = self.repo.list_deliveries()
        pending_for_item = sum(
            int(d["quantity"])
            for d in all_deliveries
            if d["status"] == "Pending" and d["inventory_item_id"] == item_id
        )
        available_for_planning = max(0, int(inv["available_qty"]) - pending_for_item)
        if quantity > available_for_planning:
            raise InsufficientInventoryError(
                f"Cannot queue {quantity} units: only {available_for_planning} unreserved units remain "
                f"({inv['available_qty']} available, {pending_for_item} queued in pending deliveries)."
            )

        # Ensure quantity does not exceed request's unassigned need
        pending_for_req = sum(
            int(d["quantity"])
            for d in all_deliveries
            if d["status"] == "Pending" and d["request_id"] == request_id
        )
        unassigned_need = max(
            0,
            int(req["required_qty"])
            - int(req.get("delivered_qty", 0))
            - int(req.get("allocated_qty", 0))
            - pending_for_req,
        )
        if quantity > unassigned_need:
            raise ConflictError(
                f"Cannot queue {quantity} units: request only needs {unassigned_need} additional units."
            )

        now = utc_now_iso()
        is_demo = require_bool(
            payload.get("is_demo"),
            "is_demo",
            default=bool(req.get("is_demo", False) or inv.get("is_demo", False)),
        )
        record = {
            "id": new_id("del"),
            "request_id": req["id"],
            "shelter_id": req["shelter_id"],
            "shelter_name": req["shelter_name"],
            "delivery_location": req["delivery_location"],
            "collection_point_id": cp["id"],
            "collection_point_name": cp["name"],
            "collection_point_address": cp["address"],
            "inventory_item_id": inv["id"],
            "category": inv["category"],
            "item_name": inv.get("item_name") or inv["category"],
            "quantity": quantity,
            "status": "Pending",
            "volunteer_id": None,
            "volunteer_name": None,
            "notes": optional_str(payload.get("notes"), "notes", max_len=500),
            "is_demo": is_demo,
            "created_at": now,
            "updated_at": now,
            "claimed_at": None,
            "picked_up_at": None,
            "delivered_at": None,
        }
        activity = self._build_activity(
            event_type="delivery_created",
            summary=(
                f"Created delivery task for {quantity} {record['item_name'].lower()} "
                f"from {cp['name']} to {req['shelter_name']}"
            ),
            entity_type="delivery",
            entity_id=record["id"],
            quantity=quantity,
            category=record["category"],
            is_demo=is_demo,
        )
        return self.repo.create_delivery(record, activity=activity)

    def claim_delivery(self, delivery_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        volunteer_id = require_non_empty_str(payload.get("volunteer_id"), "volunteer_id", max_len=64)
        volunteer = self.repo.get_volunteer(volunteer_id)
        if not volunteer:
            raise NotFoundError(f"Volunteer '{volunteer_id}' not found.")

        delivery = self.repo.get_delivery(delivery_id)
        if not delivery:
            raise NotFoundError(f"Delivery '{delivery_id}' not found.")

        activity = self._build_activity(
            event_type="delivery_claimed",
            summary=(
                f"{volunteer['name']} claimed {delivery['quantity']} {delivery['category'].lower()} "
                f"({delivery['collection_point_name']} to {delivery['shelter_name']})"
            ),
            entity_type="delivery",
            entity_id=delivery_id,
            quantity=int(delivery["quantity"]),
            category=delivery["category"],
            is_demo=bool(delivery.get("is_demo", False)),
        )
        return self.repo.claim_delivery_tx(
            delivery_id=delivery_id,
            volunteer_id=volunteer_id,
            volunteer_name=volunteer["name"],
            activity=activity,
        )

    def pickup_delivery(self, delivery_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        volunteer_id = optional_str(payload.get("volunteer_id"), "volunteer_id", max_len=64) or None
        delivery = self.repo.get_delivery(delivery_id)
        if not delivery:
            raise NotFoundError(f"Delivery '{delivery_id}' not found.")

        actor = delivery.get("volunteer_name") or "Volunteer"
        activity = self._build_activity(
            event_type="delivery_picked_up",
            summary=(
                f"{actor} picked up {delivery['quantity']} {delivery['category'].lower()} "
                f"from {delivery['collection_point_name']}"
            ),
            entity_type="delivery",
            entity_id=delivery_id,
            quantity=int(delivery["quantity"]),
            category=delivery["category"],
            is_demo=bool(delivery.get("is_demo", False)),
        )
        return self.repo.pickup_delivery_tx(
            delivery_id=delivery_id,
            volunteer_id=volunteer_id,
            activity=activity,
        )

    def confirm_delivery(self, delivery_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        volunteer_id = optional_str(payload.get("volunteer_id"), "volunteer_id", max_len=64) or None
        delivery = self.repo.get_delivery(delivery_id)
        if not delivery:
            raise NotFoundError(f"Delivery '{delivery_id}' not found.")

        actor = delivery.get("volunteer_name") or "Volunteer"
        activity = self._build_activity(
            event_type="delivery_confirmed",
            summary=(
                f"{actor} delivered {delivery['quantity']} {delivery['category'].lower()} "
                f"to {delivery['shelter_name']}"
            ),
            entity_type="delivery",
            entity_id=delivery_id,
            quantity=int(delivery["quantity"]),
            category=delivery["category"],
            is_demo=bool(delivery.get("is_demo", False)),
        )
        return self.repo.confirm_delivery_tx(
            delivery_id=delivery_id,
            volunteer_id=volunteer_id,
            activity=activity,
        )

    def cancel_delivery(self, delivery_id: str) -> dict[str, Any]:
        delivery = self.repo.get_delivery(delivery_id)
        if not delivery:
            raise NotFoundError(f"Delivery '{delivery_id}' not found.")
        activity = self._build_activity(
            event_type="delivery_cancelled",
            summary=(
                f"Cancelled delivery of {delivery['quantity']} {delivery['category'].lower()} "
                f"to {delivery['shelter_name']}"
            ),
            entity_type="delivery",
            entity_id=delivery_id,
            quantity=int(delivery["quantity"]),
            category=delivery["category"],
            is_demo=bool(delivery.get("is_demo", False)),
        )
        return self.repo.cancel_delivery_tx(delivery_id=delivery_id, activity=activity)

    # ------------------------------------------------------------------
    # Dashboard & Impact Statistics
    # ------------------------------------------------------------------
    def get_dashboard(self) -> dict[str, Any]:
        collection_points = self.repo.list_collection_points()
        inventory = self.repo.list_inventory_items()
        shelters = self.repo.list_shelters()
        requests = self.repo.list_requests()
        deliveries = self.repo.list_deliveries()
        volunteers = self.repo.list_volunteers()
        activity = self.repo.list_activity(limit=12)

        active_inv = [i for i in inventory if i.get("active", True)]
        total_available = sum(int(i.get("available_qty", 0)) for i in active_inv)
        total_reserved = sum(int(i.get("reserved_qty", 0)) for i in active_inv)
        total_delivered_inv = sum(int(i.get("delivered_qty", 0)) for i in active_inv)

        open_requests = [
            r for r in requests if r.get("status") not in ("Fulfilled", "Closed")
        ]
        urgent_requests = [
            enrich_request(r, pending_qty=self._pending_by_request(deliveries).get(r["id"], 0))
            for r in open_requests
            if r.get("urgency") == "High"
        ][:5]

        pending_deliveries = sum(1 for d in deliveries if d.get("status") == "Pending")
        active_deliveries = sum(1 for d in deliveries if d.get("status") in ("Claimed", "Picked Up"))
        completed_deliveries = sum(1 for d in deliveries if d.get("status") == "Delivered")
        total_units_delivered = sum(
            int(d.get("quantity", 0)) for d in deliveries if d.get("status") == "Delivered"
        )

        match_report = compute_matches(
            requests=requests,
            inventory_items=inventory,
            collection_points=collection_points,
            deliveries=deliveries,
            include_fully_covered=False,
        )

        has_demo_data = any(
            x.get("is_demo")
            for x in (*collection_points, *inventory, *shelters, *requests, *deliveries, *volunteers)
        )

        return {
            "metrics": {
                "total_available_supplies": total_available,
                "total_reserved_supplies": total_reserved,
                "total_delivered_inventory": total_delivered_inv,
                "outstanding_requests": len(open_requests),
                "high_urgency_requests": sum(1 for r in open_requests if r.get("urgency") == "High"),
                "pending_deliveries": pending_deliveries,
                "active_deliveries": active_deliveries,
                "completed_deliveries": completed_deliveries,
                "total_supplies_delivered": total_units_delivered,
                "active_collection_points": sum(1 for cp in collection_points if cp.get("active", True)),
                "registered_shelters": len(shelters),
                "active_volunteers": sum(1 for v in volunteers if v.get("active", True)),
            },
            "urgent_requests": urgent_requests,
            "suggested_matches": match_report["matches"][:4],
            "matching_summary": match_report["summary"],
            "recent_activity": activity,
            "has_demo_data": has_demo_data,
        }

    def get_impact(self) -> dict[str, Any]:
        collection_points = self.repo.list_collection_points()
        inventory = self.repo.list_inventory_items()
        shelters = self.repo.list_shelters()
        requests = self.repo.list_requests()
        deliveries = self.repo.list_deliveries()
        volunteers = self.repo.list_volunteers()

        by_category: dict[str, dict[str, int]] = {
            cat: {
                "available_qty": 0,
                "reserved_qty": 0,
                "delivered_qty": 0,
                "requested_qty": 0,
                "outstanding_qty": 0,
            }
            for cat in CATEGORIES
        }
        for item in inventory:
            if not item.get("active", True):
                continue
            bucket = by_category.setdefault(
                item["category"],
                {"available_qty": 0, "reserved_qty": 0, "delivered_qty": 0, "requested_qty": 0, "outstanding_qty": 0},
            )
            bucket["available_qty"] += int(item.get("available_qty", 0))
            bucket["reserved_qty"] += int(item.get("reserved_qty", 0))
            bucket["delivered_qty"] += int(item.get("delivered_qty", 0))

        for req in requests:
            if req.get("status") == "Closed":
                continue
            bucket = by_category.setdefault(
                req["category"],
                {"available_qty": 0, "reserved_qty": 0, "delivered_qty": 0, "requested_qty": 0, "outstanding_qty": 0},
            )
            bucket["requested_qty"] += int(req.get("required_qty", 0))
            bucket["outstanding_qty"] += max(0, int(req.get("required_qty", 0)) - int(req.get("delivered_qty", 0)))

        category_rows = [{"category": cat, **vals} for cat, vals in by_category.items()]

        demo_delivered = sum(
            int(d.get("quantity", 0))
            for d in deliveries
            if d.get("status") == "Delivered" and d.get("is_demo")
        )
        live_delivered = sum(
            int(d.get("quantity", 0))
            for d in deliveries
            if d.get("status") == "Delivered" and not d.get("is_demo")
        )
        total_requested = sum(int(r.get("required_qty", 0)) for r in requests if r.get("status") != "Closed")
        total_fulfilled = sum(int(r.get("delivered_qty", 0)) for r in requests if r.get("status") != "Closed")
        overall_fulfilment_pct = (
            round(min(100.0, (total_fulfilled / total_requested) * 100.0), 1)
            if total_requested > 0
            else 0.0
        )

        # Shelter breakdown
        shelter_breakdown = []
        for sh in shelters:
            sh_reqs = [r for r in requests if r["shelter_id"] == sh["id"] and r.get("status") != "Closed"]
            req_units = sum(int(r.get("required_qty", 0)) for r in sh_reqs)
            del_units = sum(int(r.get("delivered_qty", 0)) for r in sh_reqs)
            res_units = sum(int(r.get("allocated_qty", 0)) for r in sh_reqs)
            shelter_breakdown.append(
                {
                    "shelter_id": sh["id"],
                    "shelter_name": sh["name"],
                    "required_qty": req_units,
                    "reserved_qty": res_units,
                    "delivered_qty": del_units,
                    "fulfilment_pct": round((del_units / req_units) * 100.0, 1) if req_units > 0 else 0.0,
                    "is_demo": bool(sh.get("is_demo", False)),
                }
            )

        # Volunteer leaderboard
        vol_stats: dict[str, dict[str, Any]] = {
            v["id"]: {
                "volunteer_id": v["id"],
                "name": v["name"],
                "vehicle_type": v.get("vehicle_type", ""),
                "completed_deliveries": 0,
                "active_deliveries": 0,
                "units_delivered": 0,
                "is_demo": bool(v.get("is_demo", False)),
            }
            for v in volunteers
        }
        for d in deliveries:
            vid = d.get("volunteer_id")
            if not vid or vid not in vol_stats:
                continue
            if d["status"] == "Delivered":
                vol_stats[vid]["completed_deliveries"] += 1
                vol_stats[vid]["units_delivered"] += int(d.get("quantity", 0))
            elif d["status"] in ("Claimed", "Picked Up"):
                vol_stats[vid]["active_deliveries"] += 1
        volunteer_rows = sorted(
            vol_stats.values(),
            key=lambda row: (-row["units_delivered"], -row["completed_deliveries"], row["name"].lower()),
        )

        # Collection point breakdown
        cp_rows = []
        for cp in collection_points:
            cp_inv = [i for i in inventory if i["collection_point_id"] == cp["id"]]
            cp_rows.append(
                {
                    "collection_point_id": cp["id"],
                    "collection_point_name": cp["name"],
                    "available_qty": sum(int(i.get("available_qty", 0)) for i in cp_inv if i.get("active", True)),
                    "reserved_qty": sum(int(i.get("reserved_qty", 0)) for i in cp_inv),
                    "delivered_qty": sum(int(i.get("delivered_qty", 0)) for i in cp_inv),
                    "active": bool(cp.get("active", True)),
                    "is_demo": bool(cp.get("is_demo", False)),
                }
            )

        return {
            "summary": {
                "total_requested_units": total_requested,
                "total_delivered_units": total_fulfilled,
                "live_delivered_units": live_delivered,
                "demo_delivered_units": demo_delivered,
                "overall_fulfilment_pct": overall_fulfilment_pct,
                "fulfilled_requests": sum(1 for r in requests if r.get("status") == "Fulfilled"),
                "total_requests": sum(1 for r in requests if r.get("status") != "Closed"),
                "completed_deliveries": sum(1 for d in deliveries if d.get("status") == "Delivered"),
                "active_deliveries": sum(1 for d in deliveries if d.get("status") in ("Claimed", "Picked Up")),
                "pending_deliveries": sum(1 for d in deliveries if d.get("status") == "Pending"),
                "total_available_units": sum(c["available_qty"] for c in category_rows),
                "total_reserved_units": sum(c["reserved_qty"] for c in category_rows),
            },
            "by_category": category_rows,
            "by_shelter": shelter_breakdown,
            "by_collection_point": cp_rows,
            "by_volunteer": volunteer_rows,
        }
