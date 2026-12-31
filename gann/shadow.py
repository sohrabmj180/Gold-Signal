"""Gann Dual Fan runner.  Run:  python -m gann.shadow
  * SHADOW (default): only RECORDS (anchor state, levels, every touch / sweep / breakout of the 7 levels and 8 lines, setups, trades, pictures).
    Nothing goes to the public channel (at most to a private test chat).
  * LIVE: only when gann_settings.json has ENABLED true, MODE "live" and EVERY item of APPROVED true (config.live_allowed()).  Then the signal,
    every target and the stop are sent to the channel with their pictures.  Safety rules of live mode:
      - trades that already existed when live mode started stay SILENT (no orphan replies to a signal the channel never saw);
      - a signal older than MAX_SIGNAL_AGE_MIN minutes (a delayed run) is NOT sent and its trade stays silent;
      - the state is saved BEFORE anything is sent, so a crash can never send the same message twice.
Needs gann_settings.json and the secrets ITICK_KEY2 / ITICK_KEY (+ TG_TOKEN, TG_CHAT_ID for sending).
Files: gann_state.json, gann_events.csv, gann_status.json (+ error_gann.json when something fails)."""
import csv, io, json, os, sys, traceback
import datetime as dt
import pandas as pd
from . import config as K, anchors as A, touch as T, data as D, setups as SU, trade as TR, chart as CH, telegram as TG

STATE, EVENTS, STATUS, ERROR = "gann_state.json", "gann_events.csv", "gann_status.json", "error_gann.json"
SETUPS, SIGNALS = "gann_setups.csv", "gann_signals.csv"
TRADES, MESSAGES = "gann_trades.csv", "gann_messages.csv"
COLS = ["time_utc", "symbol", "target", "name", "kind", "fan", "label", "event", "direction", "line_price",
        "confluence_count", "confluence", "open", "high", "low", "close"]
SETUP_COLS = ["time_utc", "symbol", "setup", "type", "target", "side", "from_state", "to_state", "reason"]
SIGNAL_COLS = ["time_utc", "candle_time", "symbol", "type", "side", "target", "name", "reference_price", "sl", "risk", "tp1", "tp2", "tp3", "tp4",
               "score", "zone", "factors", "reasons", "mode"]
TRADE_COLS = ["time_utc", "symbol", "trade", "type", "side", "event", "price", "state", "tp_hit", "result_r", "ambiguous", "note"]
MSG_COLS = ["time_utc", "symbol", "trade", "kind", "text"]
STEP5 = pd.Timedelta(minutes=5)
CHARTS = "gann_charts"
MAX_SIGNAL_AGE_MIN = 15                                  # live: a signal older than this (a delayed run) is not sent

def _append(path, cols, rows):
    if not rows:
        return
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    if not os.path.exists(path):
        w.writeheader()
    for r in rows:
        w.writerow(r)
    with open(path, "a", encoding="utf-8", newline="") as f:
        f.write(buf.getvalue())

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
    if K.get("MODE") not in ("shadow", "live"):
        raise RuntimeError("MODE must be 'shadow' or 'live'")
    if not K.get("ENABLED"):
        return {"status": "DISABLED"}
    symbol = symbol or K.get("SYMBOL")
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    fetch = fetch or D.fetch
    j = lambda n: os.path.join(workdir, n)
    h1, m5 = fetch(symbol, "1H", 800), fetch(symbol, "5M", 1500)
    configured_mode = K.get("MODE")
    data_source = m5.attrs.get("source", "unknown")
    # Never publish live signals from the Yahoo futures proxy until its price basis is owner-validated.
    if data_source != "iTick":
        K.SETTINGS["MODE"] = "shadow"
    st = _read(j(STATE), {"anchors": A.new_state(), "last_scanned": None, "seen": []})
    prev_status = st["anchors"]["status"]
    st["anchors"] = A.update_state(st["anchors"], h1, now)
    book = TR.TradeBook.from_dict(st["book"]) if st.get("book") else TR.TradeBook()
    live = K.live_allowed()
    if live and not st.get("live_since"):                                         # going live: everything recorded before is silent from now on
        st["live_since"] = now.isoformat()
        for x in book.trades:
            x["silent"] = True
    trade_events, messages, pending = [], [], []        # 4H break -> NO_TRADE at once, old levels dropped
    anc, new_events, nearest, fan_info, log_rows, signals, active, eng = st["anchors"], [], [], None, [], [], [], None
    done = m5[m5.index + STEP5 <= now]
    last_close_t = done.index[-1] + STEP5 if len(done) else None
    since = None if not len(done) else ((pd.Timestamp(st["last_scanned"]) + STEP5) if st["last_scanned"] else (done.index[-1] - pd.Timedelta(hours=2)))
    if prev_status == "VALID" and anc["status"] != "VALID":                     # anchors broken: trades that have not entered yet are dropped
        trade_events += book.invalidate_waiting(now, "anchors broken (two 4H closes)")
    if anc["status"] == "VALID":
        fan = A.fan_from_anchors(anc["anchors"])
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
        tmap = {t.id: t for t in targets}                                       # the setup engine follows ALL targets: levels and lines
        price_fn = lambda tid, t: tmap[tid].price_at(fan, t)
        if st.get("engine_anchor") != anc["created_at"]:                         # new anchors -> nothing from the old ones survives
            st["engine"] = None
        eng = SU.Engine.from_dict(price_fn, st["engine"]) if st.get("engine") else SU.Engine(price_fn)
    else:
        st["engine"], st["engine_anchor"] = None, None                          # NO_TRADE: every tracked setup of the old anchors is dropped
    a5, by_t = (A.atr(done, SU._p("ATR_N_5M")).shift(1) if len(done) else None), {}
    for e in new_events:
        by_t.setdefault(e["time"], []).append(e)
    for pos in range(len(done)) if since is not None else []:
        ts, r = done.index[pos], done.iloc[pos]
        if ts < since:
            continue
        evs = book.on_candle(ts, float(r["Open"]), float(r["High"]), float(r["Low"]), float(r["Close"]))    # open trades are managed even in NO_TRADE
        trade_events += evs
        for e in evs:
            tr = next((x for x in book.trades if x["id"] == e["trade"]), None)
            if e["message"] and tr is not None and not tr.get("silent"):
                if e["type"] == "STOP_LOSS":
                    txt = TR.stop_text(tr)
                else:                                                            # show the state at THIS target even if one candle hit several
                    k = int(e["type"][2:]); fr = TR._p("TP_FRACTIONS")
                    txt = TR.target_text(dict(tr, tp_hit=k, realized_r=sum(fr[i] * (i + 1) for i in range(k))), k)
                messages.append({"time_utc": e["time"], "symbol": symbol, "trade": tr["id"], "kind": e["type"], "text": txt})
                pending.append((len(messages) - 1, pos))
        if eng is not None:
            o = eng.step(done, a5, pos, by_t.get(ts.isoformat(), []))
            log_rows += o["log"]; signals += o["signals"]
            for g in o["signals"]:
                tr = book.open_from_signal(g, symbol)
                if tr:
                    tr["anchors"] = anc["anchors"]                               # the picture of this trade always uses ITS anchors
                    if live and (now - pd.Timestamp(g["candle_time"])) > pd.Timedelta(minutes=MAX_SIGNAL_AGE_MIN):
                        tr["silent"] = True                                      # too late to be a useful signal: tracked, never announced
                        continue
                    messages.append({"time_utc": g["time"], "symbol": symbol, "trade": tr["id"], "kind": "SIGNAL", "text": TR.signal_text(tr)})
                    pending.append((len(messages) - 1, pos))
    if eng is not None:
        st["engine"], st["engine_anchor"] = eng.to_dict(), anc["created_at"]
        active = [{"id": x["id"], "type": x["type"], "side": x["side"], "target": x["target"], "state": x["state"]} for x in eng.active]
    if len(done):
        st["last_scanned"] = done.index[-1].isoformat()
    book.trades = book.trades[-200:]
    st["book"] = book.to_dict()
    _write(j(STATE), json.dumps(st, ensure_ascii=False, indent=1))                # SAVE FIRST, then send: a crash can never repeat a message
    chart_error = None
    for mi, pos in pending:                                                     # pictures (+ the private test chat, if any); never stops the run
        try:
            m = messages[mi]; tr = next(x for x in book.trades if x["id"] == m["trade"])
            if not tr.get("anchors"):
                continue
            os.makedirs(j(CHARTS), exist_ok=True)
            png = os.path.join(j(CHARTS), f"t{tr['id']}_{m['kind']}.png")
            kd = m["kind"]
            snap = dict(tr, tp_hit={"SIGNAL": 0}.get(kd, int(kd[2:]) if kd.startswith("TP") else tr["tp_hit"]))
            CH.render(CH.plan(done.iloc[:pos + 1], A.fan_from_anchors({"high": tr["anchors"]["high"], "low": tr["anchors"]["low"]}), snap, kd), done.iloc[:pos + 1], png)
            mid = TG.send(png, m["text"], None if kd == "SIGNAL" else tr.get("msg_id"))
            if kd == "SIGNAL" and mid:
                tr["msg_id"] = mid
            m["chart"] = png
        except Exception as ex:
            chart_error = D.mask(repr(ex))
    CH.prune(j(CHARTS))
    book.trades = book.trades[-200:]
    st["book"] = book.to_dict()
    if len(done):
        st["last_scanned"] = done.index[-1].isoformat()
    _append(j(EVENTS), COLS, [_row(symbol, e) for e in new_events])
    _append(j(SETUPS), SETUP_COLS, [{"time_utc": x["time"], "symbol": symbol, "setup": x["setup"], "type": x["type"], "target": x["target"],
                                     "side": x["side"], "from_state": x["from"], "to_state": x["to"], "reason": x["reason"]} for x in log_rows])
    _append(j(SIGNALS), SIGNAL_COLS, [{"time_utc": g["time"], "candle_time": g["candle_time"], "symbol": symbol, "type": g["type"], "side": g["side"],
                                       "target": g["target"], "name": g["name"], "reference_price": g["reference_price"], "sl": g["sl"], "risk": g["risk"],
                                       "tp1": g["tps"][0], "tp2": g["tps"][1], "tp3": g["tps"][2], "tp4": g["tps"][3], "score": g["score"],
                                       "zone": json.dumps(g["zone"]), "factors": json.dumps(g["factors"]), "reasons": " | ".join(g["reasons"]),
                                       "mode": "SHADOW"} for g in signals])
    _append(j(TRADES), TRADE_COLS, [{"time_utc": e["time"], "symbol": symbol, "trade": e["trade"], "type": next((x["type"] for x in book.trades if x["id"] == e["trade"]), ""),
                                     "side": next((x["side"] for x in book.trades if x["id"] == e["trade"]), ""), "event": e["type"], "price": e["price"],
                                     "state": e["state"], "tp_hit": e["tp_hit"], "result_r": e["result_r"], "ambiguous": e["ambiguous"], "note": e["note"]} for e in trade_events])
    _append(j(MESSAGES), MSG_COLS, [{k: v for k, v in m.items() if k in MSG_COLS} for m in messages])                                    # what WOULD be sent to the channel (shadow: nothing is sent)
    age = (now - last_close_t).total_seconds() / 60 if last_close_t is not None else None
    status = {"generated_at": now.isoformat(), "mode": "LIVE" if live else "SHADOW", "data_source": data_source, "symbol": symbol, "anchors_status": anc["status"], "reason": anc["reason"],
              "setup_state": ("WAITING_FOR_LEVEL" if not active else "; ".join(f"{x['type']} {x['side']} {x['state']}" for x in active)) if anc["status"] == "VALID" else "NO_TRADE",
              "active_setups": active, "open_trades": [{k: x[k] for k in ("id", "side", "type", "state", "entry", "sl_now", "tp_hit", "tps")} for x in book.open_trades()],
              "new_messages": [m["kind"] for m in messages], "chart_error": chart_error, "new_signals": [{k: g[k] for k in ("type", "side", "target", "reference_price", "sl", "risk", "tps", "score")} for g in signals],
              "anchors": anc["anchors"], "fan": fan_info,
              "price": None if not len(done) else float(done["Close"].iloc[-1]), "nearest_targets": nearest,
              "market_open": bool(age is not None and age <= 15), "new_events": [T.log_line(e) for e in new_events]}
    _write(j(STATE), json.dumps(st, ensure_ascii=False, indent=1))                # again, now with the message ids
    _write(j(STATUS), json.dumps({k: v for k, v in status.items() if k != "generated_at"} | {"generated_at": status["generated_at"]}, ensure_ascii=False, indent=1, default=str))
    K.SETTINGS["MODE"] = configured_mode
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
