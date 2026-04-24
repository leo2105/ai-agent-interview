"""Finance tools using yfinance for real-time and historical stock prices."""
import json
from datetime import datetime

import yfinance as yf
from langchain_core.tools import tool


def _download(ticker: str, period: str = "5d", interval: str = "1d") -> "yf.core.classes.TickerData | None":
    """Wrapper around yf.download with consistent settings."""
    df = yf.download(
        ticker,
        period=period,
        interval=interval,
        progress=False,
        auto_adjust=True,
    )
    return df if not df.empty else None


@tool
def retrieve_realtime_stock_price(ticker: str) -> str:
    """Get the current (real-time) stock price for a given ticker symbol.

    Args:
        ticker: Stock ticker symbol, e.g. 'AMZN' for Amazon.

    Returns:
        JSON string with the current price and metadata.
    """
    try:
        symbol = ticker.upper()

        # Try intraday first, fall back to daily
        df = _download(symbol, period="1d", interval="1m")
        if df is None:
            df = _download(symbol, period="5d", interval="1d")

        if df is None:
            return json.dumps({"error": "No price data returned by Yahoo Finance", "ticker": symbol})

        # Flatten MultiIndex columns if present (yfinance >= 0.2.52 returns MultiIndex)
        if isinstance(df.columns, type(df.columns)) and hasattr(df.columns, "droplevel"):
            try:
                df.columns = df.columns.droplevel(1)
            except Exception:
                pass

        price = round(float(df["Close"].iloc[-1]), 4)

        # Previous close: last row of daily data
        daily = _download(symbol, period="5d", interval="1d")
        previous_close = None
        if daily is not None and len(daily) >= 2:
            try:
                if hasattr(daily.columns, "droplevel"):
                    daily.columns = daily.columns.droplevel(1)
            except Exception:
                pass
            previous_close = round(float(daily["Close"].iloc[-2]), 4)

        change = round(price - previous_close, 4) if previous_close else None
        change_pct = round((change / previous_close) * 100, 2) if previous_close else None

        return json.dumps({
            "ticker": symbol,
            "current_price": price,
            "currency": "USD",
            "previous_close": previous_close,
            "change": change,
            "change_percent": change_pct,
            "as_of": df.index[-1].isoformat(),
            "timestamp": datetime.utcnow().isoformat() + "Z",
        })
    except Exception as e:
        return json.dumps({"error": str(e), "ticker": ticker})


@tool
def retrieve_historical_stock_price(
    ticker: str,
    period: str = "1mo",
    start_date: str = "",
    end_date: str = "",
) -> str:
    """Get historical stock prices for a given ticker.

    Args:
        ticker: Stock ticker symbol, e.g. 'AMZN'.
        period: Time period shorthand. Options: '1d', '5d', '1mo', '3mo', '6mo',
                '1y', '2y', '5y', 'ytd', 'max'. Used when start_date/end_date
                are not provided.
        start_date: Start date in YYYY-MM-DD format (optional, overrides period).
        end_date: End date in YYYY-MM-DD format (optional, overrides period).

    Returns:
        JSON string with OHLCV data and summary statistics.
    """
    try:
        symbol = ticker.upper()

        if start_date:
            kwargs = {"start": start_date}
            if end_date:
                kwargs["end"] = end_date
            df = yf.download(symbol, progress=False, auto_adjust=True, **kwargs)
        else:
            df = yf.download(symbol, period=period, progress=False, auto_adjust=True)

        if df is None or df.empty:
            return json.dumps({"error": "No data found", "ticker": symbol, "period": period})

        # Flatten MultiIndex if present
        try:
            if hasattr(df.columns, "droplevel"):
                df.columns = df.columns.droplevel(1)
        except Exception:
            pass

        records = [
            {
                "date": idx.strftime("%Y-%m-%d"),
                "open": round(float(row["Open"]), 4),
                "high": round(float(row["High"]), 4),
                "low": round(float(row["Low"]), 4),
                "close": round(float(row["Close"]), 4),
                "volume": int(row["Volume"]),
            }
            for idx, row in df.iterrows()
        ]

        return json.dumps({
            "ticker": symbol,
            "period_requested": period if not start_date else f"{start_date} to {end_date or 'today'}",
            "start": records[0]["date"],
            "end": records[-1]["date"],
            "trading_days": len(records),
            "open_first_day": records[0]["open"],
            "close_last_day": records[-1]["close"],
            "highest_close": max(r["close"] for r in records),
            "lowest_close": min(r["close"] for r in records),
            "avg_close": round(sum(r["close"] for r in records) / len(records), 4),
            "data": records,
        })
    except Exception as e:
        return json.dumps({"error": str(e), "ticker": ticker})
