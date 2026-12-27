"""Scheduled, paper-only SAINATH AI scanner.

Reads normalized OHLC data from SAINATH_MARKET_DATA_URL.
Never connects to a broker or places orders. State is persisted by the
GitHub Actions workflow on the dedicated agent-state branch.
"""
from __future__ import annotations
import json, os, sys, urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

STATE = Path("paper-state.json")
OUT = Path("agent-report.json")
START_BALANCE = 1000.0
RISK_FRACTION = 0.01
MAX_DAILY_LOSS = 0.03
MAX_TRADES_PER_DAY = 10
PAYOUT = float(os.getenv("SAINATH_PAYOUT_ASSUMPTION", "80"))
MAX_QUOTE_AGE = 180
EXPIRY_MINUTES = 15

def utcnow():
    return datetime.now(timezone.utc)

def parse_time(value):
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)

def ema(xs, n):
    k=2/(n+1); out=xs[0]
    for x in xs[1:]: out=x*k+out*(1-k)
    return out

def rsi(xs, n=14):
    ds=[xs[i]-xs[i-1] for i in range(1,len(xs))]
    if len(ds)<n: raise ValueError("not enough candles")
    gains=[max(x,0) for x in ds]; losses=[max(-x,0) for x in ds]
    ag=sum(gains[:n])/n; al=sum(losses[:n])/n
    for i in range(n,len(ds)):
        ag=(ag*(n-1)+gains[i])/n; al=(al*(n-1)+losses[i])/n
    return 100.0 if al==0 else 100-100/(1+ag/al)

def analyse(candles):
    complete=[c for c in candles if not c.get("isOpen",False)]
    if len(complete)<60: return "WAIT","Fewer than 60 completed candles",{}
    complete=sorted(complete,key=lambda c:parse_time(c.get("time") or c.get("openTime")))
    xs=[float(c["close"]) for c in complete]
    if any(not (x>0) for x in xs): return "WAIT","Invalid candle price",{}
    stamp=parse_time(complete[-1].get("time") or complete[-1].get("openTime"))
    age=(utcnow()-stamp).total_seconds()
    if age < -60 or age > 1200: return "WAIT","Candle timestamp outside freshness window",{"age":age}
    fast,slow=ema(xs,20),ema(xs,50)
    m=rsi(xs)
    macd=[]
    for i in range(35,len(xs)+1):
        part=xs[:i]; macd.append(ema(part,12)-ema(part,26))
    line=macd[-1]; signal=sum(macd[-9:])/min(9,len(macd))
    if fast>slow and line>signal and 50<=m<68: side="BUY"
    elif fast<slow and line<signal and 32<m<=50: side="SELL"
    else: side="WAIT"
    return side,"EMA20/50 + MACD + RSI confirmation",{
        "rsi":round(m,3),"macd":line,"macd_signal":signal,
        "ema20":fast,"ema50":slow,"candle_time":stamp.isoformat(),"candle_age_seconds":round(age,1)}

def load_state():
    if STATE.exists():
        try: return json.loads(STATE.read_text())
        except Exception: pass
    return {"balance":START_BALANCE,"trades":[],"last_candle":{},"day":utcnow().date().isoformat(),"daily_start":START_BALANCE}

def save_json(path,obj):
    path.write_text(json.dumps(obj,indent=2,sort_keys=True)+"\n")

def fetch_market_data():
    """Fetch raw BiQuote REST data and normalize it to the agent schema.

    SAINATH_MARKET_DATA_URL remains available as an optional custom-feed override.
    Without it, use BiQuote directly; no API key or GitHub secret is required.
    """
    endpoint=os.getenv("SAINATH_MARKET_DATA_URL","").strip()
    if endpoint:
        req=urllib.request.Request(endpoint,headers={"Accept":"application/json","User-Agent":"SainathAI-PaperAgent/1.0"})
        with urllib.request.urlopen(req,timeout=20) as response:
            return json.loads(response.read())

    base=os.getenv("SAINATH_MARKET_DATA_BASE","https://biquote.io").rstrip("/")
    symbols=[s.strip().upper() for s in os.getenv("SAINATH_SYMBOLS","EURUSD").split(",") if s.strip()]
    instruments=[]
    for symbol in symbols:
        headers={"Accept":"application/json","User-Agent":"SainathAI-PaperAgent/1.0"}
        with urllib.request.urlopen(urllib.request.Request(f"{base}/api/{symbol}?allowStale=true",headers=headers),timeout=20) as response:
            quote=json.loads(response.read())
        with urllib.request.urlopen(urllib.request.Request(f"{base}/api/{symbol}/ohlc?interval=15m&limit=100",headers=headers),timeout=20) as response:
            candle_payload=json.loads(response.read())
        bars=candle_payload.get("bars",[])
        candles=[{"time":bar.get("openTime"),"close":bar.get("close"),"isOpen":bar.get("isOpen",False)} for bar in bars]
        instruments.append({"symbol":symbol,"quote":{"timestamp":quote.get("timestamp"),"price":quote.get("mid"),"marketState":quote.get("marketState")},"candles":candles})
    return {"instruments":instruments,"source":"BiQuote REST"}

def main():
    state=load_state(); now=utcnow(); today=now.date().isoformat()
    if state.get("day")!=today:
        state["day"]=today; state["daily_start"]=float(state["balance"])
    endpoint=os.getenv("SAINATH_MARKET_DATA_URL","").strip()
    if not endpoint:
        report={"status":"needs_configuration","decision":"WAIT","message":"Set repository secret SAINATH_MARKET_DATA_URL to a normalized OHLC JSON endpoint. No trades simulated."}
        save_json(OUT,report); print(json.dumps(report)); return 0
    req=urllib.request.Request(endpoint,headers={"Accept":"application/json","User-Agent":"SainathAI-PaperAgent/1.0"})
    try:
        with urllib.request.urlopen(req,timeout=20) as response: payload=json.loads(response.read())
    except Exception as exc:
        report={"status":"data_error","decision":"WAIT","message":str(exc),"generated_at":now.isoformat()}
        save_json(OUT,report); print(json.dumps(report)); return 0
    instruments=payload.get("instruments",[])
    results=[]
    # Settle only from a completed 15m candle at/after expiry, never a later arbitrary tick.
    for trade in state["trades"]:
        if trade.get("status")!="OPEN": continue
        item=next((x for x in instruments if x.get("symbol")==trade["symbol"]),None)
        if not item: continue
        candles=sorted([c for c in item.get("candles",[]) if not c.get("isOpen",False)],
                       key=lambda c:parse_time(c.get("time") or c.get("openTime")))
        due=parse_time(trade["expires_at"])
        eligible=[c for c in candles if parse_time(c.get("time") or c.get("openTime"))>=due]
        if not eligible: continue
        exit_price=float(eligible[0]["close"])
        if exit_price==trade["entry"]: result="DRAW"; pnl=0.0
        elif (trade["side"]=="BUY" and exit_price>trade["entry"]) or (trade["side"]=="SELL" and exit_price<trade["entry"]):
            result="WIN"; pnl=trade["stake"]*trade["payout"]/100
        else: result="LOSS"; pnl=-trade["stake"]
        trade.update(status=result,exit=exit_price,pnl=round(pnl,2),settled_at=now.isoformat())
        state["balance"]=round(float(state["balance"])+pnl,2)
    for item in instruments:
        symbol=str(item.get("symbol","")).upper()
        candles=item.get("candles",[])
        decision,reason,ind=analyse(candles)
        key=ind.get("candle_time")
        quote=item.get("quote") or {}
        quote_time=quote.get("timestamp")
        quote_age=(now-parse_time(quote_time)).total_seconds() if quote_time else 10**9
        quote_price=float(quote.get("price",0) or 0)
        quote_ok=bool(quote_price>0 and -60<=quote_age<=MAX_QUOTE_AGE and quote.get("marketState")=="open")
        open_exists=any(t.get("status")=="OPEN" and t.get("symbol")==symbol for t in state["trades"])
        today_trades=[t for t in state["trades"] if t.get("day")==today]
        daily_loss=max(0.0,float(state["daily_start"])-float(state["balance"]))
        allowed=(decision in ("BUY","SELL") and quote_ok and key and
                 state["last_candle"].get(symbol)!=key and not open_exists and
                 len(today_trades)<MAX_TRADES_PER_DAY and
                 daily_loss < float(state["daily_start"])*MAX_DAILY_LOSS)
        if allowed:
            stake=round(float(state["balance"])*RISK_FRACTION,2)
            state["trades"].append({"symbol":symbol,"side":decision,"entry":quote_price,
                "opened_at":now.isoformat(),"expires_at":(now+timedelta(minutes=EXPIRY_MINUTES)).isoformat(),
                "stake":stake,"payout":PAYOUT,"status":"OPEN","day":today,"candle_time":key})
            state["last_candle"][symbol]=key
        results.append({"symbol":symbol,"decision":decision if quote_ok else "WAIT",
            "reason":reason if quote_ok else "No fresh verified open-market quote; no entry.",
            "quote_ok":quote_ok,"quote_age_seconds":round(quote_age,1) if quote_age<1e8 else None,
            "indicators":ind,"paper_entry_opened":bool(allowed)})
    report={"status":"ok","generated_at":now.isoformat(),"data_source":payload.get("source","custom feed"),"balance":state["balance"],
            "open_trades":sum(t.get("status")=="OPEN" for t in state["trades"]),
            "trades_today":sum(t.get("day")==today for t in state["trades"]),
            "signals":results,"recent_trades":state["trades"][-30:]}
    save_json(STATE,state); save_json(OUT,report); print(json.dumps(report,indent=2))
    return 0

if __name__=="__main__": sys.exit(main())
