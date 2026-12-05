#!/usr/bin/env python3
"""Boucle de test de charge Dorqyn. Analyse seulement : aucun ordre, aucun courtier, pas de paper BTC."""

from __future__ import annotations

import json
import logging
import os
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Pas de parseur LLM, pas de MetaApi.
os.environ.setdefault("DATA_SOURCE", "yahoo")
os.environ.pop("LLM_PARSER_URL", None)
os.environ.pop("LLM_PARSER_TOKEN", None)
os.environ.pop("METAAPI_TOKEN", None)

from app.engine.rules import analyze  # noqa: E402
from app.engine.timeframes import higher_timeframe  # noqa: E402
from stress.db import StressJournal  # noqa: E402
from stress.markets import (  # noqa: E402
    FETCH_TTL_SEC,
    PLAN_EVERY_MIN,
    due_timeframes,
    open_markets,
)
from stress.outcomes_r import resolve_r  # noqa: E402
from stress.yahoo_cache import CachedYahoo  # noqa: E402

VAR = ROOT / "var"
LOG_PATH = Path(os.environ.get("STRESS_LOG", VAR / "stress.log"))
DB_PATH = Path(os.environ.get("STRESS_DB", VAR / "stress_journal.sqlite"))
HEARTBEAT = Path(os.environ.get("STRESS_HEARTBEAT", VAR / "stress.heartbeat"))
STATE_PATH = VAR / "stress_state.json"
RISK_EUR = 50.0
R_MULTIPLE = 2.0  # objectif du plan ; on mesure aussi 3R
EURUSD_RATE = 1.087

log = logging.getLogger("dorqyn.stress")


def _setup_log() -> None:
    VAR.mkdir(parents=True, exist_ok=True)
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    fmt = "%(asctime)s %(levelname)s %(name)s %(message)s"
    # Le watchdog redirige stdout vers stress.log : un seul flux, pas de lignes en double.
    logging.basicConfig(level=logging.INFO, format=fmt, handlers=[logging.StreamHandler(sys.stdout)])


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.replace("Z", "+00:00")
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _load_state() -> dict:
    if not STATE_PATH.exists():
        return {"last_plan": {}}
    try:
        return json.loads(STATE_PATH.read_text())
    except Exception:
        return {"last_plan": {}}


def _save_state(state: dict) -> None:
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False))


def _heartbeat(extra: dict) -> None:
    payload = {"ts": datetime.now(timezone.utc).isoformat(), "pid": os.getpid(), **extra}
    HEARTBEAT.write_text(json.dumps(payload, ensure_ascii=False))


def _refresh(journal: StressJournal, feed: CachedYahoo) -> int:
    updated = 0
    cache: dict[tuple[str, str], list] = {}
    now = datetime.now(timezone.utc)
    for row in journal.unresolved():
        follow = _parse_dt(row.get("follow_until"))
        opened = _parse_dt(row["created_at"])
        if follow is None or opened is None:
            continue
        symbol = row["symbol"]
        tf = row["timeframe"]
        key = (symbol, tf)
        if key not in cache:
            try:
                # symbole interne -> yahoo : stocké dans le payload ou via markets
                yahoo = (json.loads(row["payload"]).get("yahoo_symbol") if row.get("payload") else None)
                if not yahoo:
                    from stress.markets import market_by_symbol
                    yahoo = market_by_symbol(symbol).yahoo
                cache[key] = feed.candles(yahoo, tf, 1500)
            except Exception as exc:
                log.warning("suivi %s %s impossible: %s", symbol, tf, exc)
                cache[key] = []
        outcome = resolve_r(
            direction=row["direction"],
            order_type=row["order_type"],
            entry=row["entry"],
            stop_loss=row["stop_loss"],
            take_profit=row["take_profit"],
            r_multiple=row["r_multiple"],
            opened_at=opened,
            follow_until=follow,
            candles=cache[key],
            now=now,
        )
        journal.set_outcome(
            row["id"],
            {
                "outcome": outcome.code,
                "r_result": outcome.r_result,
                "outcome_note": outcome.note,
                "max_r": outcome.max_r,
                "hit_2r": outcome.hit_2r,
                "hit_3r": outcome.hit_3r,
                "first_touch": outcome.first_touch,
                "filled": outcome.filled,
                "r_if_tp2": outcome.r_if_tp2,
                "r_if_tp3": outcome.r_if_tp3,
            },
            resolved_at=now if outcome.code != "en_cours" else None,
        )
        if outcome.code != "en_cours":
            updated += 1
    return updated


def _one_plan(feed: CachedYahoo, market, timeframe: str, now: datetime):
    signal = feed.candles(market.yahoo, timeframe, 400)
    htf = higher_timeframe(timeframe)
    context = feed.candles(market.yahoo, htf, 300)
    plan = analyze(
        signal,
        context,
        timeframe=timeframe,
        risk_eur=RISK_EUR,
        r_multiple=R_MULTIPLE,
        eurusd=EURUSD_RATE,
        contract=market.contract,
        now=now,
        source_label=f"Yahoo {market.yahoo} (test de charge, analyse seulement)",
        is_demo=False,
        market=market.symbol,
    )
    payload = plan.to_dict()
    payload["yahoo_symbol"] = market.yahoo
    payload["session"] = market.session
    return payload


def cycle(journal: StressJournal, feed: CachedYahoo, state: dict) -> dict:
    now = datetime.now(timezone.utc)
    last = {}
    raw = state.get("last_plan") or {}
    for key, stamp in raw.items():
        try:
            last[tuple(key.split("|", 1))] = _parse_dt(stamp) or now
        except Exception:
            continue

    markets = open_markets()
    skipped = [m.symbol for m in __import__("stress.markets", fromlist=["MARKETS"]).MARKETS if m not in markets]
    produced = 0
    dups = 0
    errors = 0
    for market in markets:
        tfs = due_timeframes(last, market.symbol, now)
        for tf in tfs:
            try:
                payload = _one_plan(feed, market, tf, now)
            except Exception as exc:
                errors += 1
                log.warning("plan %s %s: %s", market.symbol, tf, exc)
                last[(market.symbol, tf)] = now
                continue
            open_row = journal.open_plan(market.symbol, tf)
            is_dup = bool(open_row and journal.same_as(open_row, payload))
            journal.add_plan(payload, created_at=now, is_duplicate=is_dup)
            last[(market.symbol, tf)] = now
            if is_dup:
                dups += 1
                log.info(
                    "doublon %s %s score=%s %s entrée=%s (id ouvert=%s)",
                    market.symbol, tf, payload["score"], payload["direction"], payload["entry"],
                    open_row["id"] if open_row else "?",
                )
            else:
                produced += 1
                log.info(
                    "plan %s %s score=%s %s %s entrée=%s sl=%s tp=%s",
                    market.symbol, tf, payload["score"], payload["direction"], payload["order_type"],
                    payload["entry"], payload["stop_loss"], payload["take_profit"],
                )
    settled = 0
    try:
        settled = _refresh(journal, feed)
    except Exception as exc:
        log.warning("rafraîchissement issues: %s", exc)
    state["last_plan"] = {f"{s}|{tf}": ts.isoformat() for (s, tf), ts in last.items()}
    _save_state(state)
    counts = journal.counts()
    summary = {
        "new_unique": produced,
        "new_duplicates": dups,
        "errors": errors,
        "settled": settled,
        "open_markets": [m.symbol for m in markets],
        "closed_or_waiting": skipped,
        "db": counts,
    }
    _heartbeat(summary)
    log.info("cycle %s", json.dumps(summary, ensure_ascii=False))
    return summary


def main() -> None:
    _setup_log()
    log.info(
        "démarrage test de charge pid=%s db=%s — analyse seulement, aucun ordre. "
        "Fréquence plans: %s. Cache Yahoo: %s. BTC tout de suite, autres marchés à partir du lundi 07/12 00:00 Paris s'ils sont ouverts.",
        os.getpid(),
        DB_PATH,
        PLAN_EVERY_MIN,
        FETCH_TTL_SEC,
    )
    journal = StressJournal(str(DB_PATH))
    feed = CachedYahoo(min_gap_sec=0.6, ttl=FETCH_TTL_SEC)
    state = _load_state()
    try:
        while True:
            start = time.time()
            try:
                cycle(journal, feed, state)
            except Exception:
                log.error("cycle cassé:\n%s", traceback.format_exc())
                _heartbeat({"error": "cycle"})
            elapsed = time.time() - start
            time.sleep(max(5.0, 60.0 - elapsed))
    finally:
        feed.close()


if __name__ == "__main__":
    main()
