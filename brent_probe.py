import requests
from urllib.parse import quote
from datetime import datetime, timedelta, timezone

HOSTS = ["https://query1.finance.yahoo.com", "https://query2.finance.yahoo.com"]
SYMBOLS = ["BZ=F", "BZT=F", "BRN=F", "LCO=F", "UKOIL", "COIL", "LCOc1"]
CASES = [("5m", "5d"), ("15m", "5d"), ("60m", "60d"), ("1d", "1y")]
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131 Safari/537.36", "Accept": "application/json"}

for host in HOSTS:
    for symbol in SYMBOLS:
        for interval, period in CASES:
            try:
                url = f"{host}/v8/finance/chart/{quote(symbol, safe='')}"
                r = requests.get(url, params={"range": period, "interval": interval, "events": "history", "includePrePost": "true"}, headers=HEADERS, timeout=20)
                payload = r.json() if r.status_code == 200 else {}
                chart = payload.get("chart", {})
                result = (chart.get("result") or [None])[0]
                if not result:
                    err = chart.get("error") or f"HTTP {r.status_code}"
                    print(f"PROBE {host.split('//')[1]} {symbol} {interval}: FAIL {str(err)[:120]}")
                    continue
                ts = result.get("timestamp") or []
                q = result.get("indicators", {}).get("quote", [{}])[0]
                opens = q.get("open") or []
                valid = sum(1 for i in range(min(len(ts),len(opens))) if opens[i] is not None)
                latest = ts[-1] if ts else None
                print(f"PROBE {host.split('//')[1]} {symbol} {interval}: rows={valid} latest_epoch={latest}")
            except Exception as e:
                print(f"PROBE {host.split('//')[1]} {symbol} {interval}: EXC {type(e).__name__} {str(e)[:100]}")

# Free no-key CFD OHLC candidate from AlgoSpecial. Probe exact strategy timeframes.
end = datetime.now(timezone.utc).date()
for tf, days in [("M5", 7), ("H1", 60)]:
    start = end - timedelta(days=days)
    params = {"symbol": "UKOIL", "tf": tf, "from": start.isoformat(), "to": end.isoformat(), "format": "json"}
    try:
        r = requests.get("https://www.algospecial.com/api/ohlc.php", params=params, headers=HEADERS, timeout=30)
        print(f"ALGOSPECIAL {tf}: HTTP {r.status_code}")
        data = r.json() if r.status_code == 200 else {}
        rows = data.get("data") or []
        print(f"ALGOSPECIAL {tf}: rows={len(rows)} keys={list(data.keys())[:12]}")
        if rows:
            print(f"ALGOSPECIAL {tf}: first={rows[0]} last={rows[-1]}")
        else:
            print(f"ALGOSPECIAL {tf}: response={str(data)[:500]}")
    except Exception as e:
        print(f"ALGOSPECIAL {tf}: EXC {type(e).__name__} {str(e)[:150]}")
try:
    q = requests.get("https://www.algospecial.com/api/data-quality.php", params={"symbol":"UKOIL","tf":"M5"}, headers=HEADERS, timeout=30)
    print(f"ALGOSPECIAL QUALITY: HTTP {q.status_code} {q.text[:1200]}")
except Exception as e:
    print(f"ALGOSPECIAL QUALITY: EXC {type(e).__name__} {str(e)[:150]}")

# Probe Biquote live Brent CFD endpoint and candle intervals.
for base in ["https://biquote.io", "https://api.biquote.io"]:
    for path in ["/api/UKOIL", "/api/UKOIL/ohlc?interval=5m", "/api/UKOIL/ohlc?interval=1h"]:
        try:
            r = requests.get(base + path, headers=HEADERS, timeout=20)
            print(f"BIQUOTE {base}{path}: HTTP {r.status_code} body={r.text[:1200]}")
        except Exception as e:
            print(f"BIQUOTE {base}{path}: EXC {type(e).__name__} {str(e)[:120]}")
