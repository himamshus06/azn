"""Local SQLite-backed repository for development without AWS credentials.

Mirrors the exact single-table key structure (PK/SK/GSI1PK) and enforces the
same atomic conditional-write semantics via SQLite BEGIN IMMEDIATE transactions
and a process-level threading lock, so concurrent requests cannot double-claim
deliveries, double-reserve stock, or cause negative inventory.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

from .errors import ConflictError, InsufficientInventoryError, NotFoundError
from .models import URGENCY_RANK, compute_request_status, utc_now_iso


class LocalRepository:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS items (
                    pk TEXT NOT NULL,
                    sk TEXT NOT NULL,
                    gsi1_pk TEXT NOT NULL,
                    gsi1_sk TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    data TEXT NOT NULL,
                    PRIMARY KEY (pk, sk)
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_items_gsi1 ON items (gsi1_pk, gsi1_sk)"
            )

    def _get(self, pk: str, sk: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT data FROM items WHERE pk = ? AND sk = ?", (pk, sk)
        ).fetchone()
        return json.loads(row["data"]) if row else None

    def _put(
        self,
        pk: str,
        sk: str,
        gsi1_pk: str,
        gsi1_sk: str,
        entity_type: str,
        data: dict[str, Any],
        *,
        fail_if_exists: bool = False,
    ) -> None:
        payload = json.dumps(data)
        if fail_if_exists:
            try:
                self._conn.execute(
                    "INSERT INTO items (pk, sk, gsi1_pk, gsi1_sk, entity_type, data) VALUES (?, ?, ?, ?, ?, ?)",
                    (pk, sk, gsi1_pk, gsi1_sk, entity_type, payload),
                )
            except sqlite3.IntegrityError as exc:
                raise ConflictError("Record already exists.") from exc
        else:
            self._conn.execute(
                "INSERT OR REPLACE INTO items (pk, sk, gsi1_pk, gsi1_sk, entity_type, data) VALUES (?, ?, ?, ?, ?, ?)",
                (pk, sk, gsi1_pk, gsi1_sk, entity_type, payload),
            )

    def _query_gsi1(self, gsi1_pk: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT data FROM items WHERE gsi1_pk = ? ORDER BY gsi1_sk ASC",
                (gsi1_pk,),
            ).fetchall()
            return [json.loads(r["data"]) for r in rows]

    def _begin(self) -> None:
        self._conn.execute("BEGIN IMMEDIATE")

    def _commit(self) -> None:
        self._conn.execute("COMMIT")

    def _rollback(self) -> None:
        self._conn.execute("ROLLBACK")

    def _insert_activity(self, activity: dict[str, Any]) -> None:
        self._put(
            "ACT#GLOBAL",
            f"{activity['created_at']}#{activity['id']}",
            "ENTITY#ACT",
            f"{activity['created_at']}#{activity['id']}",
            "activity",
            activity,
        )

    # --- Collection Points ---
    def create_collection_point(self, record: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._put(
                f"CP#{record['id']}",
                "META",
                "ENTITY#CP",
                record["id"],
                "collection_point",
                record,
                fail_if_exists=True,
            )
            return dict(record)

    def get_collection_point(self, cp_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._get(f"CP#{cp_id}", "META")

    def list_collection_points(self) -> list[dict[str, Any]]:
        rows = self._query_gsi1("ENTITY#CP")
        rows.sort(key=lambda r: (r.get("name", "").lower(), r["id"]))
        return rows

    def update_collection_point(self, cp_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._begin()
            try:
                existing = self._get(f"CP#{cp_id}", "META")
                if not existing:
                    raise NotFoundError(f"Collection point '{cp_id}' not found.")
                merged = {**existing, **updates, "updated_at": utc_now_iso()}
                self._put(f"CP#{cp_id}", "META", "ENTITY#CP", cp_id, "collection_point", merged)
                self._commit()
                return merged
            except Exception:
                self._rollback()
                raise

    # --- Inventory ---
    def create_inventory_item(self, record: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._put(
                f"CP#{record['collection_point_id']}",
                f"INV#{record['id']}",
                "ENTITY#INV",
                f"{record['category']}#{record['id']}",
                "inventory",
                record,
                fail_if_exists=True,
            )
            return dict(record)

    def get_inventory_item(self, cp_id: str, item_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._get(f"CP#{cp_id}", f"INV#{item_id}")

    def find_inventory_item(self, item_id: str) -> dict[str, Any] | None:
        for row in self.list_inventory_items():
            if row["id"] == item_id:
                return row
        return None

    def list_inventory_items(self) -> list[dict[str, Any]]:
        rows = self._query_gsi1("ENTITY#INV")
        rows.sort(key=lambda r: (r.get("category", ""), r.get("collection_point_name", "").lower(), r["id"]))
        return rows

    def update_inventory_item(self, cp_id: str, item_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._begin()
            try:
                existing = self._get(f"CP#{cp_id}", f"INV#{item_id}")
                if not existing:
                    raise NotFoundError(f"Inventory item '{item_id}' not found.")
                merged = {**existing, **updates, "updated_at": utc_now_iso()}
                if int(merged.get("available_qty", 0)) < 0:
                    raise ConflictError("Available quantity cannot be negative.")
                self._put(
                    f"CP#{cp_id}",
                    f"INV#{item_id}",
                    "ENTITY#INV",
                    f"{merged['category']}#{item_id}",
                    "inventory",
                    merged,
                )
                self._commit()
                return merged
            except Exception:
                self._rollback()
                raise

    # --- Shelters ---
    def create_shelter(self, record: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._put(
                f"SH#{record['id']}",
                "META",
                "ENTITY#SH",
                record["id"],
                "shelter",
                record,
                fail_if_exists=True,
            )
            return dict(record)

    def get_shelter(self, shelter_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._get(f"SH#{shelter_id}", "META")

    def list_shelters(self) -> list[dict[str, Any]]:
        rows = self._query_gsi1("ENTITY#SH")
        rows.sort(key=lambda r: (r.get("name", "").lower(), r["id"]))
        return rows

    # --- Requests ---
    def create_request(self, record: dict[str, Any]) -> dict[str, Any]:
        rank = URGENCY_RANK.get(record["urgency"], 2)
        with self._lock:
            self._put(
                f"SH#{record['shelter_id']}",
                f"REQ#{record['id']}",
                "ENTITY#REQ",
                f"{rank}#{record['created_at']}#{record['id']}",
                "request",
                record,
                fail_if_exists=True,
            )
            return dict(record)

    def get_request(self, shelter_id: str, request_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._get(f"SH#{shelter_id}", f"REQ#{request_id}")

    def find_request(self, request_id: str) -> dict[str, Any] | None:
        for row in self.list_requests():
            if row["id"] == request_id:
                return row
        return None

    def list_requests(self) -> list[dict[str, Any]]:
        rows = self._query_gsi1("ENTITY#REQ")
        rows.sort(
            key=lambda r: (
                URGENCY_RANK.get(r.get("urgency", "Low"), 99),
                r.get("created_at", ""),
                r["id"],
            )
        )
        return rows

    def update_request(self, shelter_id: str, request_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._begin()
            try:
                existing = self._get(f"SH#{shelter_id}", f"REQ#{request_id}")
                if not existing:
                    raise NotFoundError(f"Request '{request_id}' not found.")
                merged = {**existing, **updates, "updated_at": utc_now_iso()}
                rank = URGENCY_RANK.get(merged.get("urgency", "Low"), 2)
                self._put(
                    f"SH#{shelter_id}",
                    f"REQ#{request_id}",
                    "ENTITY#REQ",
                    f"{rank}#{merged['created_at']}#{request_id}",
                    "request",
                    merged,
                )
                self._commit()
                return merged
            except Exception:
                self._rollback()
                raise

    # --- Volunteers ---
    def create_volunteer(self, record: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._put(
                f"VOL#{record['id']}",
                "META",
                "ENTITY#VOL",
                record["id"],
                "volunteer",
                record,
                fail_if_exists=True,
            )
            return dict(record)

    def get_volunteer(self, volunteer_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._get(f"VOL#{volunteer_id}", "META")

    def list_volunteers(self) -> list[dict[str, Any]]:
        rows = self._query_gsi1("ENTITY#VOL")
        rows.sort(key=lambda r: (r.get("name", "").lower(), r["id"]))
        return rows

    # --- Deliveries (atomic conditional transactions) ---
    def create_delivery(self, record: dict[str, Any], activity: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            self._begin()
            try:
                self._put(
                    f"DEL#{record['id']}",
                    "META",
                    "ENTITY#DEL",
                    f"{record['status']}#{record['created_at']}#{record['id']}",
                    "delivery",
                    record,
                    fail_if_exists=True,
                )
                if activity:
                    self._insert_activity(activity)
                self._commit()
                return dict(record)
            except Exception:
                self._rollback()
                raise

    def get_delivery(self, delivery_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._get(f"DEL#{delivery_id}", "META")

    def list_deliveries(self) -> list[dict[str, Any]]:
        rows = self._query_gsi1("ENTITY#DEL")
        rows.sort(key=lambda r: (r.get("created_at", ""), r["id"]), reverse=True)
        return rows

    def claim_delivery_tx(
        self,
        *,
        delivery_id: str,
        volunteer_id: str,
        volunteer_name: str,
        activity: dict[str, Any],
    ) -> dict[str, Any]:
        with self._lock:
            self._begin()
            try:
                delivery = self._get(f"DEL#{delivery_id}", "META")
                if not delivery:
                    raise NotFoundError(f"Delivery '{delivery_id}' not found.")
                if delivery["status"] != "Pending":
                    raise ConflictError(
                        f"Delivery has already been claimed (current status: '{delivery['status']}')."
                    )

                inv = self._get(
                    f"CP#{delivery['collection_point_id']}",
                    f"INV#{delivery['inventory_item_id']}",
                )
                if not inv:
                    raise NotFoundError(f"Inventory item '{delivery['inventory_item_id']}' not found.")
                qty = int(delivery["quantity"])
                if not inv.get("active", True):
                    raise ConflictError("Inventory listing is inactive and cannot be reserved.")
                if int(inv["available_qty"]) < qty:
                    raise InsufficientInventoryError(
                        f"Insufficient available inventory: {inv['available_qty']} available, {qty} required."
                    )

                req = self._get(f"SH#{delivery['shelter_id']}", f"REQ#{delivery['request_id']}")
                if not req:
                    raise NotFoundError(f"Request '{delivery['request_id']}' not found.")
                new_allocated = int(req.get("allocated_qty", 0)) + qty
                if new_allocated + int(req.get("delivered_qty", 0)) > int(req["required_qty"]):
                    raise ConflictError(
                        "Request cannot accept this allocation because it would exceed required quantity."
                    )

                now = utc_now_iso()
                updated_delivery = {
                    **delivery,
                    "status": "Claimed",
                    "volunteer_id": volunteer_id,
                    "volunteer_name": volunteer_name,
                    "claimed_at": now,
                    "updated_at": now,
                }
                updated_inv = {
                    **inv,
                    "available_qty": int(inv["available_qty"]) - qty,
                    "reserved_qty": int(inv.get("reserved_qty", 0)) + qty,
                    "updated_at": now,
                }
                updated_req = {
                    **req,
                    "allocated_qty": new_allocated,
                    "status": compute_request_status(
                        int(req["required_qty"]),
                        new_allocated,
                        int(req.get("delivered_qty", 0)),
                        req.get("status"),
                    ),
                    "updated_at": now,
                }

                self._put(
                    f"DEL#{delivery_id}",
                    "META",
                    "ENTITY#DEL",
                    f"Claimed#{delivery['created_at']}#{delivery_id}",
                    "delivery",
                    updated_delivery,
                )
                self._put(
                    f"CP#{delivery['collection_point_id']}",
                    f"INV#{delivery['inventory_item_id']}",
                    "ENTITY#INV",
                    f"{inv['category']}#{inv['id']}",
                    "inventory",
                    updated_inv,
                )
                rank = URGENCY_RANK.get(req.get("urgency", "Low"), 2)
                self._put(
                    f"SH#{delivery['shelter_id']}",
                    f"REQ#{delivery['request_id']}",
                    "ENTITY#REQ",
                    f"{rank}#{req['created_at']}#{req['id']}",
                    "request",
                    updated_req,
                )
                self._insert_activity(activity)
                self._commit()
                return updated_delivery
            except Exception:
                self._rollback()
                raise

    def pickup_delivery_tx(
        self,
        *,
        delivery_id: str,
        volunteer_id: str | None,
        activity: dict[str, Any],
    ) -> dict[str, Any]:
        with self._lock:
            self._begin()
            try:
                delivery = self._get(f"DEL#{delivery_id}", "META")
                if not delivery:
                    raise NotFoundError(f"Delivery '{delivery_id}' not found.")
                if delivery["status"] != "Claimed":
                    raise ConflictError(
                        f"Only claimed deliveries can be marked picked up (current: '{delivery['status']}')."
                    )
                if volunteer_id and delivery.get("volunteer_id") != volunteer_id:
                    raise ConflictError("Only the assigned volunteer can mark this delivery as picked up.")
                now = utc_now_iso()
                updated_delivery = {
                    **delivery,
                    "status": "Picked Up",
                    "picked_up_at": now,
                    "updated_at": now,
                }
                self._put(
                    f"DEL#{delivery_id}",
                    "META",
                    "ENTITY#DEL",
                    f"Picked Up#{delivery['created_at']}#{delivery_id}",
                    "delivery",
                    updated_delivery,
                )
                self._insert_activity(activity)
                self._commit()
                return updated_delivery
            except Exception:
                self._rollback()
                raise

    def confirm_delivery_tx(
        self,
        *,
        delivery_id: str,
        volunteer_id: str | None,
        activity: dict[str, Any],
    ) -> dict[str, Any]:
        with self._lock:
            self._begin()
            try:
                delivery = self._get(f"DEL#{delivery_id}", "META")
                if not delivery:
                    raise NotFoundError(f"Delivery '{delivery_id}' not found.")
                if delivery["status"] != "Picked Up":
                    raise ConflictError(
                        f"Only picked up deliveries can be confirmed as delivered (current: '{delivery['status']}')."
                    )
                if volunteer_id and delivery.get("volunteer_id") != volunteer_id:
                    raise ConflictError("Only the assigned volunteer can confirm this delivery.")

                inv = self._get(
                    f"CP#{delivery['collection_point_id']}",
                    f"INV#{delivery['inventory_item_id']}",
                )
                req = self._get(f"SH#{delivery['shelter_id']}", f"REQ#{delivery['request_id']}")
                if not inv or not req:
                    raise NotFoundError("Linked inventory or request record was not found.")

                qty = int(delivery["quantity"])
                if int(inv.get("reserved_qty", 0)) < qty:
                    raise ConflictError("Reserved inventory is insufficient to confirm delivery.")
                if int(req.get("allocated_qty", 0)) < qty:
                    raise ConflictError("Request allocated quantity is insufficient to confirm delivery.")

                now = utc_now_iso()
                updated_delivery = {
                    **delivery,
                    "status": "Delivered",
                    "delivered_at": now,
                    "updated_at": now,
                }
                updated_inv = {
                    **inv,
                    "reserved_qty": int(inv["reserved_qty"]) - qty,
                    "delivered_qty": int(inv.get("delivered_qty", 0)) + qty,
                    "updated_at": now,
                }
                new_allocated = int(req["allocated_qty"]) - qty
                new_delivered = int(req.get("delivered_qty", 0)) + qty
                updated_req = {
                    **req,
                    "allocated_qty": new_allocated,
                    "delivered_qty": new_delivered,
                    "status": compute_request_status(
                        int(req["required_qty"]), new_allocated, new_delivered, req.get("status")
                    ),
                    "updated_at": now,
                }

                self._put(
                    f"DEL#{delivery_id}",
                    "META",
                    "ENTITY#DEL",
                    f"Delivered#{delivery['created_at']}#{delivery_id}",
                    "delivery",
                    updated_delivery,
                )
                self._put(
                    f"CP#{delivery['collection_point_id']}",
                    f"INV#{delivery['inventory_item_id']}",
                    "ENTITY#INV",
                    f"{inv['category']}#{inv['id']}",
                    "inventory",
                    updated_inv,
                )
                rank = URGENCY_RANK.get(req.get("urgency", "Low"), 2)
                self._put(
                    f"SH#{delivery['shelter_id']}",
                    f"REQ#{delivery['request_id']}",
                    "ENTITY#REQ",
                    f"{rank}#{req['created_at']}#{req['id']}",
                    "request",
                    updated_req,
                )
                self._insert_activity(activity)
                self._commit()
                return updated_delivery
            except Exception:
                self._rollback()
                raise

    def cancel_delivery_tx(
        self,
        *,
        delivery_id: str,
        activity: dict[str, Any],
    ) -> dict[str, Any]:
        with self._lock:
            self._begin()
            try:
                delivery = self._get(f"DEL#{delivery_id}", "META")
                if not delivery:
                    raise NotFoundError(f"Delivery '{delivery_id}' not found.")
                status = delivery["status"]
                if status not in ("Pending", "Claimed"):
                    raise ConflictError(f"Cannot cancel a delivery with status '{status}'.")

                now = utc_now_iso()
                updated_delivery = {**delivery, "status": "Cancelled", "updated_at": now}
                self._put(
                    f"DEL#{delivery_id}",
                    "META",
                    "ENTITY#DEL",
                    f"Cancelled#{delivery['created_at']}#{delivery_id}",
                    "delivery",
                    updated_delivery,
                )

                if status == "Claimed":
                    qty = int(delivery["quantity"])
                    inv = self._get(
                        f"CP#{delivery['collection_point_id']}",
                        f"INV#{delivery['inventory_item_id']}",
                    )
                    req = self._get(f"SH#{delivery['shelter_id']}", f"REQ#{delivery['request_id']}")
                    if not inv or not req:
                        raise NotFoundError("Linked inventory or request record was not found.")
                    if int(inv.get("reserved_qty", 0)) < qty or int(req.get("allocated_qty", 0)) < qty:
                        raise ConflictError("Reserved stock or allocation mismatch prevents cancellation.")
                    updated_inv = {
                        **inv,
                        "available_qty": int(inv["available_qty"]) + qty,
                        "reserved_qty": int(inv["reserved_qty"]) - qty,
                        "updated_at": now,
                    }
                    new_allocated = int(req["allocated_qty"]) - qty
                    updated_req = {
                        **req,
                        "allocated_qty": new_allocated,
                        "status": compute_request_status(
                            int(req["required_qty"]),
                            new_allocated,
                            int(req.get("delivered_qty", 0)),
                            req.get("status"),
                        ),
                        "updated_at": now,
                    }
                    self._put(
                        f"CP#{delivery['collection_point_id']}",
                        f"INV#{delivery['inventory_item_id']}",
                        "ENTITY#INV",
                        f"{inv['category']}#{inv['id']}",
                        "inventory",
                        updated_inv,
                    )
                    rank = URGENCY_RANK.get(req.get("urgency", "Low"), 2)
                    self._put(
                        f"SH#{delivery['shelter_id']}",
                        f"REQ#{delivery['request_id']}",
                        "ENTITY#REQ",
                        f"{rank}#{req['created_at']}#{req['id']}",
                        "request",
                        updated_req,
                    )

                self._insert_activity(activity)
                self._commit()
                return updated_delivery
            except Exception:
                self._rollback()
                raise

    # --- Activity ---
    def add_activity(self, record: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._insert_activity(record)
            return dict(record)

    def list_activity(self, limit: int = 25) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT data FROM items WHERE pk = ? ORDER BY sk DESC LIMIT ?",
                ("ACT#GLOBAL", limit),
            ).fetchall()
            return [json.loads(r["data"]) for r in rows]

    def clear_demo_data(self) -> int:
        with self._lock:
            rows = self._conn.execute("SELECT pk, sk, data FROM items").fetchall()
            deleted = 0
            self._begin()
            try:
                for row in rows:
                    data = json.loads(row["data"])
                    if data.get("is_demo"):
                        self._conn.execute("DELETE FROM items WHERE pk = ? AND sk = ?", (row["pk"], row["sk"]))
                        deleted += 1
                self._commit()
            except Exception:
                self._rollback()
                raise
            return deleted
