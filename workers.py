"""
NSE AutoHedge Workers — OpenAI-native pipeline
================================================
4-agent pipeline using openai directly (no swarms dependency).
Director → Quant → Risk → Execution

Each agent is just an OpenAI chat completion call with:
- A system prompt tuned for Indian markets
- Access to NSE market data via function calling
- Results passed forward to the next agent
"""

import json
import os
from typing import Any

from loguru import logger
from openai import OpenAI

from prompts import (
    DIRECTOR_PROMPT,
    QUANT_PROMPT,
    RISK_PROMPT,
    EXECUTION_PROMPT,
    SENTIMENT_PROMPT,
    DIRECTOR_TICKER_PROMPT,
    QUANT_ANALYSIS_PROMPT,
    RISK_ASSESSMENT_PROMPT,
    EXECUTION_ORDER_PROMPT,
)
from tools.nse_market_data import (
    get_nse_quote,
    get_nse_history,
    get_nse_fundamentals,
)
from tools.kite_trade import (
    place_nse_order,
    get_paper_portfolio,
)

# ── OpenAI client ────────────────────────────────────────────
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
MODEL = os.getenv("MODEL_NAME", "gpt-4o-mini")

# ── Tool definitions for OpenAI function calling ─────────────
NSE_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_nse_quote",
            "description": "Get current price, PE ratio, 52W high/low, sector for an NSE stock.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ticker": {
                        "type": "string",
                        "description": "NSE ticker WITHOUT .NS suffix e.g. RELIANCE, TCS, HDFCBANK"
                    }
                },
                "required": ["ticker"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_nse_history",
            "description": "Get historical OHLCV data for an NSE stock.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ticker": {"type": "string", "description": "NSE ticker e.g. INFY"},
                    "period": {"type": "string", "description": "1mo, 3mo, 6mo, 1y", "default": "3mo"},
                    "interval": {"type": "string", "description": "1d, 1wk", "default": "1d"}
                },
                "required": ["ticker"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_nse_fundamentals",
            "description": "Get income statement, balance sheet, and cashflow for an NSE stock.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ticker": {"type": "string", "description": "NSE ticker e.g. WIPRO"}
                },
                "required": ["ticker"]
            }
        }
    },
]

EXECUTION_TOOLS = NSE_TOOLS + [
    {
        "type": "function",
        "function": {
            "name": "place_nse_order",
            "description": "Place a BUY or SELL order for an NSE stock (paper or live).",
            "parameters": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string", "description": "NSE ticker e.g. RELIANCE"},
                    "transaction_type": {"type": "string", "enum": ["BUY", "SELL"]},
                    "quantity": {"type": "integer", "description": "Number of shares"},
                    "order_type": {"type": "string", "enum": ["MARKET", "LIMIT"], "default": "MARKET"},
                    "price": {"type": "number", "description": "Limit price in INR (only for LIMIT orders)"},
                    "stop_loss": {"type": "number", "description": "Stop loss price in INR"},
                    "take_profit": {"type": "number", "description": "Take profit price in INR"},
                },
                "required": ["symbol", "transaction_type", "quantity"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_paper_portfolio",
            "description": "View current paper portfolio positions and P&L.",
            "parameters": {"type": "object", "properties": {}}
        }
    },
]

# ── Tool dispatcher ──────────────────────────────────────────
TOOL_MAP = {
    "get_nse_quote": get_nse_quote,
    "get_nse_history": get_nse_history,
    "get_nse_fundamentals": get_nse_fundamentals,
    "place_nse_order": place_nse_order,
    "get_paper_portfolio": get_paper_portfolio,
}

def _dispatch_tool(name: str, arguments: dict) -> str:
    fn = TOOL_MAP.get(name)
    if not fn:
        return json.dumps({"error": f"Unknown tool: {name}"})
    try:
        return fn(**arguments)
    except Exception as e:
        return json.dumps({"error": str(e)})


def _run_agent(
    agent_name: str,
    system_prompt: str,
    user_message: str,
    tools: list | None = None,
    max_tool_rounds: int = 5,
) -> str:
    """
    Run a single agent with optional tool use.
    Handles multi-round tool calling automatically.
    """
    logger.info("── {} starting ──", agent_name)
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]

    for round_num in range(max_tool_rounds + 1):
        kwargs: dict[str, Any] = {
            "model": MODEL,
            "messages": messages,
            "temperature": 0.3,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        response = client.chat.completions.create(**kwargs)
        msg = response.choices[0].message

        # No tool calls → done
        if not msg.tool_calls:
            result = msg.content or ""
            logger.info("── {} done ({} chars) ──", agent_name, len(result))
            return result

        # Execute all tool calls in this round
        messages.append(msg)
        for tc in msg.tool_calls:
            fn_name = tc.function.name
            fn_args = json.loads(tc.function.arguments)
            logger.info("  [tool] {}({})", fn_name, list(fn_args.keys()))
            result = _dispatch_tool(fn_name, fn_args)
            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": result,
            })

    # Fallback after max rounds
    final = client.chat.completions.create(
        model=MODEL,
        messages=messages,
        temperature=0.3,
    )
    return final.choices[0].message.content or ""


# ── Individual agent runners ─────────────────────────────────

def run_director(task: str, portfolio_size_inr: float) -> tuple[str, list[str]]:
    """Director: builds thesis and identifies tickers."""
    # First pass: identify tickers
    ticker_msg = DIRECTOR_TICKER_PROMPT.format(task=task)
    ticker_response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": DIRECTOR_PROMPT},
            {"role": "user", "content": ticker_msg},
        ],
        temperature=0.1,
    )
    raw = ticker_response.choices[0].message.content or "[]"
    try:
        # Extract JSON array even if wrapped in markdown
        import re
        match = re.search(r'\[.*?\]', raw, re.DOTALL)
        tickers = json.loads(match.group()) if match else []
    except Exception:
        tickers = []

    if not tickers:
        # Fallback: extract uppercase words as tickers
        import re
        tickers = re.findall(r'\b[A-Z]{2,10}\b', raw)[:4]

    logger.info("Director identified tickers: {}", tickers)

    # Second pass: build full thesis with market data
    thesis = _run_agent(
        agent_name="Director",
        system_prompt=DIRECTOR_PROMPT,
        user_message=(
            f"Task: {task}\n"
            f"Portfolio size: ₹{portfolio_size_inr:,.0f}\n"
            f"Stocks to analyse: {', '.join(tickers)}\n\n"
            f"Fetch live data for each stock and build a detailed trading thesis."
        ),
        tools=NSE_TOOLS,
    )
    return thesis, tickers


def run_quant(stock: str, thesis: str) -> str:
    """Quant agent: technical + statistical analysis."""
    return _run_agent(
        agent_name=f"Quant [{stock}]",
        system_prompt=QUANT_PROMPT,
        user_message=QUANT_ANALYSIS_PROMPT.format(
            stock=stock, thesis=thesis
        ),
        tools=NSE_TOOLS,
    )


def run_risk(stock: str, thesis: str, quant: str, portfolio_size_inr: float) -> str:
    """Risk agent: position sizing and risk metrics."""
    return _run_agent(
        agent_name=f"Risk [{stock}]",
        system_prompt=RISK_PROMPT,
        user_message=RISK_ASSESSMENT_PROMPT.format(
            stock=stock,
            thesis=thesis,
            quant_analysis=quant,
            portfolio_size=f"₹{portfolio_size_inr:,.0f}",
        ),
        tools=NSE_TOOLS,
    )


def run_execution(stock: str, thesis: str, risk: str, allow_orders: bool) -> str:
    """Execution agent: generates and optionally places orders."""
    instruction = (
        "Generate the order parameters. Then call place_nse_order() to execute."
        if allow_orders
        else "Generate the order parameters as JSON but DO NOT call place_nse_order(). Analysis only."
    )
    return _run_agent(
        agent_name=f"Execution [{stock}]",
        system_prompt=EXECUTION_PROMPT,
        user_message=(
            EXECUTION_ORDER_PROMPT.format(
                stock=stock, thesis=thesis, risk_assessment=risk
            )
            + f"\n\n{instruction}"
        ),
        tools=EXECUTION_TOOLS if allow_orders else NSE_TOOLS,
    )
