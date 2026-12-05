"""Chat, journal public, et absence d'envoi d'ordre."""

from fastapi.testclient import TestClient

from app.engine.indicators import Candle
from app.main import create_app
from datetime import datetime, timedelta, timezone


PROFIL = "abcd1234efgh5678"


def client(tmp_path):
    app = create_app(journal_path=str(tmp_path / "journal.sqlite"), source="demo")
    return TestClient(app)


def test_h1_demo_plan_is_scored_and_public(tmp_path):
    api = client(tmp_path)
    response = api.post(
        "/api/chat",
        json={"text": "une entrée H1 ?", "profil_id": PROFIL, "risk_value": 50, "r_multiple": 2},
    )
    assert response.status_code == 200
    body = response.json()
    plan = body["assistant"]["plan"]
    assert body["kind"] == "plan"
    assert plan["timeframe"] == "H1"
    assert plan["score"] == "A"
    assert plan["is_demo"] is True
    assert "conseil" not in body["disclaimer"].lower()
    assert "plan d'analyse" in body["disclaimer"]

    public = api.get("/api/resultats").json()
    assert public["rows"][0]["score"] == "A"
    assert public["rows"][0]["timeframe"] == "H1"
    assert public["rows"][0]["outcome"] == "non_suivi"
    assert public["stats"]["by_score"]["A"]["non_suivi"] == 1
    assert public["stats"]["by_score"]["A"]["decided"] == 0
    assert public["stats"]["by_score"]["A"]["win_rate"] is None


def test_m15_is_accepted_and_bitcoin_is_not(tmp_path):
    api = client(tmp_path)
    m15 = api.post("/api/chat", json={"text": "donne-moi une entrée sur l'or en M15", "profil_id": PROFIL})
    assert m15.json()["assistant"]["plan"]["timeframe"] == "M15"
    refused = api.post("/api/chat", json={"text": "entrée bitcoin", "profil_id": PROFIL})
    assert refused.json()["kind"] == "refus"
    assert refused.json()["assistant"]["plan"] is None
    rows = api.get("/api/resultats").json()["rows"]
    assert len(rows) == 1
    assert rows[0]["timeframe"] == "M15"


def test_percent_risk_uses_capital(tmp_path):
    api = client(tmp_path)
    response = api.post(
        "/api/chat",
        json={
            "text": "entrée h1 risque 1%",
            "profil_id": PROFIL,
            "capital_eur": 10000,
            "risk_mode": "eur",
            "risk_value": 50,
        },
    )
    plan = response.json()["assistant"]["plan"]
    assert plan["risk_eur_requested"] == 100


def test_no_order_route(tmp_path):
    api = client(tmp_path)
    paths = api.get("/openapi.json").json()["paths"]
    blob = " ".join(paths)
    assert "order" not in blob
    assert "/api/chat" in paths
    assert "/api/resultats" in paths


def test_refresh_reads_later_candles(tmp_path, monkeypatch):
    """Un plan réel est noté TP quand une bougie ultérieure touche l'objectif."""
    from app.services.track import TrackRecord
    from app.store.journal import Journal

    journal = Journal(str(tmp_path / "j.sqlite"))
    opened = datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc)
    plan = {
        "timeframe": "H1",
        "score": "C",
        "score_label": "Faible",
        "direction": "achat",
        "direction_label": "Achat",
        "order_type": "marché",
        "order_label": "Au marché",
        "entry": 100.0,
        "stop_loss": 99.0,
        "take_profit": 102.0,
        "r_multiple": 2.0,
        "sl_distance": 1.0,
        "lot": 0.05,
        "risk_eur": 46.0,
        "risk_eur_requested": 50.0,
        "expiry": (opened + timedelta(hours=8)).isoformat(),
        "reason": "Idée à étudier.",
        "trend": "achat",
        "trend_label": "Haussière",
        "ema50": 90.0,
        "level_label": "Clôture",
        "confluences": [],
        "missing": [],
        "source_label": "test",
        "is_demo": False,
        "warnings": [],
        "eurusd": 1.087,
        "market": "XAUUSD",
        "higher_timeframe": "H4",
    }
    journal.add_analysis("public", plan, created_at=opened, origin="chat", outcome="en_cours")

    class Feed:
        name = "fake"
        label = "test"
        is_demo = False

        def candles(self, symbol, timeframe, limit=300):
            return [
                Candle(opened + timedelta(hours=1), 100, 101, 99.5, 100.5),
                Candle(opened + timedelta(hours=2), 100.5, 102.5, 100, 102.2),
            ]

    class Chat:
        current_feed = lambda self: Feed()
        feeds = [Feed()]

    track = TrackRecord(journal, Chat())
    assert track.refresh() == 1
    row = journal.public()[0]
    assert row["outcome"] == "tp"
    assert row["r_result"] == 2.0
    stats = track.payload()["stats"]["by_score"]["C"]
    assert stats["win_rate"] == 1
    assert stats["avg_r"] == 2
