"""
NSE Market Data Tool — fetches live quotes, OHLC history,
and fundamentals for Indian stocks using yfinance.

NSE tickers on yfinance use the ".NS" suffix.
  e.g.  RELIANCE → RELIANCE.NS
        INFY     → INFY.NS
        TCS      → TCS.NS

BSE tickers use ".BO" suffix (not used here by default).
"""

import json
import traceback
from typing import Any, Optional

import yfinance as yf
from loguru import logger


def _nse(ticker: str) -> str:
    """Append .NS suffix if not already present."""
    t = ticker.strip().upper()
    if not t.endswith(".NS") and not t.endswith(".BO"):
        t = t + ".NS"
    return t


def _df_to_dict(df: Any) -> Optional[dict]:
    """Convert a pandas DataFrame to a JSON-safe dict."""
    if df is None or (hasattr(df, "empty") and df.empty):
        return None
    try:
        import pandas as pd
        if isinstance(df, pd.DataFrame):
            return json.loads(df.to_json(orient="split", date_format="iso"))
        return None
    except Exception:
        return None


def get_nse_quote(ticker: str) -> str:
    """
    Get current quote for an NSE stock.

    Parameters
    ----------
    ticker : str
        NSE ticker symbol WITHOUT suffix, e.g. "RELIANCE", "TCS", "INFY".
        The .NS suffix is added automatically.

    Returns
    -------
    str
        JSON string with currentPrice, dayHigh, dayLow, volume,
        marketCap, pe_ratio, 52wHigh, 52wLow, sector, industry, etc.
        Returns "{}" on failure.

    Examples
    --------
    >>> get_nse_quote("RELIANCE")
    >>> get_nse_quote("HDFCBANK")
    """
    if not ticker or not ticker.strip():
        return "{}"
    symbol = _nse(ticker)
    try:
        t = yf.Ticker(symbol)
        hist = t.history(period="5d", interval="1d")
        try:
            info = t.info or {}
        except Exception:
            info = {}

        useful_keys = [
            "currentPrice", "previousClose", "open", "dayHigh", "dayLow",
            "regularMarketVolume", "averageVolume", "marketCap",
            "trailingPE", "forwardPE", "priceToBook", "dividendYield",
            "fiftyTwoWeekHigh", "fiftyTwoWeekLow", "fiftyDayAverage",
            "twoHundredDayAverage", "sector", "industry", "longName",
            "shortName", "currency", "exchange", "beta", "earningsGrowth",
            "revenueGrowth", "returnOnEquity", "debtToEquity",
        ]
        filtered_info = {k: info.get(k) for k in useful_keys if k in info}

        out: dict[str, Any] = {
            "symbol": symbol,
            "nse_ticker": ticker.strip().upper(),
            "info": filtered_info,
        }
        if hist is not None and not hist.empty:
            out["recent_history"] = _df_to_dict(hist)

        return json.dumps(out, default=str)
    except Exception as e:
        logger.error("get_nse_quote failed for {}: {}\n{}", symbol, e, traceback.format_exc())
        return "{}"


def get_nse_history(
    ticker: str,
    period: str = "3mo",
    interval: str = "1d",
) -> str:
    """
    Get historical OHLCV data for an NSE stock.

    Parameters
    ----------
    ticker : str
        NSE ticker without suffix, e.g. "WIPRO", "BAJFINANCE".
    period : str
        Data range: 1d, 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y, max. Default "3mo".
    interval : str
        Candle size: 1m, 5m, 15m, 30m, 1h, 1d, 1wk, 1mo. Default "1d".

    Returns
    -------
    str
        JSON string with OHLCV history.
    """
    if not ticker or not ticker.strip():
        return "{}"
    symbol = _nse(ticker)
    try:
        t = yf.Ticker(symbol)
        hist = t.history(period=period, interval=interval)
        return json.dumps(
            {"symbol": symbol, "period": period, "interval": interval, "history": _df_to_dict(hist)},
            default=str,
        )
    except Exception as e:
        logger.error("get_nse_history failed for {}: {}", symbol, e)
        return "{}"


def get_nse_fundamentals(ticker: str) -> str:
    """
    Get financial statements and fundamentals for an NSE stock.

    Parameters
    ----------
    ticker : str
        NSE ticker without suffix, e.g. "AXISBANK", "MARUTI".

    Returns
    -------
    str
        JSON string with income_stmt, balance_sheet, cashflow, info.
    """
    if not ticker or not ticker.strip():
        return "{}"
    symbol = _nse(ticker)
    try:
        t = yf.Ticker(symbol)
        try:
            info = t.info or {}
        except Exception:
            info = {}

        out: dict[str, Any] = {"symbol": symbol}
        for attr in ["income_stmt", "balance_sheet", "cashflow",
                     "quarterly_income_stmt", "quarterly_balance_sheet"]:
            try:
                val = getattr(t, attr, None)
                if val is not None and hasattr(val, "empty") and not val.empty:
                    out[attr] = _df_to_dict(val)
            except Exception:
                pass
        out["info"] = {
            k: info.get(k)
            for k in ["totalRevenue", "grossProfits", "ebitda", "netIncomeToCommon",
                      "totalDebt", "totalCash", "freeCashflow", "returnOnEquity",
                      "returnOnAssets", "operatingMargins", "profitMargins",
                      "revenueGrowth", "earningsGrowth"]
            if k in info
        }
        return json.dumps(out, default=str)
    except Exception as e:
        logger.error("get_nse_fundamentals failed for {}: {}", symbol, e)
        return "{}"


def search_nse_stock(company_name: str) -> str:
    """
    Try to resolve a company name to its NSE ticker by searching yfinance.

    Parameters
    ----------
    company_name : str
        Full or partial company name, e.g. "Reliance Industries", "HDFC Bank".

    Returns
    -------
    str
        JSON string with best-guess ticker and info.
    """
    # yfinance doesn't have a search API, so we try common name→ticker mappings
    NAME_MAP = {
        "reliance": "RELIANCE", "tcs": "TCS", "infosys": "INFY", "infy": "INFY",
        "hdfc bank": "HDFCBANK", "hdfcbank": "HDFCBANK", "icici bank": "ICICIBANK",
        "icicibank": "ICICIBANK", "sbi": "SBIN", "state bank": "SBIN",
        "wipro": "WIPRO", "hcl": "HCLTECH", "bajaj finance": "BAJFINANCE",
        "bajfinance": "BAJFINANCE", "kotak": "KOTAKBANK", "axis bank": "AXISBANK",
        "airtel": "BHARTIARTL", "bharti airtel": "BHARTIARTL",
        "maruti": "MARUTI", "l&t": "LT", "larsen": "LT",
        "titan": "TITAN", "asian paints": "ASIANPAINT",
        "nestle": "NESTLEIND", "ultratech": "ULTRACEMCO",
        "zomato": "ZOMATO", "eternal": "ZOMATO",
        "m&m": "M&M", "mahindra": "M&M",
        "ntpc": "NTPC", "ongc": "ONGC", "power grid": "POWERGRID",
        "adani ports": "ADANIPORTS", "adani enterprises": "ADANIENT",
        "sun pharma": "SUNPHARMA", "cipla": "CIPLA", "dr reddy": "DRREDDY",
        "divis lab": "DIVISLAB", "bel": "BEL", "bhel": "BHEL",
        "mazagon dock": "MAZDOCK", "hindustan zinc": "HINDZINC",
        "varun beverages": "VBL",
    }
    key = company_name.strip().lower()
    nse_ticker = None
    for name, ticker in NAME_MAP.items():
        if name in key or key in name:
            nse_ticker = ticker
            break

    if not nse_ticker:
        # try treating the input as a ticker directly
        nse_ticker = company_name.strip().upper().replace(" ", "")

    return get_nse_quote(nse_ticker)


if __name__ == "__main__":
    # Quick test
    print(json.loads(get_nse_quote("RELIANCE")).get("info", {}).get("currentPrice"))
    print(json.loads(get_nse_quote("INFY")).get("info", {}).get("currentPrice"))
