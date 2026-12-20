"""Domain constants, validators, and record builders."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from .errors import ValidationError

CATEGORIES: tuple[str, ...] = (
    "Blankets",
    "Jackets",
    "Sweaters",
    "Winter clothing",
    "Other essentials",
)

URGENCIES: tuple[str, ...] = ("High", "Medium", "Low")
URGENCY_RANK: dict[str, int] = {"High": 0, "Medium": 1, "Low": 2}

DELIVERY_STATUSES: tuple[str, ...] = (
    "Pending",
    "Claimed",
    "Picked Up",
    "Delivered",
    "Cancelled",
)

REQUEST_STATUSES: tuple[str, ...] = (
    "Open",
    "In Progress",
    "Partially Fulfilled",
    "Fulfilled",
    "Closed",
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def require_non_empty_str(value: Any, field: str, *, max_len: int = 200) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{field} is required.")
    cleaned = value.strip()
    if not cleaned:
        raise ValidationError(f"{field} cannot be empty.")
    if len(cleaned) > max_len:
        raise ValidationError(f"{field} must be at most {max_len} characters.")
    return cleaned


def optional_str(value: Any, field: str, *, max_len: int = 500) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text.")
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise ValidationError(f"{field} must be at most {max_len} characters.")
    return cleaned


def require_int(
    value: Any,
    field: str,
    *,
    min_value: int = 0,
    max_value: int = 100_000,
) -> int:
    if isinstance(value, bool):
        raise ValidationError(f"{field} must be a whole number.")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{field} must be a whole number.") from exc
    if isinstance(value, float) and not value.is_integer():
        raise ValidationError(f"{field} must be a whole number.")
    if parsed < min_value:
        raise ValidationError(f"{field} must be at least {min_value}.")
    if parsed > max_value:
        raise ValidationError(f"{field} must be at most {max_value}.")
    return parsed


def require_category(value: Any) -> str:
    cleaned = require_non_empty_str(value, "category", max_len=60)
    for cat in CATEGORIES:
        if cat.lower() == cleaned.lower():
            return cat
    raise ValidationError(
        f"Invalid category '{cleaned}'. Choose one of: {', '.join(CATEGORIES)}."
    )


def require_urgency(value: Any) -> str:
    cleaned = require_non_empty_str(value, "urgency", max_len=20)
    for urg in URGENCIES:
        if urg.lower() == cleaned.lower():
            return urg
    raise ValidationError(
        f"Invalid urgency '{cleaned}'. Choose one of: {', '.join(URGENCIES)}."
    )


def require_bool(value: Any, field: str, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    raise ValidationError(f"{field} must be a boolean.")


def compute_request_status(
    required_qty: int,
    allocated_qty: int,
    delivered_qty: int,
    existing_status: str | None = None,
) -> str:
    if existing_status == "Closed" and delivered_qty < required_qty:
        return "Closed"
    if delivered_qty >= required_qty:
        return "Fulfilled"
    if delivered_qty > 0:
        return "Partially Fulfilled"
    if allocated_qty > 0:
        return "In Progress"
    return "Open"


def enrich_request(record: dict[str, Any], pending_qty: int = 0) -> dict[str, Any]:
    required_qty = int(record.get("required_qty", 0))
    allocated_qty = int(record.get("allocated_qty", 0))
    delivered_qty = int(record.get("delivered_qty", 0))
    remaining_qty = max(0, required_qty - delivered_qty)
    unassigned_qty = max(0, required_qty - delivered_qty - allocated_qty - pending_qty)
    fulfilment_pct = round(min(100.0, (delivered_qty / required_qty) * 100.0), 1) if required_qty > 0 else 0.0
    in_transit_pct = round(min(100.0 - fulfilment_pct, (allocated_qty / required_qty) * 100.0), 1) if required_qty > 0 else 0.0
    return {
        **record,
        "required_qty": required_qty,
        "allocated_qty": allocated_qty,
        "delivered_qty": delivered_qty,
        "pending_qty": pending_qty,
        "remaining_qty": remaining_qty,
        "unassigned_qty": unassigned_qty,
        "fulfilment_pct": fulfilment_pct,
        "in_transit_pct": in_transit_pct,
    }


def enrich_inventory(record: dict[str, Any]) -> dict[str, Any]:
    available_qty = int(record.get("available_qty", 0))
    reserved_qty = int(record.get("reserved_qty", 0))
    delivered_qty = int(record.get("delivered_qty", 0))
    return {
        **record,
        "available_qty": available_qty,
        "reserved_qty": reserved_qty,
        "delivered_qty": delivered_qty,
        "total_handled_qty": available_qty + reserved_qty + delivered_qty,
    }
