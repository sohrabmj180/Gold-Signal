import json
from datetime import datetime, timezone
import requests

# FXEmpire exposes OANDA BCO/USD candles; validate completed M5 bars only.
URL = "https://p.fxempire.com/oanda/candles/latest"
INSTRUMENT = "BCO/USD"
GRANULARITY = "M5"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; Gold-Signal/1.0)",
    "Accept": "application/json",
}

response = requests.get(
    URL,
    params={
        "instrument": INSTRUMENT,
        "granularity": GRANULARITY,
        "count": 800,
        "alignmentTimezone": "UTC",
    },
    headers=HEADERS,
    timeout=30,
)
print("HTTP_STATUS:", response.status_code)
response.raise_for_status()
payload = response.json()
if payload.get("instrument") not in (INSTRUMENT, "BCO_USD"):
    raise SystemExit(f"Unexpected instrument in response: {payload.get('instrument')}")
if payload.get("granularity") != GRANULARITY:
    raise SystemExit(f"Unexpected granularity: {payload.get('granularity')}")

candles = payload.get("candles") or []
print("RAW_CANDLES:", len(candles))
valid = []
bad = 0
for candle in candles:
    if candle.get("complete") is not True:
        continue
    try:
        ts = datetime.fromisoformat(candle["time"].replace("Z", "+00:00"))
        mid = candle["mid"]
        o, h, l, c = (float(mid[k]) for k in ("o", "h", "l", "c"))
        if min(o, h, l, c) <= 0 or h < max(o, l, c) or l > min(o, h, c):
            bad += 1
            continue
        valid.append((ts, o, h, l, c))
    except (KeyError, TypeError, ValueError):
        bad += 1

valid.sort(key=lambda x: x[0])
dedup = {row[0]: row for row in valid}
valid = [dedup[t] for t in sorted(dedup)]
print("CLOSED_VALID_CANDLES:", len(valid))
print("INVALID_CANDLES:", bad)
if not valid:
    raise SystemExit("No valid completed M5 candles returned.")

now = datetime.now(timezone.utc)
latest_open, o, h, l, c = valid[-1]
latest_close = latest_open.timestamp() + 300
lag_seconds = now.timestamp() - latest_close
print("LATEST_CLOSED_OPEN_UTC:", latest_open.isoformat())
print("LATEST_CLOSED_CLOSE_UTC:", datetime.fromtimestamp(latest_close, timezone.utc).isoformat())
print("LATEST_CLOSED_OHLC:", {"open": o, "high": h, "low": l, "close": c})
print("LATEST_CLOSED_LAG_SECONDS:", round(lag_seconds, 1))
print("FIRST_CLOSED_UTC:", valid[0][0].isoformat())
print("CLOSED_CANDLE_SPAN_HOURS:", round((valid[-1][0] - valid[0][0]).total_seconds()/3600, 2))

if len(valid) < 250:
    raise SystemExit(f"Insufficient history for current strategy: {len(valid)} < 250")
if lag_seconds < -60 or lag_seconds > 900:
    raise SystemExit(f"Latest completed candle is outside freshness window: {lag_seconds:.1f}s")
print("RESULT: PASS - FXEmpire/OANDA BCO/USD returned >=250 valid closed M5 candles with fresh latest candle.")
