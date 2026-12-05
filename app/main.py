"""Dorqyn — plan d'analyse sur l'or, et suivi public des issues."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.copy import DISCLAIMER
from app.data.factory import candidate_feeds, metaapi_configured
from app.markets.registry import default_registry
from app.parser.intent import build_parser
from app.services.chat import ChatService
from app.services.track import TrackRecord
from app.store.journal import Journal

ROOT = Path(__file__).resolve().parents[1]
STATIC = Path(__file__).resolve().parent / "static"
log = logging.getLogger("dorqyn")


class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    profil_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")
    risk_mode: str = "eur"
    risk_value: float = 50
    capital_eur: float | None = None
    r_multiple: float = 2
    eurusd: float = 1.087


def create_app(journal_path: str | None = None, source: str | None = None) -> FastAPI:
    path = journal_path or os.environ.get("JOURNAL_PATH") or str(ROOT / "var" / "journal.sqlite")
    mode = (source or os.environ.get("DATA_SOURCE") or "auto").strip().lower()
    journal = Journal(path)
    service = ChatService(journal, build_parser(), candidate_feeds(mode), default_registry())
    track = TrackRecord(journal, service)

    app = FastAPI(title="Dorqyn", version="0.1.0")
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/resultats")
    def resultats_page() -> FileResponse:
        return FileResponse(STATIC / "resultats.html")

    @app.get("/sw.js")
    def service_worker() -> FileResponse:
        return FileResponse(
            STATIC / "sw.js",
            media_type="application/javascript",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/manifest.webmanifest")
    def manifest() -> FileResponse:
        return FileResponse(
            STATIC / "manifest.webmanifest",
            media_type="application/manifest+json",
        )

    @app.get("/api/statut")
    def statut() -> dict:
        feed = service.current_feed()
        return {
            "mode": mode,
            "metaapi_configured": metaapi_configured(),
            "feed": None if feed is None else feed.label,
            "demo": bool(feed and feed.is_demo),
            "market": "XAUUSD",
            "disclaimer": DISCLAIMER,
            "name": "Dorqyn",
        }

    @app.get("/api/resultats")
    def resultats() -> dict:
        try:
            track.ensure_sample()
            track.refresh()
        except Exception as exc:
            log.warning("suivi public incomplet: %s", exc)
        return track.payload()

    @app.post("/api/chat")
    def chat(body: ChatIn) -> dict:
        if body.risk_mode not in {"eur", "percent"}:
            raise HTTPException(status_code=422, detail="Mode de risque invalide.")
        text = body.text.strip()
        if not text:
            raise HTTPException(status_code=422, detail="Message vide.")
        return service.ask(
            text=text,
            profil_id=body.profil_id,
            risk_mode=body.risk_mode,
            risk_value=body.risk_value,
            capital_eur=body.capital_eur,
            r_multiple=body.r_multiple,
            eurusd=body.eurusd,
        )

    @app.get("/api/conversation")
    def conversation(profil_id: str = Query(pattern=r"^[A-Za-z0-9_-]{8,64}$")) -> dict:
        return {"messages": journal.messages(profil_id)}

    @app.get("/api/journal")
    def analyses(profil_id: str = Query(pattern=r"^[A-Za-z0-9_-]{8,64}$")) -> dict:
        return {"analyses": journal.analyses(profil_id)}

    return app


app = create_app()


def _quiet_logs() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")


_quiet_logs()
