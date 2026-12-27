
import requests
import datetime as dt
import time

SYMBOLS = {
    "^DJI": "Dow Jones Index",
    "^NDX": "Nasdaq 100 Index",
    "YM=F": "Dow Futures",
    "NQ=F": "Nasdaq Futures",
}

def test_symbol(symbol, name):
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        + requests.utils.quote(symbol)
    )

    params = {"interval": "5m", "range": "5d"}
    headers = {"User-Agent": "Mozilla/5.0"}

    try:
        response = requests.get(
            url, params=params, headers=headers, timeout=25
        )
        response.raise_for_status()

        result = response.json()["chart"]["result"]
        if not result:
            return f"{name}: NO DATA"

        data = result[0]
        timestamps = data.get("timestamp", [])
        quote = data["indicators"]["quote"][0]

        fields = ["open", "high", "low", "close"]
        valid = []

        for i, ts in enumerate(timestamps):
            candle = {
                field: quote.get(field, [None] * len(timestamps))[i]
                for field in fields
            }

            if all(v is not None for v in candle.values()):
                o, h, l, c = (
                    candle["open"], candle["high"],
                    candle["low"], candle["close"]
                )

                if l <= min(o, c) and h >= max(o, c) and h >= l:
                    valid.append((ts, candle))

        if not valid:
            return f"{name}: NO VALID OHLC DATA"

        last_ts, last = valid[-1]
        last_time = dt.datetime.fromtimestamp(
            last_ts, dt.timezone.utc
        ).strftime("%Y-%m-%d %H:%M UTC")

        age = (
            dt.datetime.now(dt.timezone.utc).timestamp() - last_ts
        ) / 60

        return (
            f"{name}: OK\n"
            f"Symbol: {symbol}\n"
            f"Valid OHLC candles: {len(valid)}\n"
            f"Latest candle: {last_time}\n"
            f"Age in minutes: {age:.0f}\n"
            f"Open: {last['open']}\n"
            f"High: {last['high']}\n"
            f"Low: {last['low']}\n"
            f"Close: {last['close']}\n"
            f"Enough for 250 candles: {len(valid) >= 250}"
        )

    except Exception as error:
        return f"{name}: ERROR ({type(error).__name__})"


def main():
    results = [
        "=== YAHOO FINANCE OHLC TEST ===",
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
