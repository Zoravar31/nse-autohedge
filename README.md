# 🇮🇳 NSE AutoHedge

> Autonomous AI hedge fund for Indian equity markets — powered by OpenAI GPT-4o + Zerodha Kite Connect

[![Python](https://img.shields.io/badge/Python-3.10+-blue?style=flat-square&logo=python)](https://python.org)
[![NSE](https://img.shields.io/badge/Exchange-NSE%20India-orange?style=flat-square)](https://nseindia.com)
[![Zerodha](https://img.shields.io/badge/Broker-Zerodha%20Kite-387ed1?style=flat-square)](https://kite.zerodha.com)
[![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)](LICENSE)

NSE AutoHedge is an open-source adaptation of [AutoHedge](https://github.com/The-Swarm-Corporation/AutoHedge) for **Indian equity markets**. It replaces Solana/Jupiter DEX with NSE stocks via yfinance and Zerodha Kite Connect, and tunes all agent prompts for SEBI regulations, FII/DII flows, and Indian market conventions.

---

## 🏗️ Architecture

```
Your Task
    │
    ▼
┌─────────────────────────────────────────┐
│  DIRECTOR AGENT                         │
│  Identifies tickers, builds thesis,     │
│  fetches live NSE data via yfinance     │
└──────────────────┬──────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────┐
│  QUANT AGENT                            │
│  RSI, MACD, 200 DMA, Bollinger Bands,  │
│  volume analysis, technical score 0–1  │
└──────────────────┬──────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────┐
│  RISK AGENT                             │
│  Position sizing, stop loss/target,     │
│  max drawdown, risk-reward ratio        │
└──────────────────┬──────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────┐
│  EXECUTION AGENT                        │
│  Generates Kite Connect order params,   │
│  places paper or live NSE orders        │
└─────────────────────────────────────────┘
```

---

## ✨ Features

- **4-agent AI pipeline** — Director, Quant, Risk, Execution — each with India-specific prompts
- **Live NSE data** via yfinance (`.NS` suffix, no API key needed)
- **Paper trading by default** — full simulation with P&L tracking, zero real money risk
- **Zerodha Kite Connect** integration for live order execution (CNC/MIS, MARKET/LIMIT)
- **Portfolio analyser** — runs analysis on all your holdings, generates HTML report
- **India-tuned prompts** — SEBI regulations, FII/DII flows, RBI policy, circuit breakers
- **HTML reports** — formatted portfolio report openable in any browser

---

## 🚀 Quick Start

### 1. Clone and install

```bash
git clone https://github.com/Zoravar31/nse-autohedge.git
cd nse-autohedge

python -m venv venv
# Windows:
venv\Scripts\activate
# Mac/Linux:
source venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure

```bash
cp .env.example .env
# Edit .env and add your OpenAI API key
```

```env
OPENAI_API_KEY=sk-your-key-here
MODEL_NAME=gpt-4o-mini
KITE_PAPER_TRADE=true
```

### 3. Run

```bash
# Live NSE quotes (no AI, instant)
python examples.py quote

# Full AI analysis, no orders
python examples.py analyse

# Full pipeline with paper trade
python examples.py paper

# Analyse your entire Zerodha portfolio
python portfolio_analyser.py
```

---

## 📊 Portfolio Analyser

Edit `HOLDINGS` in `portfolio_analyser.py` with your actual Zerodha positions:

```python
HOLDINGS = [
    {"symbol": "ICICIBANK",  "qty": 10, "avg_buy_price": 1245.00},
    {"symbol": "HDFCBANK",   "qty": 8,  "avg_buy_price": 1650.00},
    {"symbol": "RELIANCE",   "qty": 5,  "avg_buy_price": 1280.00},
    # ... add any NSE-listed stock
]
```

Then run:
```bash
python portfolio_analyser.py
```

Output: terminal report + `outputs/portfolio_report_YYYYMMDD.html` (open in browser).

---

## 🔴 Live Trading Setup

> ⚠️ **Paper trade for at least 4 weeks before going live.**

1. Create a Kite Connect app at [developers.kite.trade](https://developers.kite.trade/) (₹2,000/year)
2. Add `KITE_API_KEY` and `KITE_API_SECRET` to `.env`
3. Each morning run `python tools/kite_login.py` to generate a fresh access token
4. Set `KITE_PAPER_TRADE=false` in `.env`

---

## 📁 Project Structure

```
nse_autohedge/
├── nse_autohedge.py        ← Main NSEAutoHedge class
├── workers.py              ← 4 AI agents (OpenAI function calling)
├── prompts.py              ← India-specific system prompts
├── portfolio_analyser.py   ← Zerodha portfolio analysis + HTML report
├── examples.py             ← Runnable examples
├── tools/
│   ├── nse_market_data.py  ← yfinance wrapper (.NS suffix)
│   ├── kite_trade.py       ← Paper + live order execution
│   └── kite_login.py       ← Daily Kite access token generator
├── logs/
│   └── paper_trades.csv    ← Auto-created trade log
└── outputs/
    └── portfolio_report_*.html
```

---

## ⚙️ Configuration

| Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | — | Required. Get at platform.openai.com |
| `MODEL_NAME` | `gpt-4o-mini` | OpenAI model. Use `gpt-4o` for best quality |
| `KITE_PAPER_TRADE` | `true` | `false` for live Zerodha trading |
| `KITE_API_KEY` | — | Kite Connect app key (live mode only) |
| `KITE_API_SECRET` | — | Kite Connect app secret (live mode only) |
| `KITE_ACCESS_TOKEN` | — | Auto-filled by `kite_login.py` each morning |

---

## 💰 Cost Reference

| Model | Cost per full run | Best for |
|---|---|---|
| `gpt-4o-mini` | ~₹1–3 | Daily use, paper trading |
| `gpt-4o` | ~₹17–42 | High-conviction live trades |

---

## ⚠️ Disclaimer

This project is for **educational and research purposes only**. It is not SEBI-registered investment advice. Always apply your own judgment before acting on AI-generated analysis. Past paper-trade performance does not guarantee future live-trade results.

---

## 🙏 Credits

- [AutoHedge](https://github.com/The-Swarm-Corporation/AutoHedge) — original architecture by The Swarm Corporation
- [yfinance](https://github.com/ranaroussi/yfinance) — NSE market data
- [Zerodha Kite Connect](https://kite.trade/) — Indian broker API
- [OpenAI](https://openai.com) — GPT-4o agents

---

*Built by [@Zoravar31](https://github.com/Zoravar31)*
