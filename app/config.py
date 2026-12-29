"""Configuration loading: settings.yaml for structure, environment for secrets."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SETTINGS_PATH = PROJECT_ROOT / "config" / "settings.yaml"


class ConfigError(ValueError):
    """Raised when settings.yaml is missing required keys or has invalid values."""


@dataclass(frozen=True, slots=True)
class HttpConfig:
    timeout_seconds: float
    max_retries: int
    backoff_base_seconds: float
    backoff_max_seconds: float
    min_interval_seconds: float
    user_agent: str


@dataclass(frozen=True, slots=True)
class StorageConfig:
    database_url: str
    raw_dir: Path
    clean_dir: Path
    reference_dir: Path


@dataclass(frozen=True, slots=True)
class Settings:
    title: str
    default_state: str
    cache_ttl_seconds: int
    storage: StorageConfig
    http: HttpConfig
    cdc: dict[str, Any]
    cms: dict[str, Any]
    clinicaltrials: dict[str, Any]
    census: dict[str, Any]
    assistant: dict[str, Any]
    mimic_enabled: bool
    mimic_data_dir: Path | None
    read_only: bool = False
    anthropic_api_key: str | None = field(default=None, repr=False)
    socrata_app_token: str | None = field(default=None, repr=False)


def _require(mapping: dict[str, Any], key: str, where: str) -> Any:
    if key not in mapping:
        raise ConfigError(f"Missing '{key}' in {where} section of settings.yaml")
    return mapping[key]


def _resolve(path_str: str) -> Path:
    path = Path(path_str)
    return path if path.is_absolute() else PROJECT_ROOT / path


def _resolve_db_url(url: str) -> str:
    """Make relative SQLite paths project-relative so the app works from any cwd."""
    prefix = "sqlite:///"
    if url.startswith(prefix) and not url.startswith(prefix + "/"):
        rel = url[len(prefix) :]
        if rel and rel != ":memory:" and not Path(rel).is_absolute():
            return prefix + (PROJECT_ROOT / rel).as_posix()
    return url


def _env_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def load_settings(path: Path | None = None) -> Settings:
    """Parse settings.yaml and overlay environment variables."""
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    settings_path = path or DEFAULT_SETTINGS_PATH
    if not settings_path.exists():
        raise ConfigError(f"Settings file not found: {settings_path}")
    raw = yaml.safe_load(settings_path.read_text(encoding="utf-8")) or {}

    app_cfg = _require(raw, "app", "root")
    storage_cfg = _require(raw, "storage", "root")
    http_cfg = _require(raw, "http", "root")

    default_state = str(_require(app_cfg, "default_state", "app")).upper()
    if len(default_state) != 2:
        raise ConfigError("app.default_state must be a two-letter USPS state code")

    database_url = os.getenv("DATABASE_URL") or _require(storage_cfg, "database_url", "storage")
    mimic_dir = os.getenv("MIMIC_DATA_DIR")
    storage_root = os.getenv("HCI_STORAGE_ROOT")  # relocates raw/clean/reference (tests, alt disks)
    if storage_root:
        root = Path(storage_root)
        raw_dir, clean_dir, reference_dir = root / "raw", root / "clean", root / "reference"
    else:
        raw_dir = _resolve(_require(storage_cfg, "raw_dir", "storage"))
        clean_dir = _resolve(_require(storage_cfg, "clean_dir", "storage"))
        reference_dir = _resolve(_require(storage_cfg, "reference_dir", "storage"))

    return Settings(
        title=str(app_cfg.get("title", "Healthcare Intelligence")),
        default_state=default_state,
        cache_ttl_seconds=int(app_cfg.get("cache_ttl_seconds", 3600)),
        storage=StorageConfig(
            database_url=_resolve_db_url(database_url),
            raw_dir=raw_dir,
            clean_dir=clean_dir,
            reference_dir=reference_dir,
        ),
        http=HttpConfig(
            timeout_seconds=float(http_cfg.get("timeout_seconds", 60)),
            max_retries=int(http_cfg.get("max_retries", 4)),
            backoff_base_seconds=float(http_cfg.get("backoff_base_seconds", 1.0)),
            backoff_max_seconds=float(http_cfg.get("backoff_max_seconds", 30.0)),
            min_interval_seconds=float(http_cfg.get("min_interval_seconds", 0.25)),
            user_agent=str(http_cfg.get("user_agent", "HealthcareIntelligence/1.0")),
        ),
        cdc=_require(raw, "cdc", "root"),
        cms=_require(raw, "cms", "root"),
        clinicaltrials=_require(raw, "clinicaltrials", "root"),
        census=_require(raw, "census", "root"),
        assistant=raw.get("assistant", {}),
        mimic_enabled=bool(raw.get("mimic", {}).get("enabled", False)) or _env_flag("HCI_ENABLE_MIMIC"),
        mimic_data_dir=Path(mimic_dir) if mimic_dir else None,
        read_only=_env_flag("HCI_READ_ONLY"),
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY") or None,
        socrata_app_token=os.getenv("SOCRATA_APP_TOKEN") or None,
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings singleton."""
    return load_settings()
