"""Repository protocol and real Amazon DynamoDB single-table implementation.

All multi-entity state transitions (claim delivery, pick up, confirm delivery,
cancel delivery) use DynamoDB TransactWriteItems with ConditionExpressions so
concurrent requests cannot double-claim deliveries, double-reserve stock, or
drive inventory negative.
"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any, Protocol

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from .errors import ConflictError, InsufficientInventoryError, NotFoundError
from .models import compute_request_status, utc_now_iso

logger = logging.getLogger(__name__)


def _to_ddb(value: Any) -> Any:
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _to_ddb(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_to_ddb(v) for v in value]
    return value


def _from_ddb(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    if isinstance(value, dict):
        return {k: _from_ddb(v) for k, v in value.items() if k not in ("PK", "SK", "GSI1PK", "GSI1SK", "entity_type")}
    if isinstance(value, list):
        return [_from_ddb(v) for v in value]
    return value


class WarmthRelayRepository(Protocol):
    # Collection points
    def create_collection_point(self, record: dict[str, Any]) -> dict[str, Any]: ...
    def get_collection_point(self, cp_id: str) -> dict[str, Any] | None: ...
    def list_collection_points(self) -> list[dict[str, Any]]: ...
    def update_collection_point(self, cp_id: str, updates: dict[str, Any]) -> dict[str, Any]: ...

    # Inventory
    def create_inventory_item(self, record: dict[str, Any]) -> dict[str, Any]: ...
    def get_inventory_item(self, cp_id: str, item_id: str) -> dict[str, Any] | None: ...
    def find_inventory_item(self, item_id: str) -> dict[str, Any] | None: ...
    def list_inventory_items(self) -> list[dict[str, Any]]: ...
    def update_inventory_item(self, cp_id: str, item_id: str, updates: dict[str, Any]) -> dict[str, Any]: ...

    # Shelters
    def create_shelter(self, record: dict[str, Any]) -> dict[str, Any]: ...
    def get_shelter(self, shelter_id: str) -> dict[str, Any] | None: ...
    def list_shelters(self) -> list[dict[str, Any]]: ...

    # Requests
    def create_request(self, record: dict[str, Any]) -> dict[str, Any]: ...
    def get_request(self, shelter_id: str, request_id: str) -> dict[str, Any] | None: ...
    def find_request(self, request_id: str) -> dict[str, Any] | None: ...
    def list_requests(self) -> list[dict[str, Any]]: ...
    def update_request(self, shelter_id: str, request_id: str, updates: dict[str, Any]) -> dict[str, Any]: ...

    # Volunteers
    def create_volunteer(self, record: dict[str, Any]) -> dict[str, Any]: ...
    def get_volunteer(self, volunteer_id: str) -> dict[str, Any] | None: ...
    def list_volunteers(self) -> list[dict[str, Any]]: ...

    # Deliveries (atomic transitions!)
    def create_delivery(self, record: dict[str, Any], activity: dict[str, Any] | None = None) -> dict[str, Any]: ...
    def get_delivery(self, delivery_id: str) -> dict[str, Any] | None: ...
    def list_deliveries(self) -> list[dict[str, Any]]: ...
    def claim_delivery_tx(
        self,
        *,
        delivery_id: str,
        volunteer_id: str,
        volunteer_name: str,
        activity: dict[str, Any],
    ) -> dict[str, Any]: ...
    def pickup_delivery_tx(
        self,
        *,
        delivery_id: str,
        volunteer_id: str | None,
        activity: dict[str, Any],
    ) -> dict[str, Any]: ...
    def confirm_delivery_tx(
        self,
        *,
        delivery_id: str,
        volunteer_id: str | None,
        activity: dict[str, Any],
    ) -> dict[str, Any]: ...
    def cancel_delivery_tx(
        self,
        *,
        delivery_id: str,
        activity: dict[str, Any],
    ) -> dict[str, Any]: ...

    # Activity
    def add_activity(self, record: dict[str, Any]) -> dict[str, Any]: ...
    def list_activity(self, limit: int = 25) -> list[dict[str, Any]]: ...

    # Utility for seeding/reset
    def clear_demo_data(self) -> int: ...


class DynamoDBRepository:
    """Single-table DynamoDB repository using TransactWriteItems for consistency."""

    def __init__(
        self,
        *,
        table_name: str,
        region_name: str = "us-east-1",
        endpoint_url: str | None = None,
        resource: Any = None,
        client: Any = None,
    ) -> None:
        self.table_name = table_name
        kwargs: dict[str, Any] = {"region_name": region_name}
        if endpoint_url:
            kwargs["endpoint_url"] = endpoint_url
        self._resource = resource or boto3.resource("dynamodb", **kwargs)
        self._client = client or self._resource.meta.client
        self._table = self._resource.Table(table_name)

    def _query_gsi1(self, gsi1_pk: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        last_key = None
        while True:
            params: dict[str, Any] = {
                "IndexName": "GSI1",
                "KeyConditionExpression": Key("GSI1PK").eq(gsi1_pk),
            }
            if last_key:
                params["ExclusiveStartKey"] = last_key
            resp = self._table.query(**params)
            items.extend(_from_ddb(row) for row in resp.get("Items", []))
            last_key = resp.get("LastEvaluatedKey")
            if not last_key:
                break
        return items

    def _put_item(self, item: dict[str, Any], *, condition: str | None = None) -> None:
        params: dict[str, Any] = {"Item": _to_ddb(item)}
        if condition:
            params["ConditionExpression"] = condition
        try:
            self._table.put_item(**params)
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise ConflictError("Record already exists or failed a concurrency check.") from exc
            raise

    def _serialize_tx_item(self, item: dict[str, Any]) -> dict[str, Any]:
        # self._resource.meta.client attaches boto3's DynamoDB TransformationInjector,
        # which serializes native Python values into AttributeValue maps automatically.
        # Pre-applying TypeSerializer here would double-serialize PK/SK into M maps.
        return _to_ddb(item)

    def _serialize_tx_values(self, values: dict[str, Any]) -> dict[str, Any]:
        # Same as _serialize_tx_item: return native Python values with Decimal for floats.
        return _to_ddb(values)

    def _activity_ddb_item(self, activity: dict[str, Any]) -> dict[str, Any]:
        return {
            **activity,
            "PK": "ACT#GLOBAL",
            "SK": f"{activity['created_at']}#{activity['id']}",
            "GSI1PK": "ENTITY#ACT",
            "GSI1SK": f"{activity['created_at']}#{activity['id']}",
            "entity_type": "activity",
        }

    # --- Collection Points ---
    def create_collection_point(self, record: dict[str, Any]) -> dict[str, Any]:
        item = {
            **record,
            "PK": f"CP#{record['id']}",
            "SK": "META",
            "GSI1PK": "ENTITY#CP",
            "GSI1SK": record["id"],
            "entity_type": "collection_point",
        }
        self._put_item(item, condition="attribute_not_exists(PK)")
        return dict(record)

    def get_collection_point(self, cp_id: str) -> dict[str, Any] | None:
        resp = self._table.get_item(Key={"PK": f"CP#{cp_id}", "SK": "META"})
        raw = resp.get("Item")
        return _from_ddb(raw) if raw else None

    def list_collection_points(self) -> list[dict[str, Any]]:
        rows = self._query_gsi1("ENTITY#CP")
        rows.sort(key=lambda r: (r.get("name", "").lower(), r["id"]))
        return rows

    def update_collection_point(self, cp_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        updates = {**updates, "updated_at": utc_now_iso()}
        expr_names = {f"#f{i}": k for i, k in enumerate(updates)}
        expr_values = {f":v{i}": _to_ddb(v) for i, v in enumerate(updates.values())}
        set_clause = ", ".join(f"#f{i} = :v{i}" for i in range(len(updates)))
        try:
            resp = self._table.update_item(
                Key={"PK": f"CP#{cp_id}", "SK": "META"},
                UpdateExpression=f"SET {set_clause}",
                ConditionExpression="attribute_exists(PK)",
                ExpressionAttributeNames=expr_names,
                ExpressionAttributeValues=expr_values,
                ReturnValues="ALL_NEW",
            )
            return _from_ddb(resp["Attributes"])
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise NotFoundError(f"Collection point '{cp_id}' not found.") from exc
            raise

    # --- Inventory ---
    def create_inventory_item(self, record: dict[str, Any]) -> dict[str, Any]:
        item = {
            **record,
            "PK": f"CP#{record['collection_point_id']}",
            "SK": f"INV#{record['id']}",
            "GSI1PK": "ENTITY#INV",
            "GSI1SK": f"{record['category']}#{record['id']}",
            "entity_type": "inventory",
        }
        self._put_item(item, condition="attribute_not_exists(PK)")
        return dict(record)

    def get_inventory_item(self, cp_id: str, item_id: str) -> dict[str, Any] | None:
        resp = self._table.get_item(Key={"PK": f"CP#{cp_id}", "SK": f"INV#{item_id}"})
        raw = resp.get("Item")
        return _from_ddb(raw) if raw else None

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
        updates = {**updates, "updated_at": utc_now_iso()}
        expr_names = {f"#f{i}": k for i, k in enumerate(updates)}
        expr_values = {f":v{i}": _to_ddb(v) for i, v in enumerate(updates.values())}
        set_clause = ", ".join(f"#f{i} = :v{i}" for i in range(len(updates)))
        condition = "attribute_exists(PK)"
        if "available_qty" in updates:
            expr_values[":min_avail"] = 0
            condition = "attribute_exists(PK) AND available_qty >= :min_avail"
        try:
            resp = self._table.update_item(
                Key={"PK": f"CP#{cp_id}", "SK": f"INV#{item_id}"},
                UpdateExpression=f"SET {set_clause}",
                ConditionExpression=condition,
                ExpressionAttributeNames=expr_names,
                ExpressionAttributeValues=expr_values,
                ReturnValues="ALL_NEW",
            )
            return _from_ddb(resp["Attributes"])
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise NotFoundError(f"Inventory item '{item_id}' not found.") from exc
            raise

    # --- Shelters ---
    def create_shelter(self, record: dict[str, Any]) -> dict[str, Any]:
        item = {
            **record,
            "PK": f"SH#{record['id']}",
            "SK": "META",
            "GSI1PK": "ENTITY#SH",
            "GSI1SK": record["id"],
            "entity_type": "shelter",
        }
        self._put_item(item, condition="attribute_not_exists(PK)")
        return dict(record)

    def get_shelter(self, shelter_id: str) -> dict[str, Any] | None:
        resp = self._table.get_item(Key={"PK": f"SH#{shelter_id}", "SK": "META"})
        raw = resp.get("Item")
        return _from_ddb(raw) if raw else None

    def list_shelters(self) -> list[dict[str, Any]]:
        rows = self._query_gsi1("ENTITY#SH")
        rows.sort(key=lambda r: (r.get("name", "").lower(), r["id"]))
        return rows

    # --- Requests ---
    def create_request(self, record: dict[str, Any]) -> dict[str, Any]:
        from .models import URGENCY_RANK

        rank = URGENCY_RANK.get(record["urgency"], 2)
        item = {
            **record,
            "PK": f"SH#{record['shelter_id']}",
            "SK": f"REQ#{record['id']}",
            "GSI1PK": "ENTITY#REQ",
            "GSI1SK": f"{rank}#{record['created_at']}#{record['id']}",
            "entity_type": "request",
        }
        self._put_item(item, condition="attribute_not_exists(PK)")
        return dict(record)

    def get_request(self, shelter_id: str, request_id: str) -> dict[str, Any] | None:
        resp = self._table.get_item(Key={"PK": f"SH#{shelter_id}", "SK": f"REQ#{request_id}"})
        raw = resp.get("Item")
        return _from_ddb(raw) if raw else None

    def find_request(self, request_id: str) -> dict[str, Any] | None:
        for row in self.list_requests():
            if row["id"] == request_id:
                return row
        return None

    def list_requests(self) -> list[dict[str, Any]]:
        from .models import URGENCY_RANK

        rows = self._query_gsi1("ENTITY#REQ")
        rows.sort(key=lambda r: (URGENCY_RANK.get(r.get("urgency", "Low"), 99), r.get("created_at", ""), r["id"]))
        return rows

    def update_request(self, shelter_id: str, request_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        updates = {**updates, "updated_at": utc_now_iso()}
        expr_names = {f"#f{i}": k for i, k in enumerate(updates)}
        expr_values = {f":v{i}": _to_ddb(v) for i, v in enumerate(updates.values())}
        set_clause = ", ".join(f"#f{i} = :v{i}" for i in range(len(updates)))
        try:
            resp = self._table.update_item(
                Key={"PK": f"SH#{shelter_id}", "SK": f"REQ#{request_id}"},
                UpdateExpression=f"SET {set_clause}",
                ConditionExpression="attribute_exists(PK)",
                ExpressionAttributeNames=expr_names,
                ExpressionAttributeValues=expr_values,
                ReturnValues="ALL_NEW",
            )
            return _from_ddb(resp["Attributes"])
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise NotFoundError(f"Request '{request_id}' not found.") from exc
            raise

    # --- Volunteers ---
    def create_volunteer(self, record: dict[str, Any]) -> dict[str, Any]:
        item = {
            **record,
            "PK": f"VOL#{record['id']}",
            "SK": "META",
            "GSI1PK": "ENTITY#VOL",
            "GSI1SK": record["id"],
            "entity_type": "volunteer",
        }
        self._put_item(item, condition="attribute_not_exists(PK)")
        return dict(record)

    def get_volunteer(self, volunteer_id: str) -> dict[str, Any] | None:
        resp = self._table.get_item(Key={"PK": f"VOL#{volunteer_id}", "SK": "META"})
        raw = resp.get("Item")
        return _from_ddb(raw) if raw else None

    def list_volunteers(self) -> list[dict[str, Any]]:
        rows = self._query_gsi1("ENTITY#VOL")
        rows.sort(key=lambda r: (r.get("name", "").lower(), r["id"]))
        return rows

    def _log_tx_cancellation(self, operation: str, exc: ClientError) -> list[dict[str, Any]]:
        reasons = exc.response.get("CancellationReasons", []) or []
        summary = [
            {"Code": r.get("Code", "Unknown"), "Message": r.get("Message", "")}
            for r in reasons
        ]
        logger.warning(
            "DynamoDB transaction cancelled in %s (table=%s): %s",
            operation,
            self.table_name,
            summary,
        )
        return reasons

    # --- Deliveries ---
    def create_delivery(self, record: dict[str, Any], activity: dict[str, Any] | None = None) -> dict[str, Any]:
        delivery_item = {
            **record,
            "PK": f"DEL#{record['id']}",
            "SK": "META",
            "GSI1PK": "ENTITY#DEL",
            "GSI1SK": f"{record['status']}#{record['created_at']}#{record['id']}",
            "entity_type": "delivery",
        }
        transact_items: list[dict[str, Any]] = [
            {
                "Put": {
                    "TableName": self.table_name,
                    "Item": self._serialize_tx_item(delivery_item),
                    "ConditionExpression": "attribute_not_exists(PK)",
                }
            }
        ]
        if activity:
            transact_items.append(
                {
                    "Put": {
                        "TableName": self.table_name,
                        "Item": self._serialize_tx_item(self._activity_ddb_item(activity)),
                    }
                }
            )
        try:
            self._client.transact_write_items(TransactItems=transact_items)
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "TransactionCanceledException":
                reasons = self._log_tx_cancellation("create_delivery", exc)
                if any(r.get("Code") == "ConditionalCheckFailed" for r in reasons):
                    raise ConflictError("Could not create delivery due to a concurrent update.") from exc
                raise
            raise
        return dict(record)

    def get_delivery(self, delivery_id: str) -> dict[str, Any] | None:
        resp = self._table.get_item(Key={"PK": f"DEL#{delivery_id}", "SK": "META"})
        raw = resp.get("Item")
        return _from_ddb(raw) if raw else None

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
        delivery = self.get_delivery(delivery_id)
        if not delivery:
            raise NotFoundError(f"Delivery '{delivery_id}' not found.")
        if delivery["status"] != "Pending":
            raise ConflictError(f"Delivery is already '{delivery['status']}' and cannot be claimed.")

        req = self.get_request(delivery["shelter_id"], delivery["request_id"])
        if not req:
            raise NotFoundError(f"Request '{delivery['request_id']}' not found.")
        inv = self.get_inventory_item(delivery["collection_point_id"], delivery["inventory_item_id"])
        if not inv:
            raise NotFoundError(f"Inventory item '{delivery['inventory_item_id']}' not found.")

        qty = int(delivery["quantity"])
        now = utc_now_iso()
        new_allocated = int(req.get("allocated_qty", 0)) + qty
        new_req_status = compute_request_status(
            int(req["required_qty"]),
            new_allocated,
            int(req.get("delivered_qty", 0)),
            req.get("status"),
        )
        max_allocatable = max(0, int(req["required_qty"]) - int(req.get("delivered_qty", 0)) - qty)
        new_gsi1sk = f"Claimed#{delivery['created_at']}#{delivery['id']}"

        transact_items = [
            {
                "Update": {
                    "TableName": self.table_name,
                    "Key": self._serialize_tx_values({"PK": f"DEL#{delivery_id}", "SK": "META"}),
                    "UpdateExpression": (
                        "SET #st = :claimed, volunteer_id = :vid, volunteer_name = :vname, "
                        "claimed_at = :now, updated_at = :now, GSI1SK = :gsi1sk"
                    ),
                    "ConditionExpression": "#st = :pending",
                    "ExpressionAttributeNames": {"#st": "status"},
                    "ExpressionAttributeValues": self._serialize_tx_values(
                        {
                            ":claimed": "Claimed",
                            ":pending": "Pending",
                            ":vid": volunteer_id,
                            ":vname": volunteer_name,
                            ":now": now,
                            ":gsi1sk": new_gsi1sk,
                        }
                    ),
                }
            },
            {
                "Update": {
                    "TableName": self.table_name,
                    "Key": self._serialize_tx_values(
                        {
                            "PK": f"CP#{delivery['collection_point_id']}",
                            "SK": f"INV#{delivery['inventory_item_id']}",
                        }
                    ),
                    "UpdateExpression": (
                        "SET available_qty = available_qty - :qty, "
                        "reserved_qty = reserved_qty + :qty, updated_at = :now"
                    ),
                    "ConditionExpression": "active = :true AND available_qty >= :qty",
                    "ExpressionAttributeValues": self._serialize_tx_values(
                        {":qty": qty, ":now": now, ":true": True}
                    ),
                }
            },
            {
                "Update": {
                    "TableName": self.table_name,
                    "Key": self._serialize_tx_values(
                        {
                            "PK": f"SH#{delivery['shelter_id']}",
                            "SK": f"REQ#{delivery['request_id']}",
                        }
                    ),
                    "UpdateExpression": "SET allocated_qty = allocated_qty + :qty, #st = :req_status, updated_at = :now",
                    "ConditionExpression": "attribute_exists(PK) AND allocated_qty <= :max_alloc",
                    "ExpressionAttributeNames": {"#st": "status"},
                    "ExpressionAttributeValues": self._serialize_tx_values(
                        {
                            ":qty": qty,
                            ":req_status": new_req_status,
                            ":now": now,
                            ":max_alloc": max_allocatable,
                        }
                    ),
                }
            },
            {
                "Put": {
                    "TableName": self.table_name,
                    "Item": self._serialize_tx_item(self._activity_ddb_item(activity)),
                }
            },
        ]

        try:
            self._client.transact_write_items(TransactItems=transact_items)
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "TransactionCanceledException":
                reasons = self._log_tx_cancellation("claim_delivery_tx", exc)
                if len(reasons) >= 1 and reasons[0].get("Code") == "ConditionalCheckFailed":
                    raise ConflictError("Delivery has already been claimed by another volunteer.") from exc
                if len(reasons) >= 2 and reasons[1].get("Code") == "ConditionalCheckFailed":
                    raise InsufficientInventoryError(
                        "Insufficient available inventory to reserve this delivery."
                    ) from exc
                if len(reasons) >= 3 and reasons[2].get("Code") == "ConditionalCheckFailed":
                    raise ConflictError(
                        "Request cannot accept this allocation because it would exceed remaining need."
                    ) from exc
                if any(r.get("Code") == "ConditionalCheckFailed" for r in reasons):
                    raise ConflictError("Transaction failed due to a concurrent update. Please retry.") from exc
                raise
            raise

        updated = self.get_delivery(delivery_id)
        assert updated is not None
        return updated

    def pickup_delivery_tx(
        self,
        *,
        delivery_id: str,
        volunteer_id: str | None,
        activity: dict[str, Any],
    ) -> dict[str, Any]:
        delivery = self.get_delivery(delivery_id)
        if not delivery:
            raise NotFoundError(f"Delivery '{delivery_id}' not found.")
        if delivery["status"] != "Claimed":
            raise ConflictError(f"Only claimed deliveries can be marked picked up (current: '{delivery['status']}').")
        if volunteer_id and delivery.get("volunteer_id") != volunteer_id:
            raise ConflictError("Only the assigned volunteer can mark this delivery as picked up.")

        now = utc_now_iso()
        new_gsi1sk = f"Picked Up#{delivery['created_at']}#{delivery['id']}"
        condition = "#st = :claimed"
        values: dict[str, Any] = {
            ":picked_up": "Picked Up",
            ":claimed": "Claimed",
            ":now": now,
            ":gsi1sk": new_gsi1sk,
        }
        if volunteer_id:
            condition += " AND volunteer_id = :vid"
            values[":vid"] = volunteer_id

        transact_items = [
            {
                "Update": {
                    "TableName": self.table_name,
                    "Key": self._serialize_tx_values({"PK": f"DEL#{delivery_id}", "SK": "META"}),
                    "UpdateExpression": "SET #st = :picked_up, picked_up_at = :now, updated_at = :now, GSI1SK = :gsi1sk",
                    "ConditionExpression": condition,
                    "ExpressionAttributeNames": {"#st": "status"},
                    "ExpressionAttributeValues": self._serialize_tx_values(values),
                }
            },
            {
                "Put": {
                    "TableName": self.table_name,
                    "Item": self._serialize_tx_item(self._activity_ddb_item(activity)),
                }
            },
        ]
        try:
            self._client.transact_write_items(TransactItems=transact_items)
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "TransactionCanceledException":
                reasons = self._log_tx_cancellation("pickup_delivery_tx", exc)
                if any(r.get("Code") == "ConditionalCheckFailed" for r in reasons):
                    raise ConflictError("Delivery status changed concurrently. Please refresh and retry.") from exc
                raise
            raise
        updated = self.get_delivery(delivery_id)
        assert updated is not None
        return updated

    def confirm_delivery_tx(
        self,
        *,
        delivery_id: str,
        volunteer_id: str | None,
        activity: dict[str, Any],
    ) -> dict[str, Any]:
        delivery = self.get_delivery(delivery_id)
        if not delivery:
            raise NotFoundError(f"Delivery '{delivery_id}' not found.")
        if delivery["status"] != "Picked Up":
            raise ConflictError(
                f"Only picked up deliveries can be confirmed as delivered (current: '{delivery['status']}')."
            )
        if volunteer_id and delivery.get("volunteer_id") != volunteer_id:
            raise ConflictError("Only the assigned volunteer can confirm this delivery.")

        req = self.get_request(delivery["shelter_id"], delivery["request_id"])
        if not req:
            raise NotFoundError(f"Request '{delivery['request_id']}' not found.")

        qty = int(delivery["quantity"])
        now = utc_now_iso()
        new_allocated = max(0, int(req.get("allocated_qty", 0)) - qty)
        new_delivered = int(req.get("delivered_qty", 0)) + qty
        new_req_status = compute_request_status(
            int(req["required_qty"]), new_allocated, new_delivered, req.get("status")
        )
        new_gsi1sk = f"Delivered#{delivery['created_at']}#{delivery['id']}"

        del_condition = "#st = :picked_up"
        del_values: dict[str, Any] = {
            ":delivered": "Delivered",
            ":picked_up": "Picked Up",
            ":now": now,
            ":gsi1sk": new_gsi1sk,
        }
        if volunteer_id:
            del_condition += " AND volunteer_id = :vid"
            del_values[":vid"] = volunteer_id

        transact_items = [
            {
                "Update": {
                    "TableName": self.table_name,
                    "Key": self._serialize_tx_values({"PK": f"DEL#{delivery_id}", "SK": "META"}),
                    "UpdateExpression": "SET #st = :delivered, delivered_at = :now, updated_at = :now, GSI1SK = :gsi1sk",
                    "ConditionExpression": del_condition,
                    "ExpressionAttributeNames": {"#st": "status"},
                    "ExpressionAttributeValues": self._serialize_tx_values(del_values),
                }
            },
            {
                "Update": {
                    "TableName": self.table_name,
                    "Key": self._serialize_tx_values(
                        {
                            "PK": f"CP#{delivery['collection_point_id']}",
                            "SK": f"INV#{delivery['inventory_item_id']}",
                        }
                    ),
                    "UpdateExpression": (
                        "SET reserved_qty = reserved_qty - :qty, "
                        "delivered_qty = delivered_qty + :qty, updated_at = :now"
                    ),
                    "ConditionExpression": "reserved_qty >= :qty",
                    "ExpressionAttributeValues": self._serialize_tx_values({":qty": qty, ":now": now}),
                }
            },
            {
                "Update": {
                    "TableName": self.table_name,
                    "Key": self._serialize_tx_values(
                        {
                            "PK": f"SH#{delivery['shelter_id']}",
                            "SK": f"REQ#{delivery['request_id']}",
                        }
                    ),
                    "UpdateExpression": (
                        "SET allocated_qty = allocated_qty - :qty, "
                        "delivered_qty = delivered_qty + :qty, #st = :req_status, updated_at = :now"
                    ),
                    "ConditionExpression": "allocated_qty >= :qty",
                    "ExpressionAttributeNames": {"#st": "status"},
                    "ExpressionAttributeValues": self._serialize_tx_values(
                        {":qty": qty, ":req_status": new_req_status, ":now": now}
                    ),
                }
            },
            {
                "Put": {
                    "TableName": self.table_name,
                    "Item": self._serialize_tx_item(self._activity_ddb_item(activity)),
                }
            },
        ]
        try:
            self._client.transact_write_items(TransactItems=transact_items)
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "TransactionCanceledException":
                reasons = self._log_tx_cancellation("confirm_delivery_tx", exc)
                if any(r.get("Code") == "ConditionalCheckFailed" for r in reasons):
                    raise ConflictError("Delivery confirmation failed due to a concurrent state change.") from exc
                raise
            raise
        updated = self.get_delivery(delivery_id)
        assert updated is not None
        return updated

    def cancel_delivery_tx(
        self,
        *,
        delivery_id: str,
        activity: dict[str, Any],
    ) -> dict[str, Any]:
        delivery = self.get_delivery(delivery_id)
        if not delivery:
            raise NotFoundError(f"Delivery '{delivery_id}' not found.")
        status = delivery["status"]
        if status not in ("Pending", "Claimed"):
            raise ConflictError(f"Cannot cancel a delivery with status '{status}'.")

        now = utc_now_iso()
        new_gsi1sk = f"Cancelled#{delivery['created_at']}#{delivery['id']}"
        transact_items: list[dict[str, Any]] = [
            {
                "Update": {
                    "TableName": self.table_name,
                    "Key": self._serialize_tx_values({"PK": f"DEL#{delivery_id}", "SK": "META"}),
                    "UpdateExpression": "SET #st = :cancelled, updated_at = :now, GSI1SK = :gsi1sk",
                    "ConditionExpression": "#st = :expected",
                    "ExpressionAttributeNames": {"#st": "status"},
                    "ExpressionAttributeValues": self._serialize_tx_values(
                        {
                            ":cancelled": "Cancelled",
                            ":expected": status,
                            ":now": now,
                            ":gsi1sk": new_gsi1sk,
                        }
                    ),
                }
            },
            {
                "Put": {
                    "TableName": self.table_name,
                    "Item": self._serialize_tx_item(self._activity_ddb_item(activity)),
                }
            },
        ]

        if status == "Claimed":
            qty = int(delivery["quantity"])
            req = self.get_request(delivery["shelter_id"], delivery["request_id"])
            if not req:
                raise NotFoundError(f"Request '{delivery['request_id']}' not found.")
            new_allocated = max(0, int(req.get("allocated_qty", 0)) - qty)
            new_req_status = compute_request_status(
                int(req["required_qty"]), new_allocated, int(req.get("delivered_qty", 0)), req.get("status")
            )
            transact_items.extend(
                [
                    {
                        "Update": {
                            "TableName": self.table_name,
                            "Key": self._serialize_tx_values(
                                {
                                    "PK": f"CP#{delivery['collection_point_id']}",
                                    "SK": f"INV#{delivery['inventory_item_id']}",
                                }
                            ),
                            "UpdateExpression": (
                                "SET available_qty = available_qty + :qty, "
                                "reserved_qty = reserved_qty - :qty, updated_at = :now"
                            ),
                            "ConditionExpression": "reserved_qty >= :qty",
                            "ExpressionAttributeValues": self._serialize_tx_values({":qty": qty, ":now": now}),
                        }
                    },
                    {
                        "Update": {
                            "TableName": self.table_name,
                            "Key": self._serialize_tx_values(
                                {
                                    "PK": f"SH#{delivery['shelter_id']}",
                                    "SK": f"REQ#{delivery['request_id']}",
                                }
                            ),
                            "UpdateExpression": (
                                "SET allocated_qty = allocated_qty - :qty, #st = :req_status, updated_at = :now"
                            ),
                            "ConditionExpression": "allocated_qty >= :qty",
                            "ExpressionAttributeNames": {"#st": "status"},
                            "ExpressionAttributeValues": self._serialize_tx_values(
                                {":qty": qty, ":req_status": new_req_status, ":now": now}
                            ),
                        }
                    },
                ]
            )

        try:
            self._client.transact_write_items(TransactItems=transact_items)
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "TransactionCanceledException":
                reasons = self._log_tx_cancellation("cancel_delivery_tx", exc)
                if any(r.get("Code") == "ConditionalCheckFailed" for r in reasons):
                    raise ConflictError("Delivery cancellation conflicted with a concurrent update.") from exc
                raise
            raise
        updated = self.get_delivery(delivery_id)
        assert updated is not None
        return updated

    # --- Activity ---
    def add_activity(self, record: dict[str, Any]) -> dict[str, Any]:
        self._put_item(self._activity_ddb_item(record))
        return dict(record)

    def list_activity(self, limit: int = 25) -> list[dict[str, Any]]:
        resp = self._table.query(
            KeyConditionExpression=Key("PK").eq("ACT#GLOBAL"),
            ScanIndexForward=False,
            Limit=limit,
        )
        return [_from_ddb(row) for row in resp.get("Items", [])]

    def clear_demo_data(self) -> int:
        deleted = 0
        last_key = None
        while True:
            params: dict[str, Any] = {}
            if last_key:
                params["ExclusiveStartKey"] = last_key
            resp = self._table.scan(**params)
            for item in resp.get("Items", []):
                if item.get("is_demo"):
                    self._table.delete_item(Key={"PK": item["PK"], "SK": item["SK"]})
                    deleted += 1
            last_key = resp.get("LastEvaluatedKey")
            if not last_key:
                break
        return deleted
