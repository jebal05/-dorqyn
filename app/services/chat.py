"""Transforme une phrase en plan, et garde le journal."""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone

from app.copy import DISCLAIMER
from app.data.base import FeedError, PriceFeed
from app.engine.rules import analyze
from app.engine.timeframes import higher_timeframe
from app.markets.registry import MarketRegistry
from app.parser.intent import Defaults, Intent, RuleBasedParser, LlmIntentParser
from app.store.journal import Journal
from app.textfmt import fr_price, fr_r, paris_stamp

log = logging.getLogger("dorqyn.chat")


class ChatService:
    def __init__(
        self,
        journal: Journal,
        parser: RuleBasedParser | LlmIntentParser,
        feeds: list[PriceFeed],
        registry: MarketRegistry,
    ) -> None:
        self.journal = journal
        self.parser = parser
        self.feeds = feeds
        self.registry = registry
        self._feed: PriceFeed | None = None
        self._lock = threading.Lock()

    def current_feed(self) -> PriceFeed | None:
        return self._feed

    def ask(
        self,
        *,
        text: str,
        profil_id: str,
        risk_mode: str,
        risk_value: float,
        capital_eur: float | None,
        r_multiple: float,
        eurusd: float,
    ) -> dict:
        now = datetime.now(timezone.utc)
        if eurusd < 0.5 or eurusd > 2:
            return self._speak(
                profil_id,
                text,
                "Le taux EURUSD doit être entre 0,50 et 2.",
                "clarification",
                now,
            )
        if risk_value <= 0:
            return self._speak(
                profil_id,
                text,
                "Indique un risque positif, en euros ou en pourcentage du capital.",
                "clarification",
                now,
            )
        defaults = Defaults(
            risk_mode=risk_mode,
            risk_value=risk_value,
            capital_eur=capital_eur,
            r_multiple=r_multiple,
            eurusd=eurusd,
        )
        intent = self.parser.parse(text, defaults)
        if intent.kind != "analyse":
            return self._speak(profil_id, text, intent.reply or "", intent.kind, now)

        market = self.registry.get(intent.market_symbol)
        risk_eur = _risk_eur(intent)
        multiple = min(10.0, max(0.5, intent.r_multiple))
        try:
            signal, context, feed = self._load(intent.timeframe)
        except FeedError as exc:
            log.warning("lecture du flux impossible: %s", exc)
            return self._speak(
                profil_id,
                text,
                "Je n'arrive pas à lire les bougies pour le moment. Réessaie dans un instant.",
                "erreur",
                now,
            )
        plan = analyze(
            signal,
            context,
            timeframe=intent.timeframe,
            risk_eur=risk_eur,
            r_multiple=multiple,
            eurusd=intent.eurusd,
            contract=market.contract_size,
            now=now,
            source_label=feed.label,
            is_demo=feed.is_demo,
            market=market.symbol,
        )
        payload = plan.to_dict()
        payload["understood"] = _understood(intent, risk_eur)
        if plan.expiry:
            payload["expiry_paris"] = paris_stamp(plan.expiry)
        if abs(multiple - intent.r_multiple) > 1e-9:
            payload["warnings"] = list(payload["warnings"]) + [
                "Multiple ramené entre 0,5R et 10R."
            ]
        lead = (
            f"Idée de trade à étudier — {plan.timeframe}, score {plan.score} "
            f"({plan.score_label}), {plan.direction} {_order_short(plan.order_type)}."
        )
        if not intent.timeframe_explicit:
            lead = f"Unité non précisée, je prends {plan.timeframe}. " + lead
        if plan.risk_eur > plan.risk_eur_requested + 0.5:
            lead += (
                f" Le lot minimum porte le risque réel à {fr_price(plan.risk_eur)} €,"
                f" au-dessus des {fr_price(plan.risk_eur_requested)} € demandés."
            )
        payload["disclaimer"] = DISCLAIMER
        self.journal.add_analysis(profil_id, payload, now)
        return self._speak(profil_id, text, lead, "plan", now, plan=payload)

    def _speak(
        self,
        profil_id: str,
        user_text: str,
        reply: str,
        kind: str,
        now: datetime,
        plan: dict | None = None,
    ) -> dict:
        user = self.journal.add_message(profil_id, "user", user_text, created_at=now)
        assistant_payload = {"plan": plan} if plan else None
        assistant = self.journal.add_message(
            profil_id,
            "assistant",
            reply,
            payload=assistant_payload,
            created_at=now,
        )
        return {
            "kind": kind,
            "user": user,
            "assistant": assistant,
            "disclaimer": DISCLAIMER,
        }

    def _load(self, timeframe: str):
        htf = higher_timeframe(timeframe)
        errors: list[str] = []
        for feed in self._ordered():
            try:
                signal = feed.candles("XAUUSD", timeframe, 320)
                context = feed.candles("XAUUSD", htf, 240)
            except Exception as exc:
                errors.append(f"{feed.name}: {exc}")
                if self._feed is feed:
                    self._feed = None
                continue
            if len(signal) < 10:
                errors.append(f"{feed.name}: historique trop court")
                continue
            self._feed = feed
            return signal, context, feed
        raise FeedError(" ; ".join(errors) or "aucun flux")

    def _ordered(self) -> list[PriceFeed]:
        with self._lock:
            current = self._feed
        if current is None:
            return list(self.feeds)
        rest = [feed for feed in self.feeds if feed is not current]
        return [current, *rest]


def _risk_eur(intent: Intent) -> float:
    if intent.risk_mode == "percent":
        assert intent.capital_eur is not None
        return intent.capital_eur * intent.risk_value / 100.0
    return intent.risk_value


def _understood(intent: Intent, risk_eur: float) -> str:
    if intent.risk_mode == "percent" and intent.capital_eur:
        risk = (
            f"risque {fr_price(intent.risk_value).replace(',00', '')} % "
            f"de {fr_price(intent.capital_eur)} € ({fr_price(risk_eur)} €)"
        )
    else:
        risk = f"risque {fr_price(risk_eur)} €"
    return f"Or · {intent.timeframe} · {risk} · {fr_r(intent.r_multiple)}"


def _order_short(order_type: str) -> str:
    return {"marché": "au marché", "limite": "en limite", "stop": "en stop"}.get(
        order_type, order_type
    )
