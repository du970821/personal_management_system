from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from ..config import get_settings
from ..db import get_engine
from ..serializers import iso

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    settings = get_settings()
    now = datetime.now(timezone.utc)
    base = {
        "version": settings.app_version,
        "commit": settings.git_commit,
        "time": iso(now),
    }
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok", "db": "ok", **base}
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "error", "db": "error", **base},
        )
