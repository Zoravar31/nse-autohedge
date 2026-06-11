"""
NSE AutoHedge — Example Scripts
=================================
Run any example from the terminal:
    python examples.py paper     → paper trade analysis + simulated order
    python examples.py analyse   → analysis only, no order
    python examples.py portfolio → view paper portfolio P&L
    python examples.py quote     → get live NSE quote for a stock
    python examples.py sector    → sector-level analysis
"""

import sys
import json
import os

# Load environment
from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path(__file__).parent / ".env")


def example_paper_trade():
    """Example 1: Full pipeline with paper trade execution."""
    print("\n" + "="*60)
    print("EXAMPLE 1: Paper Trade — Full Pipeline")
    print("="*60)

    from nse_autohedge import NSEAutoHedge

    fund = NSEAutoHedge(
        name="paper-fund",
        portfolio_size_inr=500_000,
    )

    result = fund.run(
        "Analyse RELIANCE Industries on NSE. "
        "If the outlook is bullish with a risk-reward of at least 1:2, "
        "place a paper buy order for a ₹25,000 position."
    )
    print(result)


def example_analysis_only():
    """Example 2: Analysis only — no order placed."""
    print("\n" + "="*60)
    print("EXAMPLE 2: Analysis Only")
    print("="*60)

    from nse_autohedge import NSEAutoHedge

    fund = NSEAutoHedge(portfolio_size_inr=1_000_000)

    result = fund.run(
        "Provide a detailed technical and fundamental analysis of HDFCBANK and ICICIBANK. "
        "Compare the two and tell me which one has a better risk-reward setup right now. "
        "Do NOT place any orders."
    )
    print(result)


def example_view_portfolio():
    """Example 3: View current paper portfolio with live P&L."""
    print("\n" + "="*60)
    print("EXAMPLE 3: Paper Portfolio P&L")
    print("="*60)

    # Direct tool call — no agents needed
    from tools.kite_trade import get_paper_portfolio
    portfolio = json.loads(get_paper_portfolio())
    positions = portfolio.get("paper_portfolio", [])

    if not positions:
        print("No paper positions yet. Run a paper trade first.")
        return

    print(f"\n{'Symbol':<15} {'Qty':>6} {'Avg Price':>12} {'LTP':>12} {'P&L ₹':>12} {'P&L %':>8}")
    print("-" * 70)
    total_pnl = 0
    for p in positions:
        print(
            f"{p['symbol']:<15} {p['qty']:>6} "
            f"₹{p['avg_price']:>10,.2f} ₹{p['current_price']:>10,.2f} "
            f"₹{p['pnl_inr']:>10,.2f} {p['pnl_pct']:>7.2f}%"
        )
        total_pnl += p['pnl_inr']
    print("-" * 70)
    print(f"{'TOTAL P&L':>47} ₹{total_pnl:>10,.2f}")


def example_live_quote():
    """Example 4: Get a live NSE quote directly (no agents)."""
    print("\n" + "="*60)
    print("EXAMPLE 4: Live NSE Quote")
    print("="*60)

    from tools.nse_market_data import get_nse_quote

    tickers = ["RELIANCE", "TCS", "INFY", "HDFCBANK", "AXISBANK"]
    print(f"\n{'Ticker':<15} {'Price ₹':>12} {'Day High':>12} {'Day Low':>12} {'52W High':>12}")
    print("-" * 65)
    for ticker in tickers:
        data = json.loads(get_nse_quote(ticker))
        info = data.get("info", {})
        price = info.get("currentPrice", "N/A")
        high = info.get("dayHigh", "N/A")
        low = info.get("dayLow", "N/A")
        w52h = info.get("fiftyTwoWeekHigh", "N/A")
        fmt = lambda x: f"{x:,.2f}" if isinstance(x, (int, float)) else str(x)
        print(f"{ticker:<15} {fmt(price):>12} {fmt(high):>12} {fmt(low):>12} {fmt(w52h):>12}")


def example_sector_analysis():
    """Example 5: IT sector analysis."""
    print("\n" + "="*60)
    print("EXAMPLE 5: Indian IT Sector Analysis")
    print("="*60)

    from nse_autohedge import NSEAutoHedge

    fund = NSEAutoHedge(portfolio_size_inr=2_000_000)
    result = fund.run(
        "Analyse the Indian IT sector. Look at TCS, INFY, WIPRO, and HCLTECH. "
        "Rank them by current technical setup and fundamentals. "
        "Identify which one has the best entry point for a 1-month positional trade. "
        "Consider the USD/INR exchange rate impact on earnings. "
        "Do NOT place any orders — analysis only."
    )
    print(result)


EXAMPLES = {
    "paper": example_paper_trade,
    "analyse": example_analysis_only,
    "portfolio": example_view_portfolio,
    "quote": example_live_quote,
    "sector": example_sector_analysis,
}

if __name__ == "__main__":
    choice = sys.argv[1].lower() if len(sys.argv) > 1 else "quote"
    fn = EXAMPLES.get(choice)
    if fn:
        fn()
    else:
        print(f"Unknown example '{choice}'. Available: {', '.join(EXAMPLES.keys())}")
