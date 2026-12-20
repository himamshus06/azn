"""Seed realistic sample data for Warmth Relay (clearly marked is_demo=True).

Works against both the local SQLite transactional adapter (STORAGE_BACKEND=local)
and Amazon DynamoDB (STORAGE_BACKEND=dynamodb TABLE_NAME=...).

Usage:
    # Local development database
    STORAGE_BACKEND=local python3 backend/scripts/seed.py

    # Real AWS DynamoDB table
    STORAGE_BACKEND=dynamodb TABLE_NAME=WarmthRelayTable python3 backend/scripts/seed.py

    # Reset demo data only (preserves real user contributions!)
    STORAGE_BACKEND=local python3 backend/scripts/seed.py --reset
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from warmth_relay.factory import get_repository, reset_repository_cache  # noqa: E402
from warmth_relay.service import WarmthRelayService  # noqa: E402


def seed_demo_data(*, reset: bool = False) -> dict[str, int]:
    reset_repository_cache()
    repo = get_repository()
    svc = WarmthRelayService(repo)

    if reset:
        removed = repo.clear_demo_data()
        print(f"Removed {removed} existing demo records (real records preserved).")
    else:
        existing_demo = any(cp.get("is_demo") for cp in repo.list_collection_points())
        if existing_demo:
            print("Demo data already exists. Pass --reset to refresh sample records.")
            return {"skipped": 1}

    # Collection Points (matching prompt examples)
    cp_a = svc.create_collection_point(
        {
            "name": "Collection Point A — Northside Community Hall",
            "address": "412 Maple Street, Northside",
            "contact_name": "Elena Martinez",
            "contact_phone": "555-0142",
            "notes": "Open Mon-Sat 09:00-17:00. Side ramp for volunteer loading.",
            "is_demo": True,
        }
    )
    cp_b = svc.create_collection_point(
        {
            "name": "Collection Point B — Oakridge Parish Center",
            "address": "88 Oakridge Avenue, Midtown",
            "contact_name": "David Okafor",
            "contact_phone": "555-0189",
            "notes": "Call ahead 15 minutes before pickup.",
            "is_demo": True,
        }
    )
    cp_c = svc.create_collection_point(
        {
            "name": "Westside Public Library Drop-off",
            "address": "205 Cedar Boulevard, Westside",
            "contact_name": "Priya Nair",
            "contact_phone": "555-0211",
            "notes": "Sorted donations kept in Lobby Room B.",
            "is_demo": True,
        }
    )

    # Inventory at Collection Point A: 12 blankets, 15 jackets
    svc.create_inventory_item(
        {
            "collection_point_id": cp_a["id"],
            "category": "Blankets",
            "item_name": "Heavy Wool Blankets",
            "available_qty": 12,
            "notes": "Laundered and bagged in pairs.",
            "is_demo": True,
        }
    )
    svc.create_inventory_item(
        {
            "collection_point_id": cp_a["id"],
            "category": "Jackets",
            "item_name": "Insulated Winter Jackets",
            "available_qty": 15,
            "notes": "Mixed adult sizes M-XXL.",
            "is_demo": True,
        }
    )

    # Inventory at Collection Point B: 8 blankets, 10 sweaters
    svc.create_inventory_item(
        {
            "collection_point_id": cp_b["id"],
            "category": "Blankets",
            "item_name": "Fleece Thermal Blankets",
            "available_qty": 8,
            "notes": "Single-packed, dry storage.",
            "is_demo": True,
        }
    )
    svc.create_inventory_item(
        {
            "collection_point_id": cp_b["id"],
            "category": "Sweaters",
            "item_name": "Knit Pullover Sweaters",
            "available_qty": 10,
            "notes": "Clean adult sweaters, mostly wool blend.",
            "is_demo": True,
        }
    )

    # Inventory at Westside Library (supports active & completed sample deliveries)
    inv_clothing = svc.create_inventory_item(
        {
            "collection_point_id": cp_c["id"],
            "category": "Winter clothing",
            "item_name": "Thermal Base Layers & Socks",
            "available_qty": 22,
            "notes": "New socks and lightly used thermal tops.",
            "is_demo": True,
        }
    )
    inv_essentials = svc.create_inventory_item(
        {
            "collection_point_id": cp_c["id"],
            "category": "Other essentials",
            "item_name": "Gloves, Beanies & Scarves Packs",
            "available_qty": 12,
            "notes": "Individually bundled cold-weather kits.",
            "is_demo": True,
        }
    )

    # Shelters
    sh_a = svc.create_shelter(
        {
            "name": "Shelter A — Cedar Grove Shelter",
            "address": "1190 River Road, East District",
            "contact_name": "Marcus Chen",
            "contact_phone": "555-0301",
            "notes": "Deliveries accepted at rear courtyard gate.",
            "is_demo": True,
        }
    )
    sh_b = svc.create_shelter(
        {
            "name": "Shelter B — St. Jude Night Haven",
            "address": "54 Pine Street, Downtown",
            "contact_name": "Hannah Brooks",
            "contact_phone": "555-0344",
            "notes": "Overnight intake opens 18:00; daytime drop-offs welcome.",
            "is_demo": True,
        }
    )
    sh_c = svc.create_shelter(
        {
            "name": "Harbor House Family Refuge",
            "address": "730 Harbor View Drive, Southside",
            "contact_name": "Amara Patel",
            "contact_phone": "555-0390",
            "notes": "Family units prioritizing warm layers.",
            "is_demo": True,
        }
    )

    # Shelter Requests (matching prompt examples exactly!)
    svc.create_request(
        {
            "shelter_id": sh_a["id"],
            "category": "Blankets",
            "required_qty": 20,
            "urgency": "High",
            "delivery_location": "1190 River Road, Rear Gate",
            "description": "Cold snap forecast tonight; 20 extra beds opening.",
            "is_demo": True,
        }
    )
    svc.create_request(
        {
            "shelter_id": sh_a["id"],
            "category": "Jackets",
            "required_qty": 10,
            "urgency": "Medium",
            "delivery_location": "1190 River Road, Front Desk",
            "description": "Adult waterproof winter jackets for daytime guests.",
            "is_demo": True,
        }
    )
    svc.create_request(
        {
            "shelter_id": sh_b["id"],
            "category": "Sweaters",
            "required_qty": 15,
            "urgency": "High",
            "delivery_location": "54 Pine Street, Intake Office",
            "description": "Warm knit sweaters needed before Friday freeze.",
            "is_demo": True,
        }
    )

    req_harbor_clothing = svc.create_request(
        {
            "shelter_id": sh_c["id"],
            "category": "Winter clothing",
            "required_qty": 14,
            "urgency": "Medium",
            "delivery_location": "730 Harbor View Drive, Suite 2",
            "description": "Thermal socks and base layers for incoming families.",
            "is_demo": True,
        }
    )
    req_harbor_essentials = svc.create_request(
        {
            "shelter_id": sh_c["id"],
            "category": "Other essentials",
            "required_qty": 10,
            "urgency": "Low",
            "delivery_location": "730 Harbor View Drive, Suite 2",
            "description": "Cold-weather hat, glove, and scarf kits.",
            "is_demo": True,
        }
    )

    # Volunteers
    vol_maya = svc.create_volunteer(
        {
            "name": "Maya Lin",
            "phone": "555-0510",
            "email": "maya.lin@example.org",
            "vehicle_type": "Hatchback",
            "is_demo": True,
        }
    )
    vol_sam = svc.create_volunteer(
        {
            "name": "Samuel Rivera",
            "phone": "555-0522",
            "email": "sam.rivera@example.org",
            "vehicle_type": "Cargo Van",
            "is_demo": True,
        }
    )
    svc.create_volunteer(
        {
            "name": "Noah Kim",
            "phone": "555-0538",
            "email": "noah.kim@example.org",
            "vehicle_type": "SUV",
            "is_demo": True,
        }
    )

    # Completed delivery record: 14 winter clothing items delivered to Harbor House
    del_done = svc.create_delivery(
        {
            "request_id": req_harbor_clothing["id"],
            "inventory_item_id": inv_clothing["id"],
            "quantity": 14,
            "notes": "Delivered directly to family intake desk.",
            "is_demo": True,
        }
    )
    svc.claim_delivery(del_done["id"], {"volunteer_id": vol_maya["id"]})
    svc.pickup_delivery(del_done["id"], {"volunteer_id": vol_maya["id"]})
    svc.confirm_delivery(del_done["id"], {"volunteer_id": vol_maya["id"]})

    # Active claimed delivery record: 6 essentials kits reserved and in progress
    del_active = svc.create_delivery(
        {
            "request_id": req_harbor_essentials["id"],
            "inventory_item_id": inv_essentials["id"],
            "quantity": 6,
            "notes": "Pickup scheduled before 16:00.",
            "is_demo": True,
        }
    )
    svc.claim_delivery(del_active["id"], {"volunteer_id": vol_sam["id"]})

    summary = {
        "collection_points": 3,
        "inventory_items": 6,
        "shelters": 3,
        "requests": 5,
        "volunteers": 3,
        "deliveries": 2,
    }
    print(f"Seeded Warmth Relay demo data: {summary}")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed Warmth Relay demo data.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Remove existing demo records before seeding (preserves real data).",
    )
    args = parser.parse_args()
    os.environ.setdefault("STORAGE_BACKEND", "local")
    seed_demo_data(reset=args.reset)


if __name__ == "__main__":
    main()
