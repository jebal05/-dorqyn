"""Suivi public : relit les bougies d'après chaque plan et calcule l'issue."""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone

from app.copy import DISCLAIMER, OUTCOME_NOTE
from app.data.base import PriceFeed
from app.engine.outcomes import resolve_outcome, summarize
from app.engine.rules import analyze
from app.engine.timeframes import EXPIRY_BARS, USER_TIMEFRAMES, higher_timeframe, timeframe_delta
from app.services.chat import ChatService
from app.store.journal import Journal

log = logging.getLogger("dorqyn.track")

# Un plan toutes les 8 bougies, sur deux unités, sans retirer les perdants.
SAMPLE_TIMEFRAMES = ("H1", "M15")
SAMPLE_WINDOWS = 10
SAMPLE_RISK_EUR = 50.0
SAMPLE_R = 2.0
SAMPLE_EURUSD = 1.087


class TrackRecord:
    def __init__(self, journal: Journal, chat: ChatService) -> None:
        self.journal = journal
        self.chat = chat
        self._lock = threading.Lock()

    def refresh(self) -> int:
        """Met à jour les plans encore ouverts. Retourne le nombre d'issues devenues définitives."""
        feed = self._live_feed()
        if feed is None:
            return 0
        updated = 0
        cache: dict[str, list] = {}
        now = datetime.now(timezone.utc)
        for row in self.journal.unresolved():
            follow = _parse_dt(row.get("follow_until"))
            opened = _parse_dt(row["created_at"])
            if follow is None or opened is None:
                continue
            timeframe = row["timeframe"]
            if timeframe not in cache:
                try:
                    cache[timeframe] = feed.candles("XAUUSD", timeframe, 1500)
                except Exception as exc:
                    log.warning("suivi %s impossible: %s", timeframe, exc)
                    cache[timeframe] = []
            outcome = resolve_outcome(
                direction=row["direction"],
                order_type=row["order_type"],
                entry=row["entry"],
                stop_loss=row["stop_loss"],
                take_profit=row["take_profit"],
                r_multiple=row["r_multiple"],
                opened_at=opened,
                follow_until=follow,
                candles=cache[timeframe],
                now=now,
            )
            if (
                outcome.code == row.get("outcome")
                and outcome.r_result == row.get("r_result")
                and outcome.note == row.get("outcome_note")
            ):
                continue
            resolved_at = now if outcome.code != "en_cours" else None
            self.journal.set_outcome(
                row["id"],
                outcome=outcome.code,
                r_result=outcome.r_result,
                note=outcome.note,
                resolved_at=resolved_at,
            )
            if outcome.code != "en_cours":
                updated += 1
        return updated

    def ensure_sample(self) -> None:
        """Construit une fois l'échantillon historique sur le flux réel."""
        with self._lock:
            if self.journal.count_origin("echantillon") >= 8:
                return
            feed = self._live_feed()
            if feed is None:
                return
            if self.journal.count_origin("echantillon"):
                self.journal.delete_origin("echantillon")
            self._build_sample(feed)

    def payload(self) -> dict:
        rows = self.journal.public()
        return {
            "rows": [_public_row(row) for row in rows],
            "stats": summarize(rows),
            "disclaimer": DISCLAIMER,
            "method": OUTCOME_NOTE,
            "sample_note": (
                "Chat : plans demandés dans l'application. "
                "Échantillon : un plan toutes les 8 bougies sur l'historique récent du flux, "
                "lot indicatif pour 50 € de risque, sans retirer les plans perdants. "
                "Les taux décrivent ce passé. Ils ne disent rien de la suite."
            ),
        }

    def _live_feed(self) -> PriceFeed | None:
        current = self.chat.current_feed()
        if current is not None and not current.is_demo:
            return current
        for feed in self.chat.feeds:
            if feed.is_demo:
                continue
            try:
                candles = feed.candles("XAUUSD", "H1", 40)
            except Exception as exc:
                log.warning("flux %s écarté pour le suivi: %s", feed.name, exc)
                continue
            if len(candles) >= 20:
                return feed
        return None

    def _build_sample(self, feed: PriceFeed) -> None:
        now = datetime.now(timezone.utc)
        for timeframe in SAMPLE_TIMEFRAMES:
            if timeframe not in USER_TIMEFRAMES:
                continue
            try:
                signal = feed.candles("XAUUSD", timeframe, 1500)
                context = feed.candles("XAUUSD", higher_timeframe(timeframe), 400)
            except Exception as exc:
                log.warning("échantillon %s ignoré: %s", timeframe, exc)
                continue
            delta = timeframe_delta(timeframe)
            closed = [c for c in signal if c.time + delta <= now]
            if len(closed) < 80 + EXPIRY_BARS:
                continue
            last = len(closed) - 1 - EXPIRY_BARS
            indexes = list(range(last, 60, -EXPIRY_BARS))[:SAMPLE_WINDOWS]
            for index in indexes:
                asof = closed[index].time + delta
                higher = [c for c in context if c.time + timeframe_delta(higher_timeframe(timeframe)) <= asof]
                window = closed[index + 1 : index + 1 + EXPIRY_BARS]
                try:
                    plan = analyze(
                        closed[: index + 1],
                        higher,
                        timeframe=timeframe,
                        risk_eur=SAMPLE_RISK_EUR,
                        r_multiple=SAMPLE_R,
                        eurusd=SAMPLE_EURUSD,
                        contract=100.0,
                        now=asof,
                        source_label=feed.label,
                        is_demo=False,
                    )
                except Exception as exc:
                    log.warning("plan historique ignoré: %s", exc)
                    continue
                payload = plan.to_dict()
                follow = asof + delta * EXPIRY_BARS
                payload["expiry"] = follow.isoformat()
                outcome = resolve_outcome(
                    direction=plan.direction,
                    order_type=plan.order_type,
                    entry=plan.entry,
                    stop_loss=plan.stop_loss,
                    take_profit=plan.take_profit,
                    r_multiple=plan.r_multiple,
                    opened_at=asof,
                    follow_until=follow,
                    candles=window,
                    now=now,
                )
                self.journal.add_analysis(
                    "public",
                    payload,
                    created_at=asof,
                    origin="echantillon",
                    outcome=outcome.code,
                    r_result=outcome.r_result,
                    outcome_note=outcome.note,
                )


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.replace("Z", "+00:00")
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _public_row(row: dict) -> dict:
    shown = dict(row)
    shown.pop("id", None)
    return shown
