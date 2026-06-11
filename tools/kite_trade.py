"""
Zerodha Kite Connect Trade Execution Tool.

Supports two modes controlled by KITE_PAPER_TRADE=true/false in .env:

  PAPER MODE (default, safe for beginners):
    - All orders are simulated and logged to logs/paper_trades.csv
    - No real money is ever touched
    - Full order lifecycle: place, track, P&L

  LIVE MODE (requires KITE_API_KEY + KITE_ACCESS_TOKEN in .env):
    - Places real orders on NSE via Zerodha Kite Connect
    - Only activate after thorough paper-trade testing

Getting Kite Connect credentials:
  1. Go to https://developers.kite.trade/ → Create app
  2. Add KITE_API_KEY and KITE_API_SECRET to .env
  3. Each morning, run: python tools/kite_login.py
     This generates a fresh KITE_ACCESS_TOKEN (valid for one trading day)
  4. Copy the access token into .env as KITE_ACCESS_TOKEN
"""

import csv
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

from loguru import logger

# ──────────────────────────────────────────────
# Constants
# ──────────────────────────────────────────────
PAPER_TRADE_LOG = Path(__file__).parent.parent / "logs" / "paper_trades.csv"
PAPER_TRADE_LOG.parent.mkdir(exist_ok=True)

PAPER_PORTFOLIO: dict = {}        # symbol → {qty, avg_price}
PAPER_TRADE_ID_COUNTER: list = [1000]   # mutable counter


# ──────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────

def _is_paper_mode() -> bool:
    val = os.getenv("KITE_PAPER_TRADE", "true").strip().lower()
    return val in ("true", "1", "yes")


def _get_kite():
    """
    Return an authenticated KiteConnect instance.
    Raises RuntimeError if credentials are missing.
    """
    try:
        from kiteconnect import KiteConnect
    except ImportError:
        raise RuntimeError(
            "kiteconnect not installed. Run: pip install kiteconnect"
        )
    api_key = os.getenv("KITE_API_KEY", "").strip()
    access_token = os.getenv("KITE_ACCESS_TOKEN", "").strip()
    if not api_key:
        raise RuntimeError(
            "KITE_API_KEY missing in .env. "
            "Get it at https://developers.kite.trade/"
        )
    if not access_token:
        raise RuntimeError(
            "KITE_ACCESS_TOKEN missing in .env. "
            "Run 'python tools/kite_login.py' each morning to generate one."
        )
    kite = KiteConnect(api_key=api_key)
    kite.set_access_token(access_token)
    return kite


def _log_paper_trade(record: dict) -> None:
    """Append a paper trade record to the CSV log."""
    write_header = not PAPER_TRADE_LOG.exists()
    with open(PAPER_TRADE_LOG, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(record.keys()))
        if write_header:
            writer.writeheader()
        writer.writerow(record)


# ──────────────────────────────────────────────
# Paper Trade Engine
# ──────────────────────────────────────────────

def _paper_place_order(
    symbol: str,
    transaction_type: str,
    quantity: int,
    order_type: str = "MARKET",
    price: Optional[float] = None,
    stop_loss: Optional[float] = None,
    take_profit: Optional[float] = None,
) -> str:
    """
    Simulate an order without touching real money.
    Records to logs/paper_trades.csv.
    """
    from tools.nse_market_data import get_nse_quote

    # Get live price for paper execution
    quote_json = get_nse_quote(symbol)
    quote = json.loads(quote_json)
    info = quote.get("info", {})
    live_price = info.get("currentPrice") or info.get("previousClose") or price or 0.0
    fill_price = float(price) if (order_type == "LIMIT" and price) else float(live_price)

    order_id = f"PAPER-{PAPER_TRADE_ID_COUNTER[0]:06d}"
    PAPER_TRADE_ID_COUNTER[0] += 1

    # Update paper portfolio
    key = symbol.upper()
    if key not in PAPER_PORTFOLIO:
        PAPER_PORTFOLIO[key] = {"qty": 0, "avg_price": 0.0}

    pos = PAPER_PORTFOLIO[key]
    if transaction_type.upper() == "BUY":
        total_cost = pos["qty"] * pos["avg_price"] + quantity * fill_price
        pos["qty"] += quantity
        pos["avg_price"] = total_cost / pos["qty"] if pos["qty"] else 0.0
    elif transaction_type.upper() == "SELL":
        pos["qty"] = max(0, pos["qty"] - quantity)

    record = {
        "order_id": order_id,
        "timestamp": datetime.now().isoformat(),
        "symbol": symbol.upper(),
        "transaction_type": transaction_type.upper(),
        "quantity": quantity,
        "order_type": order_type,
        "requested_price": price or "MARKET",
        "fill_price": fill_price,
        "stop_loss": stop_loss or "",
        "take_profit": take_profit or "",
        "status": "PAPER_EXECUTED",
        "value_inr": round(fill_price * quantity, 2),
    }
    _log_paper_trade(record)
    logger.info(
        "[PAPER TRADE] {} {} x {} @ ₹{:.2f} | Order ID: {}",
        transaction_type.upper(), quantity, symbol.upper(), fill_price, order_id,
    )
    return json.dumps({
        "mode": "PAPER",
        "order_id": order_id,
        "symbol": symbol.upper(),
        "transaction_type": transaction_type.upper(),
        "quantity": quantity,
        "fill_price": fill_price,
        "value_inr": round(fill_price * quantity, 2),
        "status": "PAPER_EXECUTED",
        "message": "Simulated trade — no real money used.",
    })


# ──────────────────────────────────────────────
# Public Tool Functions (called by agents)
# ──────────────────────────────────────────────

def place_nse_order(
    symbol: str,
    transaction_type: str,
    quantity: int,
    order_type: str = "MARKET",
    price: Optional[float] = None,
    stop_loss: Optional[float] = None,
    take_profit: Optional[float] = None,
) -> str:
    """
    Place a BUY or SELL order for an NSE stock.

    In paper mode (default): simulates the trade and logs it.
    In live mode: places a real order via Zerodha Kite Connect.

    Parameters
    ----------
    symbol : str
        NSE ticker without suffix, e.g. "RELIANCE", "INFY", "HDFCBANK".
    transaction_type : str
        "BUY" or "SELL".
    quantity : int
        Number of shares.
    order_type : str
        "MARKET" (default) or "LIMIT".
    price : float, optional
        Required for LIMIT orders. The limit price in INR.
    stop_loss : float, optional
        Stop-loss price in INR (for logging / risk tracking).
    take_profit : float, optional
        Take-profit price in INR (for logging / risk tracking).

    Returns
    -------
    str
        JSON string with order_id, fill_price, status, and mode.

    Examples
    --------
    >>> place_nse_order("RELIANCE", "BUY", 5)
    >>> place_nse_order("TCS", "SELL", 2, order_type="LIMIT", price=3800.0)
    """
    if not symbol or not symbol.strip():
        return json.dumps({"error": "symbol is required"})
    if transaction_type.upper() not in ("BUY", "SELL"):
        return json.dumps({"error": "transaction_type must be BUY or SELL"})
    if quantity <= 0:
        return json.dumps({"error": "quantity must be > 0"})

    if _is_paper_mode():
        return _paper_place_order(
            symbol=symbol.strip().upper(),
            transaction_type=transaction_type.upper(),
            quantity=quantity,
            order_type=order_type.upper(),
            price=price,
            stop_loss=stop_loss,
            take_profit=take_profit,
        )

    # ── LIVE MODE ──────────────────────────────
    try:
        kite = _get_kite()
        params = {
            "tradingsymbol": symbol.strip().upper(),
            "exchange": kite.EXCHANGE_NSE,
            "transaction_type": (
                kite.TRANSACTION_TYPE_BUY
                if transaction_type.upper() == "BUY"
                else kite.TRANSACTION_TYPE_SELL
            ),
            "quantity": quantity,
            "order_type": (
                kite.ORDER_TYPE_MARKET
                if order_type.upper() == "MARKET"
                else kite.ORDER_TYPE_LIMIT
            ),
            "product": kite.PRODUCT_CNC,   # Delivery (CNC); change to MIS for intraday
            "validity": kite.VALIDITY_DAY,
        }
        if order_type.upper() == "LIMIT" and price:
            params["price"] = float(price)

        order_id = kite.place_order(variety=kite.VARIETY_REGULAR, **params)
        logger.info("[LIVE ORDER PLACED] {} {} x {} | ID: {}", transaction_type, quantity, symbol, order_id)
        return json.dumps({
            "mode": "LIVE",
            "order_id": str(order_id),
            "symbol": symbol.upper(),
            "transaction_type": transaction_type.upper(),
            "quantity": quantity,
            "order_type": order_type.upper(),
            "status": "PLACED",
        })
    except Exception as e:
        logger.error("Kite live order failed: {}", e)
        return json.dumps({"error": str(e), "mode": "LIVE"})


def get_paper_portfolio() -> str:
    """
    Return current paper portfolio positions with live P&L.

    Returns
    -------
    str
        JSON string with holdings: symbol, qty, avg_price, current_price, pnl.
    """
    from tools.nse_market_data import get_nse_quote
    positions = []
    for symbol, pos in PAPER_PORTFOLIO.items():
        if pos["qty"] <= 0:
            continue
        quote = json.loads(get_nse_quote(symbol))
        ltp = quote.get("info", {}).get("currentPrice") or pos["avg_price"]
        invested = pos["qty"] * pos["avg_price"]
        current_val = pos["qty"] * float(ltp)
        pnl = current_val - invested
        positions.append({
            "symbol": symbol,
            "qty": pos["qty"],
            "avg_price": round(pos["avg_price"], 2),
            "current_price": round(float(ltp), 2),
            "invested_inr": round(invested, 2),
            "current_value_inr": round(current_val, 2),
            "pnl_inr": round(pnl, 2),
            "pnl_pct": round((pnl / invested * 100) if invested else 0, 2),
        })
    return json.dumps({"paper_portfolio": positions, "total_positions": len(positions)})


def get_live_portfolio() -> str:
    """
    Fetch real holdings from Zerodha Kite (live mode only).

    Returns
    -------
    str
        JSON string with holdings from Zerodha account.
    """
    if _is_paper_mode():
        return get_paper_portfolio()
    try:
        kite = _get_kite()
        holdings = kite.holdings()
        return json.dumps({"mode": "LIVE", "holdings": holdings})
    except Exception as e:
        logger.error("get_live_portfolio failed: {}", e)
        return json.dumps({"error": str(e)})


if __name__ == "__main__":
    # Quick paper trade test
    os.environ["KITE_PAPER_TRADE"] = "true"
    print(place_nse_order("RELIANCE", "BUY", 5))
    print(get_paper_portfolio())
