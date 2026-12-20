"""Factory returning the configured Warmth Relay repository."""

from __future__ import annotations

from .config import Settings, get_settings
from .local_repository import LocalRepository
from .repository import DynamoDBRepository, WarmthRelayRepository

_cached_repo: WarmthRelayRepository | None = None
_cached_key: tuple[str, str, str] | None = None


def get_repository(settings: Settings | None = None) -> WarmthRelayRepository:
    global _cached_repo, _cached_key
    cfg = settings or get_settings()
    key = (cfg.storage_backend, cfg.table_name, cfg.local_db_path)
    if _cached_repo is not None and _cached_key == key:
        return _cached_repo

    if cfg.storage_backend == "local":
        repo: WarmthRelayRepository = LocalRepository(cfg.local_db_path)
    elif cfg.storage_backend == "dynamodb":
        repo = DynamoDBRepository(
            table_name=cfg.table_name,
            region_name=cfg.aws_region,
            endpoint_url=cfg.dynamodb_endpoint_url,
        )
    else:
        raise ValueError(
            f"Unsupported STORAGE_BACKEND '{cfg.storage_backend}'. Use 'dynamodb' or 'local'."
        )

    _cached_repo = repo
    _cached_key = key
    return repo


def reset_repository_cache() -> None:
    global _cached_repo, _cached_key
    _cached_repo = None
    _cached_key = None
