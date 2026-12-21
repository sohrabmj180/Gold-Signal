"""Gann Dual Fan geometry (owner's rules).
  T0 = time of the OLDER of the two anchors, T1 = time of the newer one (shared origin time of both fans).
  UP fan   starts at (T0, low price)  and rises  ; DOWN fan starts at (T0, high price) and falls ; both extend to the right.
  1x1 line = the reference line joining the two anchor prices over (T1 - T0);  base slope s = (high - low) / (T1 - T0).
  A line with coefficient m has slope m * s  (coefficients: 1/8, 1/4, 1/2, 1/1 only).
  A level = price where an UP line (coefficient a) meets a DOWN line (coefficient b): solved from the two line equations.
Levels are computed ONCE when the fan is built and never change (no dependence on price or on later candles)."""
import pandas as pd
from . import config as K

class Level:
    def __init__(self, price, t_star, origins, pairs):
        self.price, self.t_star, self.origins, self.pairs = price, t_star, list(origins), list(pairs)
    def to_dict(self):
        return {"price": self.price, "t_star": self.t_star.isoformat(), "origins": self.origins, "pairs": self.pairs}
    def __repr__(self):
        return f"Level({self.price:.4f}, {'+'.join(self.origins)})"

class DualFan:
    def __init__(self, low_price, low_time, high_price, high_time, coefs=None, specs=None, merge_tol=None):
        lt, ht = pd.Timestamp(low_time), pd.Timestamp(high_time)
        if lt.tzinfo is None or ht.tzinfo is None:
            raise ValueError("anchor times must be timezone-aware (UTC)")
        if not high_price > low_price:
            raise ValueError("high must be above low")
        if lt == ht:
            raise ValueError("anchors must have different times")
        self.L, self.H = float(low_price), float(high_price)
        self.t_low, self.t_high = lt, ht
        self.T0, self.T1 = min(lt, ht), max(lt, ht)               # shared origin time = the older anchor
        self.R = self.H - self.L
        self.span = (self.T1 - self.T0).total_seconds()
        self.s = self.R / self.span                                # base slope, price per second (absolute value)
        self.coefs = dict(coefs or K.get("COEFS"))
        self.specs = list(specs or K.get("LEVELS"))
        self.tol = K.get("MERGE_TOL") if merge_tol is None else merge_tol
        self.levels = self._build_levels()

    # ---- lines ----
    def line_price(self, fan, label, t):
        """Price of a fan line at time t.  fan = 'up' (origin = low) or 'down' (origin = high)."""
        m = self.coefs[label]
        dt = (pd.Timestamp(t) - self.T0).total_seconds()
        if fan == "up":
            return self.L + m * self.s * dt
        if fan == "down":
            return self.H - m * self.s * dt
        raise ValueError("fan must be 'up' or 'down'")

    def intersection(self, up_label, down_label):
        """(time, price) where the UP line (coefficient a) meets the DOWN line (coefficient b):
        L + a*s*tau = H - b*s*tau   ->   tau = R / (s*(a+b)),   price = L + a*s*tau."""
        a, b = self.coefs[up_label], self.coefs[down_label]
        tau = self.R / (self.s * (a + b))
        t = self.T0 + pd.Timedelta(seconds=tau)
        price = self.L + a * self.s * tau
        if abs(price - (self.H - b * self.s * tau)) > 1e-7 * max(1.0, self.R):      # both lines must give the same price
            raise ArithmeticError("intersection is not consistent")
        return t, price

    def _build_levels(self):
        out = []
        for name, up, down in self.specs:
            t, p = self.intersection(up, down)
            for lv in out:                                         # same real price -> ONE shared level, keep both origins
                if abs(lv.price - p) <= self.tol:
                    lv.origins.append(name); lv.pairs.append((up, down))
                    break
            else:
                out.append(Level(p, t, [name], [(up, down)]))
        return out

    def lines(self):
        """ALL angular lines of BOTH fans (fan 1 = 'up', from the low; fan 2 = 'down', from the high; every coefficient).
        They are tracked exactly like the horizontal levels: no line has priority over another or over a level."""
        return [(fan, lab) for fan in ("up", "down") for lab in self.coefs]

    def line_band(self, fan, label, t_open, step):
        """Price range of a line during one candle [t_open, t_open + step]. The line is straight, so its two ends are enough."""
        a = self.line_price(fan, label, t_open)
        b = self.line_price(fan, label, pd.Timestamp(t_open) + step)
        return (min(a, b), max(a, b))

    def sorted_levels(self):
        return sorted(self.levels, key=lambda lv: lv.price)

    def to_dict(self):
        return {"low": {"price": self.L, "time": self.t_low.isoformat()}, "high": {"price": self.H, "time": self.t_high.isoformat()},
                "T0": self.T0.isoformat(), "T1": self.T1.isoformat(), "slope_per_second": self.s,
                "levels": [lv.to_dict() for lv in self.sorted_levels()], "lines": [list(x) for x in self.lines()]}

def compare_levels(levels, observed, tol=6.0):
    """Report-only comparison with prices read from a chart. Nothing is adjusted, rounded or merged."""
    calc = [lv.price for lv in levels]
    rows = []
    for o in observed:
        c = min(calc, key=lambda x: abs(x - o))
        rows.append({"observed": o, "nearest_calculated": c, "difference": round(o - c, 4), "within_tol": abs(o - c) <= tol})
    unused = [c for c in calc if all(abs(c - o) > tol for o in observed)]
    return {"rows": rows, "calculated_without_observed_match": unused}
