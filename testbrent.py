"""
testbrent.py - READ ONLY. Which iTick endpoint / code gives Brent crude candles, and which kType is which timeframe?
Uses the secret ITICK_KEY2 (falls back to ITICK_KEY); the key never appears in the output.  Writes brent_test.txt.
Sends nothing, changes nothing.  The free plan allows 5 requests per minute, so the run takes a few minutes."""
import os, sys, time, json, datetime as dt
import requests

KEY = os.getenv("ITICK_KEY2") or os.getenv("ITICK_KEY", "")
HOST = "https://api-free.itick.org"
PRODUCTS = ["forex", "indices", "future"]
CODES = ["UKOIL", "BRENT", "XBRUSD", "BCOUSD"]
REGION = "GB"

def scrub(x):
    s = str(x)
    return s.replace(KEY, "***") if KEY else s

def bars(payload):
    d = payload.get("data") if isinstance(payload, dict) else None
    if isinstance(d, dict):
        d = d.get("list") or d.get("data") or d.get("items")
    return d if isinstance(d, list) else None

def call(product, code, ktype, limit=40, region=REGION, get=requests.get, now=None):
    """-> (ok, text). On success the text shows the bar spacing in minutes, which tells the timeframe of this kType."""
    now = time.time() if now is None else now
    tag = f"{product}/kline region={region} code={code} kType={ktype}"
    try:
        r = get(f"{HOST}/{product}/kline", params={"region": region, "code": code, "kType": ktype, "limit": limit},
                headers={"accept": "application/json", "token": KEY}, timeout=30)
        j = r.json()
    except Exception as e:
        return False, f"{tag}: request failed ({type(e).__name__})"
    b = bars(j)
    if b and isinstance(b[0], dict) and "t" in b[0]:
        ts = sorted(x["t"] / 1000 if x["t"] > 1e11 else x["t"] for x in b)
        gaps = sorted(round((ts[i + 1] - ts[i]) / 60, 2) for i in range(len(ts) - 1))
        med = gaps[len(gaps) // 2] if gaps else None
        newest = dt.datetime.fromtimestamp(ts[-1], dt.timezone.utc).strftime("%Y-%m-%d %H:%M")
        return True, f"{tag}: OK {len(b)} bars, typical spacing {med} min, newest {newest} UTC (age {(now - ts[-1]) / 60:.0f} min), close {b[-1].get('c')}"
    return False, f"{tag}: HTTP {getattr(r, 'status_code', '?')}  answer: {scrub(json.dumps(j, ensure_ascii=False))[:200]}"

def main():
    if not KEY:
        print("ITICK_KEY2 / ITICK_KEY is not set"); return 1
    lines = ["=== Brent / timeframe test on iTick (read only) ===", "time now: " + dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "",
             "--- step 1: where is Brent? (kType=2 = 5-minute) ---"]
    found = None
    for p in PRODUCTS:
        for c in CODES:
            ok, text = call(p, c, 2); lines.append(text); time.sleep(13)
            if ok and not found:
                found = (p, c)
    lines.append("")
    if found:
        lines.append(f"--- step 2: kType 1..10 on {found[0]} / {found[1]} (spacing = timeframe) ---")
        for k in range(1, 11):
            lines.append(call(found[0], found[1], k)[1]); time.sleep(13)
    else:
        lines.append("Brent was not found with these endpoints/codes.")
    text = "\n".join(lines)
    print(text)
    open("brent_test.txt", "w", encoding="utf-8").write(text + "\n")
    return 0

if __name__ == "__main__":
    sys.exit(main())
