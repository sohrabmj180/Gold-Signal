"""Read-only probe for FXEmpire/OANDA M5 index CFD symbols.

This does not change production feeds or publish signals.
"""
import requests

URL = "https://p.fxempire.com/oanda/candles/latest"
CANDIDATES = ("NAS100/USD", "US100/USD", "US30/USD", "NAS100_USD", "US100_USD", "US30_USD")

def main():
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; ZMAXGlobal/1.0)",
        "Accept": "application/json",
    }
    for instrument in CANDIDATES:
        try:
            r = requests.get(
                URL,
                params={"instrument": instrument, "granularity": "M5",
                        "count": 300, "alignmentTimezone": "UTC"},
                headers=headers,
                timeout=20,
            )
            try:
                payload = r.json()
            except ValueError:
                print(f"{instrument}: HTTP {r.status_code}; non-JSON response")
                continue
            candles = payload.get("candles") or []
            complete = [c for c in candles if c.get("complete") is True]
            returned = payload.get("instrument")
            granularity = payload.get("granularity")
            if r.status_code == 200 and complete and returned in (instrument, instrument.replace("/", "_")) and granularity == "M5":
                print(f"PASS {instrument}: returned={returned}, complete_M5={len(complete)}, latest={complete[-1].get('time')}")
            else:
                err = payload.get("error") or payload.get("message") or payload.get("detail") or "symbol not accepted / no candles"
                print(f"NO {instrument}: HTTP {r.status_code}, returned={returned}, granularity={granularity}, candles={len(complete)}, detail={str(err)[:160]}")
        except requests.RequestException as exc:
            print(f"ERROR {instrument}: {type(exc).__name__}: {exc}")

if __name__ == "__main__":
    main()
