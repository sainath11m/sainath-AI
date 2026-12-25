"""SAINATH AI safe signal engine.

Input is normalized OHLC candles supplied by a permitted data adapter.
This module never connects to a broker and never places orders.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Any
import json
import os
import urllib.request

@dataclass
class Signal:
    symbol: str
    decision: str
    score: int
    reason: str
    candle_time: str
    generated_at: str
    data_age_seconds: float | None

def ema(values: list[float], period: int) -> float:
    k = 2 / (period + 1)
    out = values[0]
    for value in values[1:]:
        out = value * k + out * (1 - k)
    return out

def rsi(values: list[float], period: int = 14) -> float:
    changes = [values[i] - values[i-1] for i in range(1, len(values))]
    if len(changes) < period:
        raise ValueError("not enough candles for RSI")
    gains = [max(x, 0) for x in changes]
    losses = [max(-x, 0) for x in changes]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(changes)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0:
        return 100.0
    return 100 - 100 / (1 + avg_gain / avg_loss)

def analyse(symbol: str, candles: list[dict[str, Any]], max_age_seconds: int = 1200) -> Signal:
    now = datetime.now(timezone.utc)
    generated = now.isoformat()
    if len(candles) < 60:
        return Signal(symbol, "WAIT", 0, "Need at least 60 completed candles.", "", generated, None)
    try:
        closes = [float(c["close"]) for c in candles if not c.get("isOpen", False)]
        stamp = str(candles[-1].get("time") or candles[-1].get("openTime") or "")
        if len(closes) < 60 or any(x <= 0 for x in closes):
            raise ValueError("invalid or incomplete OHLC series")
        parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        age = max(0.0, (now - parsed).total_seconds())
        if age > max_age_seconds:
            return Signal(symbol, "WAIT", 0, "Market data is stale; no signal.", stamp, generated, age)
        fast, slow = ema(closes, 20), ema(closes, 50)
        momentum = rsi(closes)
        # MACD direction using EMA(12)-EMA(26) and its recent signal proxy.
        macd_series = []
        for i in range(35, len(closes) + 1):
            part = closes[:i]
            macd_series.append(ema(part, 12) - ema(part, 26))
        macd_line = macd_series[-1]
        macd_signal = sum(macd_series[-9:]) / min(9, len(macd_series))
        bull = fast > slow and macd_line > macd_signal and 50 <= momentum < 68
        bear = fast < slow and macd_line < macd_signal and 32 < momentum <= 50
        score = sum([fast > slow, macd_line > macd_signal, momentum >= 50]) if bull else sum([fast < slow, macd_line < macd_signal, momentum <= 50]) if bear else 0
        if bull:
            decision, reason = "BUY", "Bullish EMA trend, MACD confirmation and RSI in momentum range. Candidate only."
        elif bear:
            decision, reason = "SELL", "Bearish EMA trend, MACD confirmation and RSI in momentum range. Candidate only."
        else:
            decision, reason = "WAIT", "Indicators are not sufficiently aligned."
        return Signal(symbol, decision, int(score), reason, stamp, generated, age)
    except Exception as exc:
        return Signal(symbol, "WAIT", 0, f"Data validation failed: {exc}", "", generated, None)

def main() -> None:
    endpoint = os.getenv("SAINATH_MARKET_DATA_URL", "").strip()
    if not endpoint:
        print(json.dumps({"status":"needs_configuration","message":"Set SAINATH_MARKET_DATA_URL to a permitted normalized OHLC JSON endpoint. No live scan was run."}))
        return
    req = urllib.request.Request(endpoint, headers={"Accept":"application/json","User-Agent":"SainathAI/0.1"})
    with urllib.request.urlopen(req, timeout=15) as response:
        payload = json.loads(response.read().decode("utf-8"))
    # Expected payload: {"instruments":[{"symbol":"EURUSD","candles":[{"time":"...Z","close":1.1}, ...]}]}
    results = [asdict(analyse(item["symbol"], item["candles"])) for item in payload.get("instruments", [])]
    print(json.dumps({"status":"ok","count":len(results),"signals":results}, indent=2))

if __name__ == "__main__":
    main()
