"""Application configuration loaded from .env and environment variables."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent


def _parse_bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_csv(value: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in value.split(",") if item.strip())


def _resolve_path(raw_path: str) -> str:
    p = Path(raw_path)
    return str(p if p.is_absolute() else BASE_DIR / p)


@dataclass(frozen=True)
class Settings:
    app_title: str
    app_version: str
    app_env: str
    host: str
    port: int
    jobs_data_path: str
    cors_origins: tuple[str, ...]
    api_key: str | None
    require_api_key: bool


def get_settings(env_file: Path | None = None) -> Settings:
    """Load environment variables from .env (if present) and build Settings."""
    target_env = env_file or (BASE_DIR / ".env")
    if target_env.exists():
        load_dotenv(target_env, override=False)

    raw_data_path = os.getenv("JOBS_DATA_PATH") or str(BASE_DIR / "data" / "jobs.json")
    return Settings(
        app_title=os.getenv("APP_TITLE", "Job Feed API"),
        app_version=os.getenv("APP_VERSION", "1.0.0"),
        app_env=os.getenv("APP_ENV", "development"),
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        jobs_data_path=_resolve_path(raw_data_path),
        cors_origins=_parse_csv(os.getenv("CORS_ORIGINS", "")),
        api_key=os.getenv("API_KEY") or None,
        require_api_key=_parse_bool(os.getenv("REQUIRE_API_KEY", "false")),
    )
