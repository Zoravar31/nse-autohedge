"""
NSE AutoHedge — Main Entry Point
=================================
Autonomous AI trading system for Indian equity markets.
Uses OpenAI directly — no swarms dependency.

Usage:
    from nse_autohedge import NSEAutoHedge
    fund = NSEAutoHedge(portfolio_size_inr=500000)
    result = fund.run("Analyse RELIANCE and execute if bullish")
"""

import os
from pathlib import Path
from datetime import datetime

from dotenv import load_dotenv
load_dotenv(Path(__file__).parent / ".env")

from loguru import logger
from workers import run_director, run_quant, run_risk, run_execution


class NSEAutoHedge:
    """
    Main trading system for Indian equity markets (NSE/BSE).

    Parameters
    ----------
    portfolio_size_inr : float
        Total capital in INR. Used for position sizing. Default ₹5,00,000.
    name : str
        Label for this fund instance (used in logs).
    """

    def __init__(
        self,
        portfolio_size_inr: float = 500_000.0,
        name: str = "nse-autohedge",
    ):
        self.portfolio_size_inr = portfolio_size_inr
        self.name = name
        self.paper_mode = os.getenv("KITE_PAPER_TRADE", "true").lower() in ("true", "1", "yes")
        mode = "PAPER (simulated)" if self.paper_mode else "LIVE (real money)"
        logger.info("NSEAutoHedge '{}' ready | ₹{:,.0f} | {}", name, portfolio_size_inr, mode)

    def run(self, task: str) -> str:
        """
        Run the full 4-agent pipeline for a given task.

        Parameters
        ----------
        task : str
            Natural language instruction, e.g.:
            "Analyse HDFCBANK and compare with ICICIBANK"
            "Place a paper buy on RELIANCE for ₹20,000 if outlook is bullish"

        Returns
        -------
        str
            Full formatted report from all agents.
        """
        allow_orders = "do not" not in task.lower() and "no order" not in task.lower() and "analysis only" not in task.lower()
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S IST")
        separator = "=" * 65

        logger.info("Starting pipeline | task: {}", task[:60])

        # ── Step 1: Director ────────────────────────────────
        print(f"\n{separator}")
        print("  STEP 1/4 — Director: building thesis & fetching data...")
        print(separator)
        thesis, tickers = run_director(task, self.portfolio_size_inr)
        print(thesis)

        if not tickers:
            return f"[Director could not identify any NSE tickers for: {task}]"

        # ── Steps 2–4: Per-stock analysis ───────────────────
        stock_reports = []
        for stock in tickers:
            print(f"\n{separator}")
            print(f"  STEP 2/4 — Quant analysis: {stock}")
            print(separator)
            quant = run_quant(stock, thesis)
            print(quant)

            print(f"\n{separator}")
            print(f"  STEP 3/4 — Risk assessment: {stock}")
            print(separator)
            risk = run_risk(stock, thesis, quant, self.portfolio_size_inr)
            print(risk)

            print(f"\n{separator}")
            print(f"  STEP 4/4 — Execution parameters: {stock}")
            print(separator)
            execution = run_execution(stock, thesis, risk, allow_orders)
            print(execution)

            stock_reports.append({
                "stock": stock,
                "quant": quant,
                "risk": risk,
                "execution": execution,
            })

        # ── Final summary ────────────────────────────────────
        mode_label = "📄 PAPER MODE" if self.paper_mode else "🔴 LIVE MODE"
        summary_lines = [
            f"\n{'=' * 65}",
            f"  NSE AUTOHEDGE REPORT — {timestamp}",
            f"  Portfolio: ₹{self.portfolio_size_inr:,.0f} | {mode_label}",
            f"  Stocks analysed: {', '.join(tickers)}",
            f"  Orders executed: {'Yes' if allow_orders else 'No (analysis only)'}",
            f"{'=' * 65}",
            "",
            "DIRECTOR THESIS:",
            thesis,
        ]
        for r in stock_reports:
            summary_lines += [
                f"\n── {r['stock']} ──────────────────────────────────────",
                "QUANT:", r["quant"],
                "RISK:", r["risk"],
                "EXECUTION PARAMS:", r["execution"],
            ]
        return "\n".join(summary_lines)


if __name__ == "__main__":
    fund = NSEAutoHedge(portfolio_size_inr=500_000)
    result = fund.run(
        "Analyse RELIANCE and TCS on NSE. "
        "Provide trading thesis and execution parameters. Do NOT place any orders."
    )
    print(result)
