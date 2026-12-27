
import requests
import datetime as dt
import time

SYMBOLS = {
    "^DJI": "Dow Jones",
    "^NDX": "Nasdaq 100",
}

def test_symbol(symbol, name):
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        + requests.utils.quote(symbol)
    )

    params = {
        "interval": "5m",
        "range": "5d"
    }

    headers = {"User-Agent": "Mozilla/5.0"}

    try:
        response = requests.get(
            url, params=params, headers=headers, timeout=25
        )
        response.raise_for_status()
        data = response.json()["chart"]["result"][0]

        timestamps = data.get("timestamp", [])
        quote = data["indicators"]["quote"][0]
        closes = quote.get("close", [])

        valid = [
            (ts, close)
            for ts, close in zip(timestamps, closes)
            if close is not None
        ]

        if not valid:
            return f"{name}: NO DATA"

        last_ts, last_close = valid[-1]
        last_time = dt.datetime.fromtimestamp(
            last_ts, dt.timezone.utc
        ).strftime("%Y-%m-%d %H:%M UTC")

        return (
            f"{name}: OK\n"
            f"Symbol: {symbol}\n"
            f"Valid candles: {len(valid)}\n"
            f"Latest candle: {last_time}\n"
            f"Latest close: {last_close}\n"
            f"Enough for 250 candles: {len(valid) >= 250}"
        )

    except Exception as error:
        return f"{name}: ERROR ({type(error).__name__})"


def main():
    results = [
        "=== YAHOO FINANCE 5-DAY TEST ===",
        "Time: " + dt.datetime.now(dt.timezone.utc).isoformat(),
        ""
    ]

    for symbol, name in SYMBOLS.items():
        results.append(test_symbol(symbol, name))
        results.append("")
        time.sleep(2)

    output = "\n".join(results)

    print(output)

    with open("symbols_test.txt", "w", encoding="utf-8") as file:
        file.write(output + "\n")


if __name__ == "__main__":
    main()
