"""Gann Dual Fan - settings.  Independent from liq.py / a2.py.
Rules confirmed by the owner are plain values.  Everything marked EXPERIMENTAL is only a starting value for shadow mode /
backtests and must not be treated as a final rule.  MODE "live" refuses to run until every item in APPROVED is True."""
import copy, json, os

DEFAULTS = {
    "ENABLED": False,                    # master switch of the Gann module (the shadow run does nothing while it is False)
    "SYMBOL": "BRENT",                   # instrument processed by the shadow run (data.SYMBOLS)
    "MODE": "shadow",                    # "shadow" = log only, never sends anything; "live" needs APPROVED to be all True
    "APPROVED": {"sl_buffer": False, "max_risk": False, "displacement": False, "anchor_selection": False,
                 "h4_alignment": False},
    # ---- geometry (confirmed) ----
    "COEFS": {"1/8": 0.125, "1/4": 0.25, "1/2": 0.5, "1/1": 1.0},
    # (name, label on the UP fan [from the low], label on the DOWN fan [from the high])  -  owner's parts A and B
    "LEVELS": [("A1", "1/2", "1/4"), ("A2", "1/2", "1/8"), ("A3", "1/1", "1/8"), ("A4", "1/2", "1/2"),
               ("B1", "1/4", "1/2"), ("B2", "1/8", "1/2"), ("B3", "1/8", "1/1"), ("B4", "1/2", "1/2")],
    "MERGE_TOL": 1e-6,                   # two intersections count as the SAME level only when the prices are equal to this
    # ---- anchors ----
    "ANCHOR_MODE": "auto",               # "auto" = selection below (EXPERIMENTAL rule) | "manual" = MANUAL_ANCHORS
    "MANUAL_ANCHORS": None,              # {"low": {"time": "<iso utc>", "price": 24961.92}, "high": {"time": "...", "price": 27752.30}}
    "CONFIRM_CLOSES": 4,                 # confirmed: C1 > C2 > ... > C5 (high) / C1 < ... < C5 (low), on closes
    "PIVOT_LEFT": 6,                     # EXPERIMENTAL: the extreme must be >= the 6 candles before it
    "LOOKBACK_H1": 720,                  # EXPERIMENTAL: 1H candles searched for anchors (30 days)
    "MIN_RANGE_ATR": 5.0,                # EXPERIMENTAL: minimum size of the range in 1H ATR units ("big wave")
    "ATR_N": 14,
    "STRICT_INSIDE": True,               # EXPERIMENTAL: no 1H close outside [low, high] since the older anchor
    "H4_OFFSET_HOURS": 2,                # read from the owner's Brent 4H chart: candles open 22:00, 02:00, 06:00 ... UTC (needs his confirmation)
    "BREAK_CLOSES": 2,                   # two consecutive 4H closes outside the anchor = break (confirmed)
}

SETTINGS = copy.deepcopy(DEFAULTS)

def get(name):
    return SETTINGS[name]

def reset():
    SETTINGS.clear(); SETTINGS.update(copy.deepcopy(DEFAULTS))

def load_overrides(path="gann_settings.json"):
    """Optional owner overrides (JSON file next to the bot). Unknown names are rejected, never ignored."""
    if not os.path.exists(path):
        return SETTINGS
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    for k, v in data.items():
        if k not in DEFAULTS:
            raise KeyError("unknown Gann setting: " + k)
        SETTINGS[k] = v
    return SETTINGS

def live_allowed():
    """Live sending is allowed only when the module is enabled, in live mode, and EVERY item is approved by the owner."""
    return bool(SETTINGS["ENABLED"] and SETTINGS["MODE"] == "live" and all(SETTINGS["APPROVED"].values()))
