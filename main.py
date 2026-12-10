"""FastAPI application exposing the job feed search endpoint with mtime caching."""
import os
import secrets
import threading
from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from jobfeed.config import Settings, get_settings
from jobfeed.feed import load, normalize_city, search

FRONTEND_DIR = Path(__file__).resolve().parent / "frontend"


class JobFeedCache:
    """Thread-safe in-memory cache invalidated when data file mtime changes."""

    def __init__(self, data_path: str):
        self.data_path = data_path
        self._lock = threading.Lock()
        self._mtime: Optional[float] = None
        self._jobs: list[dict] = []
        self._query_cache: dict[tuple[Optional[str], Optional[str], bool], list[dict]] = {}

    @property
    def mtime(self) -> Optional[float]:
        with self._lock:
            return self._mtime

    def _reload_if_stale(self) -> bool:
        try:
            current_mtime = os.path.getmtime(self.data_path)
        except OSError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Job feed data file unavailable",
            ) from exc

        if self._mtime is None or current_mtime != self._mtime:
            self._jobs = load(self.data_path)
            self._mtime = current_mtime
            self._query_cache.clear()
            return True
        return False

    def query(
        self,
        city: Optional[str] = None,
        q: Optional[str] = None,
        fresher_only: bool = True,
    ) -> tuple[list[dict], bool]:
        norm_city = normalize_city(city).lower() if city and city.strip() else None
        norm_q = " ".join(q.split()).lower() if q and q.strip() else None
        cache_key = (norm_city, norm_q, fresher_only)

        with self._lock:
            reloaded = self._reload_if_stale()
            if not reloaded and cache_key in self._query_cache:
                return list(self._query_cache[cache_key]), True

            results = search(
                self._jobs,
                city=city,
                role_contains=q,
                fresher_only=fresher_only,
            )
            self._query_cache[cache_key] = results
            return list(results), False

    def force_refresh(self) -> tuple[int, Optional[float]]:
        with self._lock:
            self._mtime = None
            self._reload_if_stale()
            return len(self._jobs), self._mtime


def _verify_api_key(expected_key: Optional[str], provided_key: Optional[str]) -> None:
    if not expected_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="API key is not configured on the server",
        )
    if not provided_key or not secrets.compare_digest(provided_key, expected_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
        )


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    cfg = settings or get_settings()
    application = FastAPI(title=cfg.app_title, version=cfg.app_version)
    application.state.settings = cfg
    application.state.cache = JobFeedCache(cfg.jobs_data_path)

    if cfg.cors_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=list(cfg.cors_origins),
            allow_methods=["GET", "POST"],
            allow_headers=["*"],
        )

    def require_jobs_auth(x_api_key: Optional[str] = Header(default=None)) -> None:
        if cfg.require_api_key:
            _verify_api_key(cfg.api_key, x_api_key)

    def require_admin_auth(x_api_key: Optional[str] = Header(default=None)) -> None:
        _verify_api_key(cfg.api_key, x_api_key)

    @application.get("/")
    def root():
        return {
            "service": cfg.app_title,
            "version": cfg.app_version,
            "env": cfg.app_env,
            "endpoints": {"jobs": "/jobs", "health": "/health", "refresh": "/cache/refresh"},
        }

    @application.get("/health")
    def health():
        return {"status": "ok", "cached_mtime": application.state.cache.mtime}

    @application.get("/jobs", dependencies=[Depends(require_jobs_auth)])
    @application.get("/api/jobs", dependencies=[Depends(require_jobs_auth)], include_in_schema=False)
    def get_jobs(
        response: Response,
        city: Optional[str] = Query(default=None, description="Filter by city name or alias"),
        q: Optional[str] = Query(default=None, description="Case-insensitive substring in job title"),
        fresher_only: bool = Query(default=True, description="Include only fresher-eligible roles (<= 1 yr)"),
    ):
        results, cache_hit = application.state.cache.query(
            city=city,
            q=q,
            fresher_only=fresher_only,
        )
        response.headers["X-Cache"] = "HIT" if cache_hit else "MISS"
        return results

    @application.post("/cache/refresh", dependencies=[Depends(require_admin_auth)])
    def refresh_cache():
        count, mtime = application.state.cache.force_refresh()
        return {"status": "refreshed", "count": count, "mtime": mtime}

    if FRONTEND_DIR.is_dir():
        application.mount("/ui", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")

    return application


app = create_app()

if __name__ == "__main__":
    _cfg = app.state.settings
    uvicorn.run(
        "main:app",
        host=_cfg.host,
        port=_cfg.port,
        reload=_cfg.app_env == "development",
    )
