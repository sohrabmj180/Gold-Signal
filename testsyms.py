"""
testsyms.py - READ ONLY. Which index symbols can we get 5-minute candles for?  Sends nothing, changes nothing.
Run from GitHub Actions (workflow "TestSyms"): uses the secret TD_KEY (it never appears in the output).
Writes symbols_test.txt.
"""
import os, sys, time, datetime as dt
import requests

KEY = os.getenv("TD_KEY", "")
TD = ["DJI", "NDX", "IXIC", "SPX", "US30", "NAS100", "DJIA", "XAU/USD"]
YF = [("^DJI", "Dow Jones index"), ("^NDX", "Nasdaq 100 index"), ("YM=F", "Dow futures"), ("NQ=F", "Nasdaq 100 futures")]

def scrub(x):
    s = str(x)
    return s.replace(KEY, "***") if KEY else s

def td(sym, get=requests.get):
    try:
        j = get("https://api.twelvedata.com/time_series", params={"symbol": sym, "interval": "5min", "outputsize": 3,
                                                                     "timezone": "UTC", "apikey": KEY}, timeout=20).json()
    except Exception as e:
        return f"TD  {sym}: request failed ({type(e).__name__})"
    if isinstance(j, dict) and j.get("status") == "ok" and j.get("values"):
        v, m = j["values"][0], j.get("meta", {})
        return f"TD  {sym}: OK  last candle {v['datetime']} UTC  close {v['close']}  ({m.get('exchange', '?')}, {m.get('type', '?')})"
    return f"TD  {sym}: ERROR {j.get('code')}  {scrub(j.get('message', ''))[:170]}"

def yahoo(sym, label, get=requests.get, now=None):
    now = time.time() if now is None else now
    try:
        j = get("https://query1.finance.yahoo.com/v8/finance/chart/" + requests.utils.quote(sym),
                params={"interval": "5m", "range": "1d"}, headers={"User-Agent": "Mozilla/5.0"}, timeout=20).json()
        res = j["chart"]["result"][0]
        ts, q = res["timestamp"], res["indicators"]["quote"][0]
        i = max(k for k in range(len(ts)) if q["close"][k] is not None)
        when = dt.datetime.fromtimestamp(ts[i], dt.timezone.utc).strftime("%Y-%m-%d %H:%M")
        return f"YF  {sym} ({label}): OK  last candle {when} UTC  age {(now - ts[i]) / 60:.0f} min  close {q['close'][i]:.2f}  ({len(ts)} candles in 1 day)"
    except Exception as e:
        return f"YF  {sym} ({label}): failed ({type(e).__name__})"

def main():
    if not KEY:
        print("TD_KEY is not set"); return 1
    lines = ["=== symbol test (read only) ===", "time now: " + dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
             "", "--- Twelve Data (5-minute candles, with your key) ---"]
    for s in TD:
        lines.append(td(s)); time.sleep(8)                     # free plan: 8 requests per minute
    lines += ["", "--- Yahoo Finance (no key; 'age' = how old the newest candle is) ---"]
    for s, label in YF:
        lines.append(yahoo(s, label)); time.sleep(1)
    lines += ["", "NOTE: US index markets are closed on weekends and outside US hours; an old 'last candle' then is normal."]
    text = "\n".join(lines)
    print(text)
    open("symbols_test.txt", "w", encoding="utf-8").write(text + "\n")
    return 0

if __name__ == "__main__":
    sys.exit(main())
