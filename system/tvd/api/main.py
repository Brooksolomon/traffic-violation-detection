"""The web server: the review API, the job API and the built dashboard, on one port.

  TVD_DEVICE=mps uvicorn tvd.api.main:app --port 8000     # then open http://127.0.0.1:8000

  /api/v1/jobs...        upload a video, follow its progress, fetch its results   (api/jobs.py)
  /api/v1/violations...  review queue, decisions, export, statistics             (api/review.py)
  /                      the dashboard, when web/dist exists (cd web && npm run build)
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .jobs import router as jobs_router
from .review import router as review_router

app = FastAPI(title="TVD API", version="0.1")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(jobs_router)
app.include_router(review_router)

_WEB = Path(__file__).resolve().parents[2] / "web" / "dist"
if _WEB.exists():  # mounted last, so it only serves paths the API did not claim
    app.mount("/", StaticFiles(directory=_WEB, html=True), name="web")
