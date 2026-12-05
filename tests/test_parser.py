"""Lecture des messages, sans modèle payant."""

from app.copy import DISCLAIMER
from app.parser.intent import Defaults, RuleBasedParser, build_parser


def parse(text, **kwargs):
    defaults = Defaults(**kwargs)
    return RuleBasedParser().parse(text, defaults)


def test_m15_from_a_sentence():
    intent = parse("donne-moi une entrée sur l'or en M15")
    assert intent.kind == "analyse"
    assert intent.timeframe == "M15"
    assert intent.market_symbol == "XAUUSD"


def test_h1_question_and_default():
    assert parse("une entrée H1 ?").timeframe == "H1"
    assert parse("une entrée H1 ?").timeframe_explicit is True
    vague = parse("que penses-tu de l'or ?")
    assert vague.timeframe == "H1"
    assert vague.timeframe_explicit is False
    assert parse("donne-moi une entrée").timeframe == "H1"
    assert parse("15 minutes").timeframe == "M15"
    assert parse("4 heures").timeframe == "H4"
    assert parse("journalier").timeframe == "D1"
    assert parse("idée de trade en 5 min").timeframe == "M5"


def test_last_timeframe_wins():
    assert parse("pas en m5, plutôt en h1").timeframe == "H1"


def test_other_markets_are_refused():
    for text in ("entrée bitcoin", "analyse EURUSD", "une crypto", "nasdaq en m15"):
        intent = parse(text)
        assert intent.kind == "refus", text
        assert intent.reply
        assert "XAUUSD" in intent.reply


def test_greeting_does_not_invent_a_plan():
    intent = parse("bonjour")
    assert intent.kind == "aide"


def test_risk_and_r_from_the_sentence():
    intent = parse("entrée or en m30, risque 30€, objectif 3R")
    assert intent.timeframe == "M30"
    assert intent.risk_mode == "eur"
    assert intent.risk_value == 30
    assert intent.r_multiple == 3


def test_percent_needs_capital():
    missing = parse("entrée h1 risque 1%")
    assert missing.kind == "clarification"
    ready = parse("entrée h1 risque 1%", capital_eur=10000)
    assert ready.kind == "analyse"
    assert ready.risk_mode == "percent"
    assert ready.risk_value == 1
    assert ready.capital_eur == 10000


def test_default_parser_is_rules_without_llm(monkeypatch):
    monkeypatch.delenv("LLM_PARSER_URL", raising=False)
    assert build_parser().name == "rules"


def test_disclaimer_is_educational():
    assert "plan d'analyse" in DISCLAIMER
    assert "garanti" in DISCLAIMER
    assert "conseil" not in DISCLAIMER.lower()
    assert "gain" in DISCLAIMER
