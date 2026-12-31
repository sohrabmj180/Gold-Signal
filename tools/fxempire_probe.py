import json
import requests

URL = "https://p.fxempire.com/oanda/candles/latest"
CANDIDATES = ["BCO/USD", "BCO_USD", "BCOUSD", "BRENT/USD", "UKOIL/USD"]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; Gold-Signal/1.0)",
    "Accept": "application/json",
}

working = []
for instrument in CANDIDATES:
    try:
        response = requests.get(
            URL,
            params={
                "instrument": instrument,
                "granularity": "M5",
                "count": 5,
                "alignmentTimezone": "UTC",
            },
            headers=HEADERS,
            timeout=20,
        )
        print(f"\nINSTRUMENT={instrument} HTTP={response.status_code}")
        if response.status_code != 200:
            print(response.text[:250])
            continue
        payload = response.json()
        if isinstance(payload, dict):
            candles = payload.get("candles") or payload.get("latestCandles") or []
        elif isinstance(payload, list):
            candles = payload
        else:
            candles = []
        print("TOP_LEVEL:", list(payload)[:12] if isinstance(payload, dict) else "list")
        print("CANDLES_COUNT:", len(candles))
        if candles:
            print("LATEST_CANDLE:", json.dumps(candles[-1], ensure_ascii=False)[:1200])
            working.append(instrument)
        else:
            print("BODY:", json.dumps(payload, ensure_ascii=False)[:800])
    except Exception as exc:
        print(f"ERROR {instrument}: {type(exc).__name__}: {exc}")

if not working:
    raise SystemExit("No candidate returned candle data; production source unchanged.")
print("\nWORKING_CANDIDATES:", working)
