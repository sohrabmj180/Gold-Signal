"""Gann Dual Fan - SHADOW run.  It only RECORDS (anchor state, levels, every touch / sweep / breakout of the 7 levels and 8 lines).
It never sends anything to Telegram and never changes the website.   Run:  python -m gann.shadow
Needs gann_settings.json with "ENABLED": true (see config.py) and the secret ITICK_KEY2 / ITICK_KEY.
Files: gann_state.json, gann_events.csv, gann_status.json (+ error_gann.json when something fails)."""
import csv, io, json, os, sys, traceback
import datetime as dt
import pandas as pd
from . import config as K, anchors as A, touch as T, data as D

STATE, EVENTS, STATUS, ERROR = "gann_state.json", "gann_events.csv", "gann_status.json", "error_gann.json"
COLS = ["time_utc", "symbol", "target", "name", "kind", "fan", "label", "event", "direction", "line_price",
        "confluence_count", "confluence", "open", "high", "low", "close"]
STEP5 = pd.Timedelta(minutes=5)

def _read(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default

def _write(path, text):
    try:
        if open(path, encoding="utf-8").read() == text:
            return
    except FileNotFoundError:
        pass
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(tmp, path)

def _row(symbol, e):
    c = e["candle"]
    return {"time_utc": e["time"], "symbol": symbol, "target": e["target"], "name": e["name"], "kind": e["kind"], "fan": e["fan"] or "",
            "label": e["label"] or "", "event": e["event"], "direction": e["direction"], "line_price": round(e["line_price"], 6),
            "confluence_count": e["confluence_count"], "confluence": " ".join(e["confluence"]), "open": c["Open"], "high": c["High"],
            "low": c["Low"], "close": c["Close"]}

def run(symbol=None, now=None, fetch=None, workdir="."):
    if K.get("MODE") != "shadow":
        raise RuntimeError("the shadow run only works in MODE 'shadow'")
    if not K.get("ENABLED"):
        return {"status": "DISABLED"}
    symbol = symbol or K.get("SYMBOL")
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    fetch = fetch or D.fetch
    j = lambda n: os.path.join(workdir, n)
    h1, m5 = fetch(symbol, "1H", 800), fetch(symbol, "5M", 1500)
    st = _read(j(STATE), {"anchors": A.new_state(), "last_scanned": None, "seen": []})
    st["anchors"] = A.update_state(st["anchors"], h1, now)                    # 4H break -> NO_TRADE at once, old levels dropped
    anc, new_events, nearest, fan_info = st["anchors"], [], [], None
    done = m5[m5.index + STEP5 <= now]
    last_close_t = done.index[-1] + STEP5 if len(done) else None
    if anc["status"] == "VALID":
        fan = A.fan_from_anchors(anc["anchors"])
        since = (pd.Timestamp(st["last_scanned"]) + STEP5) if st["last_scanned"] else (done.index[-1] - pd.Timedelta(hours=2))
        seen = set(st["seen"])
        for e in T.scan(fan, m5, now, since=since):
            key = e["time"] + "|" + e["target"]
            if key not in seen:
                seen.add(key); new_events.append(e)
        st["seen"] = sorted(seen)[-600:]
        price = float(done["Close"].iloc[-1])
        targets = T.build_targets(fan)
        nearest = sorted(({"target": t.id, "name": t.name, "price": t.price_at(fan, now), "distance": t.price_at(fan, now) - price}
                          for t in targets), key=lambda x: abs(x["distance"]))[:6]
        fan_info = fan.to_dict()
    if len(done):
        st["last_scanned"] = done.index[-1].isoformat()
    if new_events:                                                             # append to the CSV log
        path, buf = j(EVENTS), io.StringIO()
        w = csv.DictWriter(buf, fieldnames=COLS, lineterminator="\n")
        if not os.path.exists(path):
            w.writeheader()
        for e in new_events:
            w.writerow(_row(symbol, e))
        with open(path, "a", encoding="utf-8", newline="") as f:
            f.write(buf.getvalue())
    age = (now - last_close_t).total_seconds() / 60 if last_close_t is not None else None
    status = {"generated_at": now.isoformat(), "mode": "SHADOW", "symbol": symbol, "anchors_status": anc["status"], "reason": anc["reason"],
              "setup_state": "WAITING_FOR_LEVEL" if anc["status"] == "VALID" else "NO_TRADE", "anchors": anc["anchors"], "fan": fan_info,
              "price": None if not len(done) else float(done["Close"].iloc[-1]), "nearest_targets": nearest,
              "market_open": bool(age is not None and age <= 15), "new_events": [T.log_line(e) for e in new_events]}
    _write(j(STATE), json.dumps(st, ensure_ascii=False, indent=1))
    _write(j(STATUS), json.dumps({k: v for k, v in status.items() if k != "generated_at"} | {"generated_at": status["generated_at"]}, ensure_ascii=False, indent=1, default=str))
    return status

def main():
    K.load_overrides("gann_settings.json")
    try:
        run()
        if os.path.exists(ERROR):
            os.remove(ERROR)
    except Exception as e:                                                      # never crash the workflow, never leak the key
        err = {"time_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "error": D.mask(repr(e)), "trace": D.mask(traceback.format_exc()[-1500:])}
        _write(ERROR, json.dumps(err, ensure_ascii=False, indent=1))
        print("ERROR:", err["error"])
    return 0

if __name__ == "__main__":
    sys.exit(main())
