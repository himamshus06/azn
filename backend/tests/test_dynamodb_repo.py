"""Verify DynamoDBRepository uses conditional expressions and TransactWriteItems."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from warmth_relay.errors import ConflictError, InsufficientInventoryError
from warmth_relay.repository import DynamoDBRepository


def test_dynamodb_claim_builds_transact_write_items_with_conditions():
    table = MagicMock()
    client = MagicMock()
    resource = MagicMock()
    resource.Table.return_value = table
    resource.meta.client = client

    delivery_item = {
        "PK": "DEL#del_1",
        "SK": "META",
        "id": "del_1",
        "status": "Pending",
        "quantity": 12,
        "shelter_id": "sh_1",
        "request_id": "req_1",
        "collection_point_id": "cp_1",
        "inventory_item_id": "inv_1",
        "created_at": "2026-12-01T00:00:00.000Z",
    }
    req_item = {
        "PK": "SH#sh_1",
        "SK": "REQ#req_1",
        "id": "req_1",
        "required_qty": 20,
        "allocated_qty": 0,
        "delivered_qty": 0,
        "status": "Open",
    }
    inv_item = {
        "PK": "CP#cp_1",
        "SK": "INV#inv_1",
        "id": "inv_1",
        "available_qty": 12,
        "reserved_qty": 0,
        "active": True,
    }

    def get_item(Key):
        if Key["PK"] == "DEL#del_1":
            return {"Item": delivery_item}
        if Key["SK"] == "REQ#req_1":
            return {"Item": req_item}
        if Key["SK"] == "INV#inv_1":
            return {"Item": inv_item}
        return {}

    table.get_item.side_effect = get_item

    repo = DynamoDBRepository(table_name="WarmthRelayTest", resource=resource, client=client)
    repo.claim_delivery_tx(
        delivery_id="del_1",
        volunteer_id="vol_1",
        volunteer_name="Maya",
        activity={
            "id": "act_1",
            "event_type": "delivery_claimed",
            "summary": "Claimed",
            "entity_type": "delivery",
            "entity_id": "del_1",
            "created_at": "2026-12-01T00:01:00.000Z",
        },
    )

    assert client.transact_write_items.called
    tx_items = client.transact_write_items.call_args.kwargs["TransactItems"]
    assert len(tx_items) == 4
    assert tx_items[0]["Update"]["ConditionExpression"] == "#st = :pending"
    assert tx_items[1]["Update"]["ConditionExpression"] == "active = :true AND available_qty >= :qty"
    assert "allocated_qty <= :max_alloc" in tx_items[2]["Update"]["ConditionExpression"]
    assert "Put" in tx_items[3]


def test_dynamodb_claim_maps_insufficient_inventory_cancellation():
    table = MagicMock()
    client = MagicMock()
    resource = MagicMock()
    resource.Table.return_value = table
    resource.meta.client = client

    table.get_item.side_effect = [
        {
            "Item": {
                "id": "del_1",
                "status": "Pending",
                "quantity": 12,
                "shelter_id": "sh_1",
                "request_id": "req_1",
                "collection_point_id": "cp_1",
                "inventory_item_id": "inv_1",
                "created_at": "2026-12-01T00:00:00.000Z",
            }
        },
        {"Item": {"id": "req_1", "required_qty": 20, "allocated_qty": 0, "delivered_qty": 0}},
        {"Item": {"id": "inv_1", "available_qty": 12, "reserved_qty": 0, "active": True}},
    ]
    client.transact_write_items.side_effect = ClientError(
        {
            "Error": {"Code": "TransactionCanceledException", "Message": "cancelled"},
            "CancellationReasons": [{"Code": "None"}, {"Code": "ConditionalCheckFailed"}, {"Code": "None"}],
        },
        "TransactWriteItems",
    )

    repo = DynamoDBRepository(table_name="WarmthRelayTest", resource=resource, client=client)
    with pytest.raises(InsufficientInventoryError):
        repo.claim_delivery_tx(
            delivery_id="del_1",
            volunteer_id="vol_1",
            volunteer_name="Maya",
            activity={
                "id": "act_1",
                "event_type": "delivery_claimed",
                "summary": "Claimed",
                "entity_type": "delivery",
                "entity_id": "del_1",
                "created_at": "2026-12-01T00:01:00.000Z",
            },
        )


def test_dynamodb_create_delivery_logs_validation_error_instead_of_conflict(caplog):
    table = MagicMock()
    client = MagicMock()
    resource = MagicMock()
    resource.Table.return_value = table
    resource.meta.client = client

    client.transact_write_items.side_effect = ClientError(
        {
            "Error": {"Code": "TransactionCanceledException", "Message": "Transaction cancelled"},
            "CancellationReasons": [
                {"Code": "ValidationError", "Message": "Invalid condition or attribute"},
                {"Code": "None"},
            ],
        },
        "TransactWriteItems",
    )

    repo = DynamoDBRepository(table_name="WarmthRelayTest", resource=resource, client=client)
    record = {
        "id": "del_1",
        "status": "Pending",
        "quantity": 14,
        "shelter_id": "sh_1",
        "request_id": "req_1",
        "collection_point_id": "cp_1",
        "inventory_item_id": "inv_1",
        "volunteer_id": None,
        "volunteer_name": None,
        "created_at": "2026-12-01T00:00:00.000Z",
        "updated_at": "2026-12-01T00:00:00.000Z",
        "claimed_at": None,
        "picked_up_at": None,
        "delivered_at": None,
    }
    activity = {
        "id": "act_1",
        "event_type": "delivery_created",
        "summary": "Created delivery",
        "entity_type": "delivery",
        "entity_id": "del_1",
        "created_at": "2026-12-01T00:00:00.000Z",
    }

    with caplog.at_level("WARNING"):
        with pytest.raises(ClientError) as exc_info:
            repo.create_delivery(record, activity=activity)

    assert exc_info.value.response["Error"]["Code"] == "TransactionCanceledException"
    assert "ValidationError" in caplog.text
    assert "create_delivery" in caplog.text


def test_dynamodb_create_delivery_maps_conditional_check_failed_to_conflict():
    table = MagicMock()
    client = MagicMock()
    resource = MagicMock()
    resource.Table.return_value = table
    resource.meta.client = client

    client.transact_write_items.side_effect = ClientError(
        {
            "Error": {"Code": "TransactionCanceledException", "Message": "Transaction cancelled"},
            "CancellationReasons": [{"Code": "ConditionalCheckFailed"}, {"Code": "None"}],
        },
        "TransactWriteItems",
    )

    repo = DynamoDBRepository(table_name="WarmthRelayTest", resource=resource, client=client)
    record = {
        "id": "del_1",
        "status": "Pending",
        "quantity": 14,
        "shelter_id": "sh_1",
        "request_id": "req_1",
        "collection_point_id": "cp_1",
        "inventory_item_id": "inv_1",
        "created_at": "2026-12-01T00:00:00.000Z",
        "updated_at": "2026-12-01T00:00:00.000Z",
    }
    activity = {
        "id": "act_1",
        "event_type": "delivery_created",
        "summary": "Created delivery",
        "entity_type": "delivery",
        "entity_id": "del_1",
        "created_at": "2026-12-01T00:00:00.000Z",
    }

    with pytest.raises(ConflictError):
        repo.create_delivery(record, activity=activity)


def test_dynamodb_create_delivery_wire_format_has_string_keys():
    import json
    import boto3

    resource = boto3.resource("dynamodb", region_name="us-east-1")
    client = resource.meta.client
    captured_body = {}

    def on_send(request, **kwargs):
        captured_body["data"] = json.loads(request.body.decode("utf-8"))
        raise RuntimeError("STOP_BEFORE_NETWORK")

    client.meta.events.register("before-send.dynamodb.TransactWriteItems", on_send)
    repo = DynamoDBRepository(table_name="WarmthRelayTest", resource=resource, client=client)

    record = {
        "id": "del_1",
        "status": "Pending",
        "quantity": 14,
        "shelter_id": "sh_1",
        "request_id": "req_1",
        "collection_point_id": "cp_1",
        "inventory_item_id": "inv_1",
        "volunteer_id": None,
        "volunteer_name": None,
        "created_at": "2026-12-01T00:00:00.000Z",
        "updated_at": "2026-12-01T00:00:00.000Z",
        "claimed_at": None,
        "picked_up_at": None,
        "delivered_at": None,
    }
    activity = {
        "id": "act_1",
        "event_type": "delivery_created",
        "summary": "Created delivery",
        "entity_type": "delivery",
        "entity_id": "del_1",
        "created_at": "2026-12-01T00:00:00.000Z",
    }

    with pytest.raises(RuntimeError, match="STOP_BEFORE_NETWORK"):
        repo.create_delivery(record, activity=activity)

    tx_items = captured_body["data"]["TransactItems"]
    delivery_put = tx_items[0]["Put"]["Item"]
    activity_put = tx_items[1]["Put"]["Item"]

    assert delivery_put["PK"] == {"S": "DEL#del_1"}
    assert delivery_put["SK"] == {"S": "META"}
    assert delivery_put["GSI1PK"] == {"S": "ENTITY#DEL"}
    assert delivery_put["GSI1SK"] == {"S": "Pending#2026-12-01T00:00:00.000Z#del_1"}
    assert delivery_put["quantity"] == {"N": "14"}
    assert delivery_put["volunteer_id"] == {"NULL": True}

    assert activity_put["PK"] == {"S": "ACT#GLOBAL"}
    assert activity_put["SK"] == {"S": "2026-12-01T00:00:00.000Z#act_1"}
    assert activity_put["GSI1PK"] == {"S": "ENTITY#ACT"}
