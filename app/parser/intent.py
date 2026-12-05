"""Lecture du message. Règles d'abord, crochet pour un LLM plus tard.

Aucun modèle payant n'est appelé tant que LLM_PARSER_URL n'est pas défini.
"""

from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass

import httpx

from app.engine.timeframes import DEFAULT_TIMEFRAME, USER_TIMEFRAMES
from app.markets.registry import MarketRegistry, default_registry

# Les motifs les plus longs sont testés tels quels ; si plusieurs unités
# sont citées, la dernière dans la phrase l'emporte.
_TF_PATTERNS: tuple[tuple[str, str], ...] = (
    ("M15", r"\bm\s*15\b|\b15\s*(?:m|mn|min(?:utes?)?)\b|\bquinze\s+minutes?\b"),
    ("M30", r"\bm\s*30\b|\b30\s*(?:m|mn|min(?:utes?)?)\b|\btrente\s+minutes?\b"),
    ("M5", r"\bm\s*5\b|\b5\s*(?:m|mn|min(?:utes?)?)\b|\bcinq\s+minutes?\b"),
    ("M1", r"\bm\s*1\b|\b1\s*(?:m|mn|min(?:ute)?)\b|\bune\s+minute\b"),
    ("H4", r"\bh\s*4\b|\b4\s*h(?:eures?)?\b|\bquatre\s+heures?\b"),
    ("H1", r"\bh\s*1\b|\b1\s*h(?:eure)?\b|\bune\s+heure\b|\bhoraire\b"),
    ("D1", r"\bd\s*1\b|\bjournaliere?\b|\bquotidien(?:ne)?\b|\bdaily\b"),
)

_ENTRY_WORDS = re.compile(
    r"\b(entree|idee|analyser?|plan|setup|signal|trade|achat|vente|acheter|vendre|"
    r"position|ordre|long|short)\b"
)

_RISK = re.compile(
    r"risque(?:\s+de)?\s+(\d+(?:[.,]\d+)?)\s*(%|€|eur(?:os)?)?"
    r"|(\d+(?:[.,]\d+)?)\s*(%|€|eur(?:os)?)\s+de\s+risque"
)
_CAPITAL = re.compile(r"capital(?:\s+de)?\s+(\d+(?:[.,]\d+)?)")
_R_MULT = re.compile(r"(?<![a-z0-9])(\d+(?:[.,]\d+)?)\s*r\b|\brr\s*(\d+(?:[.,]\d+)?)")


@dataclass(frozen=True)
class Defaults:
    risk_mode: str = "eur"  # eur | percent
    risk_value: float = 50.0
    capital_eur: float | None = None
    r_multiple: float = 2.0
    eurusd: float = 1.087


@dataclass(frozen=True)
class Intent:
    kind: str  # analyse, refus, aide, clarification
    timeframe: str = DEFAULT_TIMEFRAME
    market_symbol: str = "XAUUSD"
    refused_name: str | None = None
    risk_mode: str = "eur"
    risk_value: float = 50.0
    capital_eur: float | None = None
    r_multiple: float = 2.0
    eurusd: float = 1.087
    reply: str | None = None
    timeframe_explicit: bool = True


def fold(text: str) -> str:
    text = text.lower().replace("’", "'").replace("`", "'")
    normalized = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")


def _number(raw: str) -> float:
    return float(raw.replace(",", "."))


class RuleBasedParser:
    """Parseur déterministe. Pas d'appel réseau."""

    name = "rules"

    def __init__(self, registry: MarketRegistry | None = None) -> None:
        self.registry = registry or default_registry()

    def parse(self, text: str, defaults: Defaults) -> Intent:
        folded = fold(text.strip())
        refused = self._refused_market(folded)
        if refused:
            return Intent(
                kind="refus",
                refused_name=refused,
                reply=(
                    f"Je ne couvre que l'or (XAUUSD) pour l'instant. "
                    f"{refused.capitalize() if refused[:1].islower() else refused} "
                    f"n'est pas disponible. "
                    f"Je peux préparer une idée de trade sur l'or, par exemple en H1 ou en M15."
                ),
                risk_mode=defaults.risk_mode,
                risk_value=defaults.risk_value,
                capital_eur=defaults.capital_eur,
                r_multiple=defaults.r_multiple,
                eurusd=defaults.eurusd,
            )

        timeframe = self._timeframe(folded)
        timeframe_explicit = timeframe is not None
        asks_entry = bool(_ENTRY_WORDS.search(folded)) or self._mentions_gold(folded)
        if timeframe is None and not asks_entry:
            return Intent(
                kind="aide",
                reply=(
                    "Demande une idée de trade sur l'or. Par exemple : "
                    "« donne-moi une entrée en M15 » ou « une entrée H1 ». "
                    "Je lis les bougies et je réponds par un plan d'analyse. Aucun ordre n'est envoyé."
                ),
                risk_mode=defaults.risk_mode,
                risk_value=defaults.risk_value,
                capital_eur=defaults.capital_eur,
                r_multiple=defaults.r_multiple,
                eurusd=defaults.eurusd,
            )

        risk_mode, risk_value = self._risk(folded, defaults)
        capital = self._capital(folded, defaults.capital_eur)
        r_multiple = self._r(folded, defaults.r_multiple)
        if r_multiple < 0.5 or r_multiple > 10:
            r_multiple = min(10.0, max(0.5, r_multiple))
        if risk_value <= 0:
            return Intent(
                kind="clarification",
                timeframe=timeframe or DEFAULT_TIMEFRAME,
                reply="Le risque doit être un montant positif. Exemple : « risque 50 € ».",
                risk_mode=risk_mode,
                risk_value=defaults.risk_value,
                capital_eur=capital,
                r_multiple=r_multiple,
                eurusd=defaults.eurusd,
            )
        if risk_mode == "percent" and (capital is None or capital <= 0):
            return Intent(
                kind="clarification",
                timeframe=timeframe or DEFAULT_TIMEFRAME,
                reply=(
                    "Pour un risque en pourcentage, indique aussi le capital. "
                    "Exemple : « capital 10 000, risque 1 % »."
                ),
                risk_mode=risk_mode,
                risk_value=risk_value,
                capital_eur=capital,
                r_multiple=r_multiple,
                eurusd=defaults.eurusd,
            )
        return Intent(
            kind="analyse",
            timeframe=timeframe or DEFAULT_TIMEFRAME,
            timeframe_explicit=timeframe_explicit,
            market_symbol="XAUUSD",
            risk_mode=risk_mode,
            risk_value=risk_value,
            capital_eur=capital,
            r_multiple=r_multiple,
            eurusd=defaults.eurusd,
        )

    def _timeframe(self, folded: str) -> str | None:
        found: list[tuple[int, str]] = []
        for name, pattern in _TF_PATTERNS:
            for match in re.finditer(pattern, folded):
                found.append((match.start(), name))
        if not found:
            return None
        found.sort(key=lambda item: item[0])
        chosen = found[-1][1]
        if chosen not in USER_TIMEFRAMES:
            return None
        return chosen

    def _mentions_gold(self, folded: str) -> bool:
        return any(
            re.search(rf"\b{re.escape(alias)}\b", folded)
            for alias in ("xauusd", "xau", "gold", "or")
        )

    def _refused_market(self, folded: str) -> str | None:
        hits: list[tuple[int, str]] = []
        for market in self.registry.markets:
            if market.enabled:
                continue
            for alias in market.aliases:
                if " " in alias or "'" in alias:
                    idx = folded.find(alias)
                    if idx >= 0:
                        hits.append((idx, market.name))
                else:
                    match = re.search(rf"\b{re.escape(alias)}\b", folded)
                    if match:
                        hits.append((match.start(), market.name))
        if not hits:
            return None
        hits.sort(key=lambda item: item[0])
        return hits[0][1]

    def _risk(self, folded: str, defaults: Defaults) -> tuple[str, float]:
        found: list[tuple[int, str, float]] = []
        for match in _RISK.finditer(folded):
            if match.group(1):
                number, unit = match.group(1), match.group(2) or ""
            else:
                number, unit = match.group(3), match.group(4) or ""
            mode = "percent" if unit == "%" else "eur"
            found.append((match.start(), mode, _number(number)))
        if not found:
            return defaults.risk_mode, defaults.risk_value
        _, mode, value = found[-1]
        return mode, value

    def _capital(self, folded: str, fallback: float | None) -> float | None:
        found = list(_CAPITAL.finditer(folded))
        if not found:
            return fallback
        return _number(found[-1].group(1))

    def _r(self, folded: str, fallback: float) -> float:
        found: list[tuple[int, float]] = []
        for match in _R_MULT.finditer(folded):
            raw = match.group(1) or match.group(2)
            found.append((match.start(), _number(raw)))
        if not found:
            return fallback
        return found[-1][1]


class LlmIntentParser:
    """Crochet optionnel.

    Si LLM_PARSER_URL est défini, un POST JSON {"text": "..."} est tenté.
    La réponse doit contenir timeframe, et éventuellement risk_value,
    risk_mode, r_multiple, capital_eur. Tout échec retombe sur les règles.
    Le jeton LLM_PARSER_TOKEN n'est jamais journalisé.
    """

    name = "llm"

    def __init__(self, url: str, token: str | None, fallback: RuleBasedParser) -> None:
        self.url = url
        self.token = token
        self.fallback = fallback

    def parse(self, text: str, defaults: Defaults) -> Intent:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        try:
            response = httpx.post(
                self.url,
                json={"text": text},
                headers=headers,
                timeout=8.0,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return self.fallback.parse(text, defaults)
        if not isinstance(payload, dict):
            return self.fallback.parse(text, defaults)
        # On ne fait confiance au modèle que pour l'unité et le risque.
        # Le marché refusé et l'or restent décidés par les règles.
        base = self.fallback.parse(text, defaults)
        if base.kind != "analyse":
            return base
        tf = str(payload.get("timeframe") or "").upper()
        if tf in USER_TIMEFRAMES:
            base = Intent(
                kind="analyse",
                timeframe=tf,
                market_symbol="XAUUSD",
                risk_mode=base.risk_mode,
                risk_value=base.risk_value,
                capital_eur=base.capital_eur,
                r_multiple=base.r_multiple,
                eurusd=base.eurusd,
            )
        return base


def build_parser(registry: MarketRegistry | None = None) -> RuleBasedParser | LlmIntentParser:
    rules = RuleBasedParser(registry)
    url = os.environ.get("LLM_PARSER_URL", "").strip()
    if not url:
        return rules
    token = os.environ.get("LLM_PARSER_TOKEN", "").strip() or None
    return LlmIntentParser(url, token, rules)
