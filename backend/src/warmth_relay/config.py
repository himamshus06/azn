"""Environment-driven configuration for Warmth Relay."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    storage_backend: str
    table_name: str
    aws_region: str
    dynamodb_endpoint_url: str | None
    local_db_path: str
    cors_allowed_origin: str
    environment: str


def get_settings() -> Settings:
    default_local_path = str(
        Path(__file__).resolve().parents[2] / "data" / "warmth_relay_local.db"
    )
    return Settings(
        storage_backend=os.environ.get("STORAGE_BACKEND", "dynamodb").lower(),
        table_name=os.environ.get("TABLE_NAME", "WarmthRelayTable"),
        aws_region=os.environ.get("AWS_REGION", os.environ.get("AWS_DEFAULT_REGION", "us-east-1")),
        dynamodb_endpoint_url=os.environ.get("DYNAMODB_ENDPOINT_URL") or None,
        local_db_path=os.environ.get("LOCAL_DB_PATH", default_local_path),
        cors_allowed_origin=os.environ.get("CORS_ALLOWED_ORIGIN", "*"),
        environment=os.environ.get("ENVIRONMENT", "development"),
    )
