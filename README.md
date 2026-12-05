# Dorqyn

Dorqyn is a no-code app to test trading strategies and read signals. It was built by Sabeur Jebali, a house painter from the French Alps, with his Grok Bot.

You type a request in French, for example “donne-moi une entrée sur l'or en H1”. Dorqyn reads candles and returns an analysis plan to study: direction, entry, stop, target, and an A/B/C method score. No orders are sent to a broker.

The same method is applied to everyone. Dorqyn is not personalized investment advice. Any position size shown in the interface is only an illustrative calculation, not a lot-size recommendation.

## Features

- A simple chat to request an analysis plan on gold (XAUUSD)
- A rule-based parser: no paid AI is required, and no language model is called unless you add an optional hook
- An A/B/C method score, with a short explanation of what was found (and what was missing)
- A public results page: later candles are used to mark each plan as take-profit, stop-loss, or expired
- A phone-friendly progressive web app (PWA)
- Candle sources, in this order when `DATA_SOURCE=auto`: optional MetaApi (your own credentials, never shipped in this repo), Yahoo Finance (`GC=F`, a COMEX gold future, not spot XAUUSD), or built-in demo data
- An optional analysis-only stress runner under `stress/` (Yahoo data, no broker, no orders)

Bitcoin is not offered in the chat. The app does not place trades.

## Screenshots

Chat, with an analysis plan to study:

![Chat plan on a phone](docs/chat-plan-mobile.png)

Public results page:

![Results page on a phone](docs/results-mobile.png)

## Run it locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --host 127.0.0.1 --port 8741
```

Open [http://127.0.0.1:8741](http://127.0.0.1:8741).

Copy `.env.example` to `.env` if you want to change settings. Leave the token fields empty unless you use your own MetaApi account. Never commit `.env` or a `secrets/` file.

On an iPhone, adding the app to the home screen needs HTTPS (except on localhost). In Safari: Share, then “Add to Home Screen”.

Run the tests:

```bash
pytest
```

## Status

This is an early prototype. It is not deployed. This repository is a public showcase copy of the local project.

## Disclaimer

Educational use only. This is not financial advice, not personalized investment advice, and not a recommendation to buy or sell any instrument. Nothing in the app, the screenshots, or the results page is a promise of performance. Figures on the results page describe this sample only. They say nothing about the future. Trading involves a risk of loss. No orders are sent.

## License

MIT License. Copyright (c) 2026 Sabeur Jebali.
