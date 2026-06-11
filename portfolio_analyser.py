"""
NSE AutoHedge — Zerodha Portfolio Analyser
===========================================
Runs the full 4-agent AI pipeline on each of your actual
Zerodha holdings and produces a comparison report showing:

  - AI thesis for each stock (bullish / bearish / neutral)
  - Technical score, risk score, recommended action
  - Side-by-side ranking table
  - Suggested rebalancing actions

Usage:
    python portfolio_analyser.py

Output:
    - Printed report in terminal
    - Saved to outputs/portfolio_report_YYYYMMDD_HHMM.txt
    - Saved to outputs/portfolio_report_YYYYMMDD_HHMM.html  (open in browser)
"""

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
load_dotenv(Path(__file__).parent / ".env")

from loguru import logger
from openai import OpenAI

from tools.nse_market_data import get_nse_quote, get_nse_history
from workers import run_quant, run_risk, _run_agent, NSE_TOOLS, MODEL, client
from prompts import QUANT_PROMPT, RISK_PROMPT

# ── Your Zerodha holdings ────────────────────────────────────
# Edit quantity and avg_buy_price to match your actual Zerodha positions
# (Check Zerodha Console → Portfolio → Holdings)

HOLDINGS = [
    {"symbol": "ICICIBANK",  "qty": 10,  "avg_buy_price": 0},
    {"symbol": "BHARTIARTL", "qty": 5,   "avg_buy_price": 0},
    {"symbol": "ZOMATO",     "qty": 50,  "avg_buy_price": 0},
    {"symbol": "M&M",        "qty": 4,   "avg_buy_price": 0},
    {"symbol": "LT",         "qty": 3,   "avg_buy_price": 0},
    {"symbol": "MAZDOCK",    "qty": 2,   "avg_buy_price": 0},
    {"symbol": "BEL",        "qty": 30,  "avg_buy_price": 0},
    {"symbol": "HDFCBANK",   "qty": 8,   "avg_buy_price": 0},
    {"symbol": "HINDZINC",   "qty": 15,  "avg_buy_price": 0},
    {"symbol": "VBL",        "qty": 10,  "avg_buy_price": 0},
]

PORTFOLIO_SIZE_INR = 500_000  # Your total portfolio value in ₹

# ── Output directory ─────────────────────────────────────────
OUTPUT_DIR = Path(__file__).parent / "outputs"
OUTPUT_DIR.mkdir(exist_ok=True)


# ── Single-stock analyser ────────────────────────────────────

STOCK_THESIS_PROMPT = """
You are a senior equity analyst covering Indian markets.

Analyse {symbol} listed on NSE. You have access to live market data tools.

Fetch the current quote and recent price history, then provide:

1. DIRECTION: Bullish / Bearish / Neutral (one word)
2. CONVICTION: High / Medium / Low
3. THESIS: 3-4 sentence summary of why
4. KEY CATALYSTS: 2-3 upcoming events or factors
5. KEY RISKS: 2-3 downside risks
6. TECHNICAL SUMMARY: trend, momentum, key levels (support/resistance in ₹)
7. FUNDAMENTAL SUMMARY: valuation, growth, balance sheet in 2 sentences
8. TIME HORIZON: Short (< 1 month) / Medium (1-3 months) / Long (3-12 months)
9. ACTION: HOLD / ADD / REDUCE / EXIT
10. TARGET PRICE (₹): 3-month price target
11. STOP LOSS (₹): suggested stop

Format your response EXACTLY as JSON with these keys:
direction, conviction, thesis, catalysts, risks,
technical_summary, fundamental_summary, time_horizon,
action, target_price, stop_loss, current_price
"""


def analyse_stock(holding: dict) -> dict:
    """Run full AI analysis on a single holding."""
    symbol = holding["symbol"]
    logger.info("Analysing {}...", symbol)

    # Fetch live quote for context
    quote_raw = get_nse_quote(symbol)
    quote = json.loads(quote_raw)
    info = quote.get("info", {})
    current_price = info.get("currentPrice") or info.get("previousClose") or 0

    # Run AI thesis agent
    raw = _run_agent(
        agent_name=f"Thesis [{symbol}]",
        system_prompt=STOCK_THESIS_PROMPT.format(symbol=symbol),
        user_message=f"Analyse {symbol}. Live data: {quote_raw[:2000]}",
        tools=NSE_TOOLS,
        max_tool_rounds=3,
    )

    # Parse JSON from response — try multiple strategies
    analysis = {}
    try:
        # Strategy 1: find outermost {...} block
        match = re.search(r'\{.*\}', raw, re.DOTALL)
        if match:
            parsed = json.loads(match.group())
            if isinstance(parsed, dict):
                analysis = parsed
    except Exception:
        pass
    # If still empty or not a dict, use empty dict
    if not isinstance(analysis, dict):
        analysis = {}

    # Fallbacks
    analysis.setdefault("direction", "Neutral")
    analysis.setdefault("conviction", "Low")
    analysis.setdefault("thesis", raw[:300] if raw else "Analysis unavailable")
    analysis.setdefault("action", "HOLD")
    analysis.setdefault("current_price", current_price)
    analysis.setdefault("target_price", 0)
    analysis.setdefault("stop_loss", 0)
    analysis.setdefault("catalysts", [])
    analysis.setdefault("risks", [])
    analysis.setdefault("technical_summary", "")
    analysis.setdefault("fundamental_summary", "")
    analysis.setdefault("time_horizon", "Medium")

    # Add holding context
    analysis["symbol"] = symbol
    analysis["qty"] = holding["qty"]
    analysis["avg_buy_price"] = holding.get("avg_buy_price", 0)
    analysis["current_price"] = float(analysis["current_price"] or current_price or 0)

    # Calculate P&L if avg buy price provided
    if holding.get("avg_buy_price") and holding["avg_buy_price"] > 0:
        invested = holding["qty"] * holding["avg_buy_price"]
        current_val = holding["qty"] * analysis["current_price"]
        analysis["pnl_inr"] = round(current_val - invested, 2)
        analysis["pnl_pct"] = round((current_val - invested) / invested * 100, 2) if invested else 0
    else:
        analysis["pnl_inr"] = None
        analysis["pnl_pct"] = None

    return analysis


# ── Comparison summary agent ─────────────────────────────────

COMPARISON_PROMPT = """
You are a portfolio manager reviewing a 10-stock Indian equity portfolio.

Here are AI analyses for each holding:
{analyses_json}

Provide a PORTFOLIO SUMMARY covering:

1. OVERALL PORTFOLIO HEALTH: Bullish / Mixed / Bearish with 2-sentence rationale
2. TOP 3 CONVICTION BUYS: Best risk-reward setups to ADD more
3. TOP 3 HOLDS: Comfortable positions, no action needed
4. TOP 3 REDUCE/EXIT CANDIDATES: Weakest setups or overvalued
5. SECTOR CONCENTRATION RISK: Any over-concentration warnings
6. PORTFOLIO-LEVEL RISKS: Macro/market risks affecting multiple holdings
7. REBALANCING SUGGESTION: In 3-4 sentences, what would you do with this portfolio?

Be specific with stock names and prices. Write for someone who knows their portfolio well.
"""


def generate_comparison(analyses: list[dict]) -> str:
    """Ask AI to compare all stocks and give portfolio-level insights."""
    logger.info("Generating portfolio comparison...")
    summary_data = []
    for a in analyses:
        if not isinstance(a, dict):
            logger.warning("Skipping non-dict entry: {}", type(a))
            continue
        summary_data.append({
            "symbol":            str(a.get("symbol") or "UNKNOWN"),
            "direction":         str(a.get("direction") or "Neutral"),
            "conviction":        str(a.get("conviction") or "Low"),
            "action":            str(a.get("action") or "HOLD"),
            "current_price":     float(a.get("current_price") or 0),
            "target_price":      float(a.get("target_price") or 0),
            "stop_loss":         float(a.get("stop_loss") or 0),
            "thesis":            str(a.get("thesis") or "")[:200],
            "technical_summary": str(a.get("technical_summary") or "")[:150],
        })

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": "You are a senior portfolio manager specialising in Indian equities."},
            {"role": "user", "content": COMPARISON_PROMPT.format(
                analyses_json=json.dumps(summary_data, indent=2)
            )},
        ],
        temperature=0.3,
    )
    return response.choices[0].message.content or ""


# ── Text report builder ──────────────────────────────────────

def direction_emoji(d: str) -> str:
    d = d.lower()
    if "bull" in d: return "🟢"
    if "bear" in d: return "🔴"
    return "🟡"

def action_emoji(a: str) -> str:
    a = a.upper()
    if a == "ADD":    return "➕"
    if a == "REDUCE": return "➖"
    if a == "EXIT":   return "🚪"
    return "⏸️"

def build_text_report(analyses: list[dict], comparison: str, timestamp: str) -> str:
    lines = []
    SEP = "=" * 70
    sep = "-" * 70

    lines.append(SEP)
    lines.append(f"  NSE AUTOHEDGE — ZERODHA PORTFOLIO ANALYSIS")
    lines.append(f"  Generated: {timestamp}")
    lines.append(f"  Stocks: {', '.join(a['symbol'] for a in analyses)}")
    lines.append(SEP)

    # ── Summary table ────────────────────────────────────────
    lines.append("\n📊 QUICK SUMMARY TABLE\n")
    lines.append(f"{'Stock':<13} {'Dir':>7} {'Conv':>6} {'Action':>8} {'Price ₹':>10} {'Target ₹':>10} {'SL ₹':>10}")
    lines.append(sep)
    for a in analyses:
        de = direction_emoji(a["direction"])
        ae = action_emoji(a["action"])
        lines.append(
            f"{a['symbol']:<13} "
            f"{de} {a['direction'][:5]:>4}  "
            f"{a['conviction'][:3]:>6}  "
            f"{ae} {a['action'][:6]:>5}  "
            f"₹{a['current_price']:>8,.1f}  "
            f"₹{float(a.get('target_price') or 0):>8,.1f}  "
            f"₹{float(a.get('stop_loss') or 0):>8,.1f}"
        )
    lines.append(sep)

    # ── Individual stock reports ─────────────────────────────
    lines.append("\n\n📋 INDIVIDUAL STOCK REPORTS\n")
    for a in analyses:
        lines.append(f"\n{'─'*70}")
        de = direction_emoji(a["direction"])
        ae = action_emoji(a["action"])
        lines.append(f"  {a['symbol']}  {de} {a['direction'].upper()}  |  {ae} {a['action']}  |  Conviction: {a['conviction']}")
        lines.append(f"  Current: ₹{a['current_price']:,.2f}  |  Target: ₹{float(a.get('target_price') or 0):,.2f}  |  Stop Loss: ₹{float(a.get('stop_loss') or 0):,.2f}")
        if a.get("pnl_inr") is not None:
            pnl_sign = "+" if a["pnl_inr"] >= 0 else ""
            lines.append(f"  Your P&L: {pnl_sign}₹{a['pnl_inr']:,.2f} ({pnl_sign}{a['pnl_pct']:.2f}%)  |  Qty: {a['qty']}  |  Avg: ₹{a['avg_buy_price']:,.2f}")
        lines.append(f"\n  THESIS: {a.get('thesis', '')}")
        if a.get("technical_summary"):
            lines.append(f"\n  TECHNICAL: {a['technical_summary']}")
        if a.get("fundamental_summary"):
            lines.append(f"\n  FUNDAMENTAL: {a['fundamental_summary']}")
        catalysts = a.get("catalysts", [])
        if catalysts:
            lines.append(f"\n  CATALYSTS: {' | '.join(str(c) for c in catalysts[:3])}")
        risks = a.get("risks", [])
        if risks:
            lines.append(f"  RISKS:     {' | '.join(str(r) for r in risks[:3])}")

    # ── Portfolio comparison ─────────────────────────────────
    lines.append(f"\n\n{'='*70}")
    lines.append("  🧠 AI PORTFOLIO MANAGER RECOMMENDATION")
    lines.append(f"{'='*70}\n")
    lines.append(comparison)
    lines.append(f"\n{'='*70}")
    lines.append("  ⚠️  This is AI-generated analysis for educational purposes.")
    lines.append("  Always apply your own judgment before acting on any recommendation.")
    lines.append(f"{'='*70}\n")

    return "\n".join(lines)


# ── HTML report builder ──────────────────────────────────────

def build_html_report(analyses: list[dict], comparison: str, timestamp: str) -> str:
    def dir_color(d):
        d = d.lower()
        if "bull" in d: return "#16a34a"
        if "bear" in d: return "#dc2626"
        return "#d97706"

    def action_color(a):
        a = a.upper()
        if a == "ADD":    return "#16a34a"
        if a == "REDUCE": return "#f97316"
        if a == "EXIT":   return "#dc2626"
        return "#6b7280"

    rows = ""
    for a in analyses:
        pnl_html = ""
        if a.get("pnl_inr") is not None:
            color = "#16a34a" if a["pnl_inr"] >= 0 else "#dc2626"
            sign = "+" if a["pnl_inr"] >= 0 else ""
            pnl_html = f'<span style="color:{color}">{sign}₹{a["pnl_inr"]:,.0f} ({sign}{a["pnl_pct"]:.1f}%)</span>'
        else:
            pnl_html = '<span style="color:#9ca3af">—</span>'

        rows += f"""
        <tr>
          <td><strong>{a["symbol"]}</strong></td>
          <td style="color:{dir_color(a['direction'])};font-weight:600">{a["direction"]}</td>
          <td>{a["conviction"]}</td>
          <td style="color:{action_color(a['action'])};font-weight:600">{a["action"]}</td>
          <td>₹{a["current_price"]:,.2f}</td>
          <td>₹{float(a.get("target_price") or 0):,.2f}</td>
          <td>₹{float(a.get("stop_loss") or 0):,.2f}</td>
          <td>{pnl_html}</td>
        </tr>"""

    cards = ""
    for a in analyses:
        catalysts_html = "".join(f"<li>{c}</li>" for c in (a.get("catalysts") or [])[:3])
        risks_html = "".join(f"<li>{r}</li>" for r in (a.get("risks") or [])[:3])
        pnl_badge = ""
        if a.get("pnl_inr") is not None:
            color = "#16a34a" if a["pnl_inr"] >= 0 else "#dc2626"
            sign = "+" if a["pnl_inr"] >= 0 else ""
            pnl_badge = f'<span style="background:{color};color:white;padding:2px 8px;border-radius:4px;font-size:12px">{sign}₹{a["pnl_inr"]:,.0f} ({sign}{a["pnl_pct"]:.1f}%)</span>'

        cards += f"""
        <div style="background:white;border:1px solid #e5e7eb;border-radius:10px;padding:20px;margin-bottom:16px">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
            <div>
              <span style="font-size:20px;font-weight:700">{a["symbol"]}</span>
              <span style="margin-left:10px;color:{dir_color(a['direction'])};font-weight:600;font-size:14px">{a["direction"].upper()}</span>
              <span style="margin-left:6px;color:{action_color(a['action'])};font-weight:600;font-size:14px">• {a["action"]}</span>
            </div>
            <div style="text-align:right">
              <div style="font-size:18px;font-weight:700">₹{a["current_price"]:,.2f}</div>
              {pnl_badge}
            </div>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;margin-bottom:12px;font-size:13px">
            <div style="background:#f9fafb;padding:8px;border-radius:6px"><div style="color:#6b7280">Target</div><div style="font-weight:600">₹{float(a.get("target_price") or 0):,.2f}</div></div>
            <div style="background:#f9fafb;padding:8px;border-radius:6px"><div style="color:#6b7280">Stop Loss</div><div style="font-weight:600">₹{float(a.get("stop_loss") or 0):,.2f}</div></div>
            <div style="background:#f9fafb;padding:8px;border-radius:6px"><div style="color:#6b7280">Conviction</div><div style="font-weight:600">{a["conviction"]}</div></div>
          </div>
          <p style="font-size:14px;color:#374151;margin-bottom:10px">{a.get("thesis","")}</p>
          {"<div style='display:grid;grid-template-columns:1fr 1fr;gap:12px;font-size:13px'><div><strong style='color:#16a34a'>📈 Catalysts</strong><ul style='margin:4px 0 0 16px;color:#374151'>" + catalysts_html + "</ul></div><div><strong style='color:#dc2626'>⚠️ Risks</strong><ul style='margin:4px 0 0 16px;color:#374151'>" + risks_html + "</ul></div></div>" if catalysts_html or risks_html else ""}
        </div>"""

    comparison_html = comparison.replace("\n", "<br>")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>NSE Portfolio Analysis — {timestamp}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background:#f3f4f6; margin:0; padding:20px; color:#1f2937 }}
  .container {{ max-width:1000px; margin:0 auto }}
  h1 {{ font-size:24px; font-weight:700; margin-bottom:4px }}
  h2 {{ font-size:18px; font-weight:600; margin:24px 0 12px }}
  table {{ width:100%; border-collapse:collapse; background:white; border-radius:10px; overflow:hidden; box-shadow:0 1px 3px rgba(0,0,0,0.1) }}
  th {{ background:#1f2937; color:white; padding:10px 12px; text-align:left; font-size:13px }}
  td {{ padding:10px 12px; border-bottom:1px solid #f3f4f6; font-size:14px }}
  tr:last-child td {{ border-bottom:none }}
  tr:hover td {{ background:#f9fafb }}
  .comparison {{ background:white; border-radius:10px; padding:24px; line-height:1.7; font-size:14px; box-shadow:0 1px 3px rgba(0,0,0,0.1) }}
  .disclaimer {{ background:#fef3c7; border:1px solid #f59e0b; border-radius:8px; padding:12px 16px; font-size:13px; color:#92400e; margin-top:20px }}
</style>
</head>
<body>
<div class="container">
  <h1>🇮🇳 NSE AutoHedge — Zerodha Portfolio Analysis</h1>
  <p style="color:#6b7280;font-size:14px">Generated: {timestamp} &nbsp;|&nbsp; Stocks: {len(analyses)} &nbsp;|&nbsp; Powered by GPT + yfinance</p>

  <h2>📊 Summary Table</h2>
  <table>
    <thead><tr>
      <th>Stock</th><th>Direction</th><th>Conviction</th><th>Action</th>
      <th>Price ₹</th><th>Target ₹</th><th>Stop Loss ₹</th><th>Your P&L</th>
    </tr></thead>
    <tbody>{rows}</tbody>
  </table>

  <h2>📋 Individual Analysis</h2>
  {cards}

  <h2>🧠 AI Portfolio Manager Recommendation</h2>
  <div class="comparison">{comparison_html}</div>

  <div class="disclaimer">
    ⚠️ <strong>Disclaimer:</strong> This report is AI-generated for educational and research purposes only.
    It is not SEBI-registered investment advice. Always do your own research and consult a qualified
    financial advisor before making investment decisions.
  </div>
</div>
</body>
</html>"""


# ── Main runner ──────────────────────────────────────────────

def run_portfolio_analysis(holdings: list[dict] = None, save_output: bool = True):
    """
    Run full AI analysis on all holdings and produce a report.

    Parameters
    ----------
    holdings : list of dict, optional
        Override the default HOLDINGS list.
        Each dict needs: symbol, qty, avg_buy_price (0 if unknown)
    save_output : bool
        Save .txt and .html reports to outputs/ folder.
    """
    stocks = holdings or HOLDINGS
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S IST")
    ts_file = datetime.now().strftime("%Y%m%d_%H%M")

    print(f"\n{'='*70}")
    print(f"  NSE AUTOHEDGE — ZERODHA PORTFOLIO ANALYSER")
    print(f"  Analysing {len(stocks)} stocks: {', '.join(h['symbol'] for h in stocks)}")
    print(f"  This will take 3-6 minutes and cost ~₹15-30 in OpenAI credits")
    print(f"{'='*70}\n")

    analyses = []
    for i, holding in enumerate(stocks, 1):
        print(f"[{i}/{len(stocks)}] Analysing {holding['symbol']}...")
        try:
            result = analyse_stock(holding)
            analyses.append(result)
            de = direction_emoji(result["direction"])
            ae = action_emoji(result["action"])
            print(f"  {de} {result['direction']} | {ae} {result['action']} | ₹{result['current_price']:,.2f}")
        except Exception as e:
            logger.error("Failed to analyse {}: {}", holding["symbol"], e)
            analyses.append({
                "symbol": holding["symbol"], "qty": holding["qty"],
                "direction": "Error", "conviction": "N/A", "action": "HOLD",
                "thesis": f"Analysis failed: {e}", "current_price": 0,
                "target_price": 0, "stop_loss": 0,
                "catalysts": [], "risks": [], "technical_summary": "",
                "fundamental_summary": "", "time_horizon": "N/A",
                "pnl_inr": None, "pnl_pct": None,
                "avg_buy_price": holding.get("avg_buy_price", 0),
            })

    print(f"\n[{len(stocks)+1}/{len(stocks)+1}] Generating portfolio comparison...")
    comparison = generate_comparison(analyses)

    text_report = build_text_report(analyses, comparison, timestamp)
    html_report = build_html_report(analyses, comparison, timestamp)

    print("\n" + text_report)

    if save_output:
        txt_path = OUTPUT_DIR / f"portfolio_report_{ts_file}.txt"
        html_path = OUTPUT_DIR / f"portfolio_report_{ts_file}.html"
        txt_path.write_text(text_report, encoding="utf-8")
        html_path.write_text(html_report, encoding="utf-8")
        print(f"\n✅ Reports saved:")
        print(f"   Text:  {txt_path}")
        print(f"   HTML:  {html_path}")
        print(f"\n   👉 Open the HTML file in your browser for a formatted report.")

    return analyses, comparison


if __name__ == "__main__":
    # Optional: update qty and avg_buy_price from your Zerodha Console
    # before running. Leave avg_buy_price=0 if you don't want P&L tracking.
    run_portfolio_analysis()
