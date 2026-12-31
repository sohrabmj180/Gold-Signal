import requests
from urllib.parse import quote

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
                    print(f"PROBE {host.split('//')[1]} {symbol} {interval}: FAIL {str(err)[:160]}")
                    continue
                ts = result.get("timestamp") or []
                q = result.get("indicators", {}).get("quote", [{}])[0]
                opens = q.get("open") or []
                valid = sum(1 for i in range(min(len(ts),len(opens))) if opens[i] is not None)
                latest = ts[-1] if ts else None
                print(f"PROBE {host.split('//')[1]} {symbol} {interval}: rows={valid} latest_epoch={latest}")
            except Exception as e:
                print(f"PROBE {host.split('//')[1]} {symbol} {interval}: EXC {type(e).__name__} {str(e)[:120]}")
