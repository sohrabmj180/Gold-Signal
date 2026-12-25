"""Gann Dual Fan - SHADOW run. It only RECORDS anchor state, levels,
every touch / sweep / breakout of the 7 levels and 8 lines.
It never sends anything to Telegram and never changes the website.
Run: python -m gann.shadow

Needs gann_settings.json with "ENABLED": true (see config.py)
and the secret ITICK_KEY2 / ITICK_KEY.

Files: gann_state.json, gann_events.csv, gann_status.json,
gann_chart.png (+ error_gann.json when something fails).
"""

import csv
import io
import json
import os
import sys
import traceback
import datetime as dt

import pandas as pd

from . import (
    config as K,
    anchors as A,
    touch as T,
    data as D,
    setups as SU,
    trade as TR,
    chart as CH,
)


STATE = "gann_state.json"
EVENTS = "gann_events.csv"
STATUS = "gann_status.json"
ERROR = "error_gann.json"

SETUPS = "gann_setups.csv"
SIGNALS = "gann_signals.csv"
TRADES = "gann_trades.csv"
MESSAGES = "gann_messages.csv"
CHART = "gann_chart.png"

COLS = [
    "time_utc", "symbol", "target", "name", "kind",
    "fan", "label", "event", "direction", "line_price",
    "confluence_count", "confluence", "open", "high",
    "low", "close",
]

SETUP_COLS = [
    "time_utc", "symbol", "setup", "type", "target",
    "side", "from_state", "to_state", "reason",
]

SIGNAL_COLS = [
    "time_utc", "candle_time", "symbol", "type", "side",
    "target", "name", "reference_price", "sl", "risk",
    "tp1", "tp2", "tp3", "tp4", "score", "zone",
    "factors", "reasons", "mode",
]

TRADE_COLS = [
    "time_utc", "symbol", "trade", "type", "side",
    "event", "price", "state", "tp_hit", "result_r",
    "ambiguous", "note",
]

MSG_COLS = [
    "time_utc", "symbol", "trade", "kind", "text",
]

STEP5 = pd.Timedelta(minutes=5)


def _append(path, cols, rows):
    if not rows:
        return

    buf = io.StringIO()

    w = csv.DictWriter(
        buf,
        fieldnames=cols,
        lineterminator="\n",
    )

    if not os.path.exists(path):
        w.writeheader()

    for r in rows:
        w.writerow(r)

    with open(
        path,
        "a",
        encoding="utf-8",
        newline="",
    ) as f:
        f.write(buf.getvalue())


def _read(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def _write(path, text):
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return
    except FileNotFoundError:
        pass

    tmp = path + ".tmp"

    with open(
        tmp,
        "w",
        encoding="utf-8",
        newline="",
    ) as f:
        f.write(text)

    os.replace(tmp, path)


def _row(symbol, e):
    c = e["candle"]

    return {
        "time_utc": e["time"],
        "symbol": symbol,
        "target": e["target"],
        "name": e["name"],
        "kind": e["kind"],
        "fan": e["fan"] or "",
        "label": e["label"] or "",
        "event": e["event"],
        "direction": e["direction"],
        "line_price": round(e["line_price"], 6),
        "confluence_count": e["confluence_count"],
        "confluence": " ".join(e["confluence"]),
        "open": c["Open"],
        "high": c["High"],
        "low": c["Low"],
        "close": c["Close"],
    }


def run(symbol=None, now=None, fetch=None, workdir="."):

    if K.get("MODE") != "shadow":
        raise RuntimeError(
            "the shadow run only works in MODE 'shadow'"
        )

    if not K.get("ENABLED"):
        return {"status": "DISABLED"}

    symbol = symbol or K.get("SYMBOL")

    now = (
        pd.Timestamp.now(tz="UTC")
        if now is None
        else pd.Timestamp(now)
    )

    fetch = fetch or D.fetch

    j = lambda n: os.path.join(workdir, n)

    h1, m5 = fetch(symbol, "1H", 800), fetch(
        symbol, "5M", 1500
    )

    st = _read(
        j(STATE),
        {
            "anchors": A.new_state(),
            "last_scanned": None,
            "seen": [],
        },
    )

    prev_status = st["anchors"]["status"]

    st["anchors"] = A.update_state(
        st["anchors"],
        h1,
        now,
    )

    book = (
        TR.TradeBook.from_dict(st["book"])
        if st.get("book")
        else TR.TradeBook()
    )

    trade_events = []
    messages = []

    anc = st["anchors"]

    new_events = []
    nearest = []
    fan_info = None
    log_rows = []
    signals = []
    active = []
    eng = None

    done = m5[m5.index + STEP5 <= now]

    last_close_t = (
        done.index[-1] + STEP5
        if len(done)
        else None
    )

    since = (
        None
        if not len(done)
        else (
            pd.Timestamp(st["last_scanned"]) + STEP5
            if st["last_scanned"]
            else done.index[-1] - pd.Timedelta(hours=2)
        )
    )

    # If anchors are broken, waiting trades are invalidated.
    if (
        prev_status == "VALID"
        and anc["status"] != "VALID"
    ):
        trade_events += book.invalidate_waiting(
            now,
            "anchors broken (two 4H closes)",
        )

    fan = None

    if anc["status"] == "VALID":

        fan = A.fan_from_anchors(
            anc["anchors"]
        )

        seen = set(st["seen"])

        for e in T.scan(
            fan,
            m5,
            now,
            since=since,
        ):
            key = e["time"] + "|" + e["target"]

            if key not in seen:
                seen.add(key)
                new_events.append(e)

        st["seen"] = sorted(seen)[-600:]

        price = float(done["Close"].iloc[-1])

        targets = T.build_targets(fan)

        nearest = sorted(
            (
                {
                    "target": t.id,
                    "name": t.name,
                    "price": t.price_at(fan, now),
                    "distance": t.price_at(fan, now) - price,
                }
                for t in targets
            ),
            key=lambda x: abs(x["distance"]),
        )[:6]

        fan_info = fan.to_dict()

        tmap = {
            t.id: t
            for t in targets
        }

        price_fn = lambda tid, t: tmap[tid].price_at(
            fan,
            t,
        )

        if st.get("engine_anchor") != anc["created_at"]:
            st["engine"] = None

        eng = (
            SU.Engine.from_dict(
                price_fn,
                st["engine"],
            )
            if st.get("engine")
            else SU.Engine(price_fn)
        )

    else:
        st["engine"] = None
        st["engine_anchor"] = None

    a5 = (
        A.atr(
            done,
            SU._p("ATR_N_5M"),
        ).shift(1)
        if len(done)
        else None
    )

    by_t = {}

    for e in new_events:
        by_t.setdefault(
            e["time"],
            [],
        ).append(e)

    for pos in range(len(done)) if since is not None else []:

        ts = done.index[pos]
        r = done.iloc[pos]

        if ts < since:
            continue

        # Open trades are managed even if anchors become invalid.
        evs = book.on_candle(
            ts,
            float(r["Open"]),
            float(r["High"]),
            float(r["Low"]),
            float(r["Close"]),
        )

        trade_events += evs

        for e in evs:

            if e["message"]:

                tr = next(
                    x
                    for x in book.trades
                    if x["id"] == e["trade"]
                )

                txt = (
                    TR.stop_text(tr)
                    if e["type"] == "STOP_LOSS"
                    else TR.target_text(
                        tr,
                        int(e["type"][2:]),
                    )
                )

                messages.append(
                    {
                        "time_utc": e["time"],
                        "symbol": symbol,
                        "trade": tr["id"],
                        "kind": e["type"],
                        "text": txt,
                    }
                )

        if eng is not None:

            o = eng.step(
                done,
                a5,
                pos,
                by_t.get(ts.isoformat(), []),
            )

            log_rows += o["log"]
            signals += o["signals"]

            for g in o["signals"]:

                tr = book.open_from_signal(
                    g,
                    symbol,
                )

                if tr:

                    messages.append(
                        {
                            "time_utc": g["time"],
                            "symbol": symbol,
                            "trade": tr["id"],
                            "kind": "SIGNAL",
                            "text": TR.signal_text(tr),
                        }
                    )

    if eng is not None:

        st["engine"] = eng.to_dict()
        st["engine_anchor"] = anc["created_at"]

        active = [
            {
                "id": x["id"],
                "type": x["type"],
                "side": x["side"],
                "target": x["target"],
                "state": x["state"],
            }
            for x in eng.active
        ]

    book.trades = book.trades[-200:]

    st["book"] = book.to_dict()

    if len(done):
        st["last_scanned"] = done.index[-1].isoformat()

    _append(
        j(EVENTS),
        COLS,
        [
            _row(symbol, e)
            for e in new_events
        ],
    )

    _append(
        j(SETUPS),
        SETUP_COLS,
        [
            {
                "time_utc": x["time"],
                "symbol": symbol,
                "setup": x["setup"],
                "type": x["type"],
                "target": x["target"],
                "side": x["side"],
                "from_state": x["from"],
                "to_state": x["to"],
                "reason": x["reason"],
            }
            for x in log_rows
        ],
    )

    _append(
        j(SIGNALS),
        SIGNAL_COLS,
        [
            {
                "time_utc": g["time"],
                "candle_time": g["candle_time"],
                "symbol": symbol,
                "type": g["type"],
                "side": g["side"],
                "target": g["target"],
                "name": g["name"],
                "reference_price": g["reference_price"],
                "sl": g["sl"],
                "risk": g["risk"],
                "tp1": g["tps"][0],
                "tp2": g["tps"][1],
                "tp3": g["tps"][2],
                "tp4": g["tps"][3],
                "score": g["score"],
                "zone": json.dumps(g["zone"]),
                "factors": json.dumps(g["factors"]),
                "reasons": " | ".join(g["reasons"]),
                "mode": "SHADOW",
            }
            for g in signals
        ],
    )

    _append(
        j(TRADES),
        TRADE_COLS,
        [
            {
                "time_utc": e["time"],
                "symbol": symbol,
                "trade": e["trade"],
                "type": next(
                    (
                        x["type"]
                        for x in book.trades
                        if x["id"] == e["trade"]
                    ),
                    "",
                ),
                "side": next(
                    (
                        x["side"]
                        for x in book.trades
                        if x["id"] == e["trade"]
                    ),
                    "",
                ),
                "event": e["type"],
                "price": e["price"],
                "state": e["state"],
                "tp_hit": e["tp_hit"],
                "result_r": e["result_r"],
                "ambiguous": e["ambiguous"],
                "note": e["note"],
            }
            for e in trade_events
        ],
    )

    age = (
        (now - last_close_t).total_seconds() / 60
        if last_close_t is not None
        else None
    )

    status = {
        "generated_at": now.isoformat(),
        "mode": "SHADOW",
        "symbol": symbol,
        "anchors_status": anc["status"],
        "reason": anc["reason"],
        "setup_state": (
            "WAITING_FOR_LEVEL"
            if not active
            else "; ".join(
                f"{x['type']} {x['side']} {x['state']}"
                for x in active
            )
        )
        if anc["status"] == "VALID"
        else "NO_TRADE",
        "active_setups": active,
        "open_trades": [
            {
                k: x[k]
                for k in (
                    "id",
                    "side",
                    "type",
                    "state",
                    "entry",
                    "sl_now",
                    "tp_hit",
                    "tps",
                )
            }
            for x in book.open_trades()
        ],
        "new_messages": [
            m["kind"]
            for m in messages
        ],
        "new_signals": [
            {
                k: g[k]
                for k in (
                    "type",
                    "side",
                    "target",
                    "reference_price",
                    "sl",
                    "risk",
                    "tps",
                    "score",
                )
            }
            for g in signals
        ],
        "anchors": anc["anchors"],
        "fan": fan_info,
        "price": (
            None
            if not len(done)
            else float(done["Close"].iloc[-1])
        ),
        "nearest_targets": nearest,
        "market_open": bool(
            age is not None and age <= 15
        ),
        "new_events": [
            T.log_line(e)
            for e in new_events
        ],
    }

    # Always render a Shadow chart.
    # If anchors are invalid, the chart explicitly says so.
    fan_obj = (
        A.fan_from_anchors(anc["anchors"])
        if anc["status"] == "VALID"
        else None
    )

    chart_path = j(CHART)

    CH.render(
        chart_path,
        symbol,
        done,
        fan=fan_obj,
        anchors=anc.get("anchors"),
        trades=book.open_trades(),
        active_setups=active,
        generated_at=now,
    )

    status["chart_file"] = CHART

    # Record the chart artifact alongside the prepared messages.
    # No Telegram network send occurs in Shadow mode.
    for m in messages:
        m["text"] += (
            f"\nChart: {CHART} "
            "(SHADOW preview; not sent)"
        )

    _append(
        j(MESSAGES),
        MSG_COLS,
        messages,
    )

    _write(
        j(STATE),
        json.dumps(
            st,
            ensure_ascii=False,
            indent=1,
        ),
    )

    _write(
        j(STATUS),
        json.dumps(
            status,
            ensure_ascii=False,
            indent=1,
            default=str,
        ),
    )

    return status


def main():

    K.load_overrides(
        "gann_settings.json"
    )

    try:

        run()

        if os.path.exists(ERROR):
            os.remove(ERROR)

    except Exception as e:

        err = {
            "time_utc": dt.datetime.now(
                dt.timezone.utc
            ).isoformat(),
            "error": D.mask(repr(e)),
            "trace": D.mask(
                traceback.format_exc()[-1500:]
            ),
        }

        _write(
            ERROR,
            json.dumps(
                err,
                ensure_ascii=False,
                indent=1,
            ),
        )

        print(
            "ERROR:",
            err["error"],
        )

    return 0


if __name__ == "__main__":
    sys.exit(main())
