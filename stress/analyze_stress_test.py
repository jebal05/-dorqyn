#!/usr/bin/env python3
"""Rapport markdown du test de charge Dorqyn (doublons exclus).

Usage:
  python3 stress/analyze_stress_test.py [--db PATH] [--out PATH]
"""

from __future__ import annotations

import argparse
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = Path(ROOT / "var" / "stress_journal.sqlite")
DEFAULT_OUT = Path(ROOT / "var" / "stress_report.md")


def _paris_hour(stamp: str) -> int:
    moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(PARIS).hour


def _bucket(rows: list[dict]) -> dict:
    decided = [r for r in rows if r["outcome"] in {"tp", "sl", "expire"}]
    sl = sum(1 for r in decided if r["outcome"] == "sl")
    tp = sum(1 for r in decided if r["outcome"] == "tp")
    exp = sum(1 for r in decided if r["outcome"] == "expire")
    filled = [r for r in rows if r.get("filled") == 1 or (r.get("max_r") is not None)]
    n_filled = len(filled) or 0
    hit2 = sum(1 for r in filled if r.get("hit_2r"))
    hit3 = sum(1 for r in filled if r.get("hit_3r"))
    # Espérance : uniquement les plans dont le suivi est terminé (et remplis, ou expirés sans fill = 0).
    closed_for_exp = [r for r in decided if r.get("r_if_tp2") is not None]
    def avg(key):
        vals = [float(r[key]) for r in closed_for_exp if r.get(key) is not None]
        return None if not vals else sum(vals) / len(vals)
    r_vals = [float(r["r_result"]) for r in decided if r.get("r_result") is not None]
    return {
        "plans": len(rows),
        "decided": len(decided),
        "en_cours": sum(1 for r in rows if r["outcome"] == "en_cours"),
        "tp": tp,
        "sl": sl,
        "expire": exp,
        "filled": n_filled,
        "hit_2r": hit2,
        "hit_3r": hit3,
        "pct_2r": None if n_filled == 0 else 100.0 * hit2 / n_filled,
        "pct_3r": None if n_filled == 0 else 100.0 * hit3 / n_filled,
        "win_rate_plan": None if not decided else 100.0 * tp / len(decided),
        "avg_r_plan": None if not r_vals else sum(r_vals) / len(r_vals),
        "exp_2r": avg("r_if_tp2"),
        "exp_3r": avg("r_if_tp3"),
        "avg_max_r": _avg([r.get("max_r") for r in filled]),
    }


def _avg(vals):
    nums = [float(v) for v in vals if v is not None]
    return None if not nums else sum(nums) / len(nums)


def _pct(v):
    return "—" if v is None else f"{v:.1f} %"


def _num(v, nd=3):
    return "—" if v is None else f"{v:.{nd}f}"


def _table(title: str, groups: list[tuple[str, dict]]) -> str:
    lines = [
        f"### {title}",
        "",
        "| Groupe | Plans | Terminés | TP | SL | Expiré | En cours | 2R avant SL | 3R avant SL | Esp. 2R | Esp. 3R | R moy. plan | max R moy. |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, b in groups:
        p2 = "—" if b["pct_2r"] is None else f"{b['hit_2r']} ({b['pct_2r']:.1f} %)"
        p3 = "—" if b["pct_3r"] is None else f"{b['hit_3r']} ({b['pct_3r']:.1f} %)"
        lines.append(
            f"| {name} | {b['plans']} | {b['decided']} | {b['tp']} | {b['sl']} | {b['expire']} | {b['en_cours']} "
            f"| {p2} | {p3} | {_num(b['exp_2r'])} | {_num(b['exp_3r'])} | {_num(b['avg_r_plan'])} | {_num(b['avg_max_r'])} |"
        )
    lines.append("")
    return "\n".join(lines)


def load_rows(path: Path, unique_only: bool = True) -> list[dict]:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    sql = "SELECT * FROM analyses"
    if unique_only:
        sql += " WHERE is_duplicate = 0"
    sql += " ORDER BY id"
    rows = [dict(r) for r in conn.execute(sql)]
    conn.close()
    return rows


def report(db: Path) -> str:
    now = datetime.now(PARIS)
    all_rows = load_rows(db, unique_only=False) if db.exists() else []
    rows = [r for r in all_rows if not r.get("is_duplicate")]
    dups = len(all_rows) - len(rows)
    lines = [
        "# Rapport du test de charge Dorqyn",
        "",
        f"Généré le {now.strftime('%Y-%m-%d %H:%M:%S')} (heure de Paris, Europe/Paris).",
        "",
        "Analyse seulement : aucun ordre, aucun courtier, pas de paper trading.",
        "Les doublons (même plan ouvert, même symbole et unité) sont exclus des statistiques.",
        "",
        "## Méthode",
        "",
        "- Chaque plan risque 1R (distance entrée–stop). L'objectif écrit du plan est 2R.",
        "- `max_r` : excursion favorable maximale après remplissage, avant le SL ou la fin du suivi (8 bougies).",
        "- 2R / 3R avant SL : le niveau a été touché sur une bougie antérieure au SL. SL et objectif dans la même bougie → SL.",
        "- Espérance à TP 2R : +2 si 2R avant SL, −1 si SL avant 2R, 0 si expiration sans les deux.",
        "- Espérance à TP 3R (hypothétique) : +3 si 3R avant SL, −1 si SL avant 3R (même après un 2R), 0 si expiration sans 3R ni SL.",
        "",
        "## Volume",
        "",
        f"- Base : `{db}`",
        f"- Plans enregistrés : {len(all_rows)} (uniques : {len(rows)}, doublons : {dups})",
    ]
    if not db.exists() or not all_rows:
        lines += ["", "Aucune donnée pour l'instant. Relancer ce script après le week-end.", ""]
        return "\n".join(lines)

    by_sym: dict[str, list] = defaultdict(list)
    by_score: dict[str, list] = defaultdict(list)
    by_tf: dict[str, list] = defaultdict(list)
    by_hour: dict[int, list] = defaultdict(list)
    for r in rows:
        by_sym[r["symbol"]].append(r)
        by_score[r["score"]].append(r)
        by_tf[r["timeframe"]].append(r)
        by_hour[_paris_hour(r["created_at"])].append(r)

    overall = _bucket(rows)
    lines += ["", _table("Ensemble (uniques)", [("tous", overall)])]
    lines.append(_table("Par symbole", [(k, _bucket(by_sym[k])) for k in sorted(by_sym)]))
    lines.append(_table("Par score", [(k, _bucket(by_score[k])) for k in ("A", "B", "C") if k in by_score]))
    tf_order = ["M1", "M5", "M15", "H1", "H4", "D1"]
    lines.append(_table("Par unité de temps", [(k, _bucket(by_tf[k])) for k in tf_order if k in by_tf]))
    hours = sorted(by_hour)
    lines.append(_table("Par heure (Paris)", [(f"{h:02d}h", _bucket(by_hour[h])) for h in hours]))

    # Score B — pistes
    b_rows = by_score.get("B", [])
    b = _bucket(b_rows) if b_rows else None
    lines += [
        "## Score B — pistes",
        "",
    ]
    if not b:
        lines.append("Pas encore de plan B unique terminé.")
    else:
        lines.append(
            f"Plans B uniques : {b['plans']}, terminés : {b['decided']}, "
            f"TP {b['tp']}, SL {b['sl']}, expiré {b['expire']}, "
            f"2R avant SL {_pct(b['pct_2r'])}, esp. 2R {_num(b['exp_2r'])}."
        )
        if b["decided"] and b["sl"] > b["tp"]:
            lines.append(
                "Le SL l'emporte encore sur le TP pour le score B : à revoir pour le débrief "
                "(qualité du niveau d'entrée en attente, largeur du stop, fenêtre de 8 bougies)."
            )
    lines += [
        "",
        "## Prêt pour une démo chez un ami ?",
        "",
        "À remplir au débrief du 11/12. Points à vérifier : stabilité du runner tout le week-end, "
        "taux de 429 Yahoo, bugs d'arrondi sur le forex (le moteur arrondit encore à 2 décimales — "
        "EURUSD/GBPUSD risquent d'être peu fiables), ATR plancher trop haut sur le forex, "
        "qualité des plans B, et installation locale uniquement (pas de mise en ligne, pas de vente).",
        "",
        "## Doublons",
        "",
        f"{dups} plan(s) marqués doublon, exclus des tableaux ci-dessus.",
        "",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    text = report(args.db)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(text)
    print(f"écrit : {args.out}", flush=True)


if __name__ == "__main__":
    main()
