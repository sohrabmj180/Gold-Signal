"""
testitick.py - READ ONLY. Can iTick (free plan) give 5-minute candles for the Dow Jones / Nasdaq indices, and how fresh are they?
Run from GitHub Actions (workflow "TestIticK"): uses the secret ITICK_KEY (it never appears in the output).
Writes itick_test.txt.   Sends nothing, changes nothing.
"""
import os, sys, time, json, datetime as dt
import requests

KEY = os.getenv("ITICK_KEY", "")
HOSTS = ["https://api-free.itick.org"]
REGIONS = ["US", "GB"]
CODES = ["DJI", "NDX", "US30", "NAS100"]

def scrub(x):
    s = str(x)
    return s.replace(KEY, "***") if KEY else s

def bars(payload):
    """Find the list of candles in whatever shape the API answers with."""
    d = payload.get("data") if isinstance(payload, dict) else None
    if isinstance(d, dict):
        d = d.get("list") or d.get("data") or d.get("items")
    return d if isinstance(d, list) else None

def one(host, region, code, get=requests.get, now=None):
    now = time.time() if now is None else now
    url = f"{host}/indices/kline"
    tag = f"{host.split('//')[1]} indices/kline region={region} code={code}"
    try:
        r = get(url, params={"region": region, "code": code, "kType": 2, "limit": 5},
                headers={"accept": "application/json", "token": KEY}, timeout=20)
    except Exception as e:
        return f"{tag}: request failed ({type(e).__name__})"
    try:
        j = r.json()
    except Exception:
        return f"{tag}: HTTP {r.status_code}, answer is not JSON: {scrub(getattr(r, 'text', ''))[:120]}"
    b = bars(j)
    if b and isinstance(b[0], dict) and "t" in b[0]:
        last = max(b, key=lambda x: x["t"])
        ms = last["t"] if last["t"] > 1e11 else last["t"] * 1000
        when = dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).strftime("%Y-%m-%d %H:%M")
        age = (now - ms / 1000) / 60
        return f"{tag}: OK  {len(b)} bars, newest {when} UTC (age {age:.0f} min), close {last.get('c')}"
    return f"{tag}: HTTP {r.status_code}  answer: {scrub(json.dumps(j, ensure_ascii=False))[:230]}"

def main():
    if not KEY:
        print("ITICK_KEY is not set"); return 1
    lines = ["=== iTick test (read only) ===", "time now: " + dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), ""]
    for h in HOSTS:
        for region in REGIONS:
            for code in CODES:
                lines.append(one(h, region, code)); time.sleep(13)      # free plan: 5 requests per minute
    lines += ["", "NOTE: US index markets are closed on weekends and outside US hours; an old newest bar then is normal."]
    text = "\n".join(lines)
    print(text)
    open("itick_test.txt", "w", encoding="utf-8").write(text + "\n")
    return 0

if __name__ == "__main__":
    sys.exit(main())
