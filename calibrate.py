#!/usr/bin/env python3
import bisect
import csv
import json
import math
from array import array
import random
import re
import statistics
import sys
from collections import Counter, deque
from pathlib import Path

import convert_lobster

ROOT = convert_lobster.ROOT
LOBSTER = ROOT / "data" / "lobster"
OUT_DIR = ROOT / "data" / "calib"
NAME = re.compile(r"^([A-Za-z0-9.]+)_(\d{4}-\d{2}-\d{2})_(\d+)_(\d+)_message_50\.csv$")
WARMUP = 60.0
PLACE_MIN = -10
PLACE_MAX = 50
SIZE_BUCKETS = [(1, 9), (10, 49), (50, 99), (100, 199), (200, 499), (500, 999), (1000, 4999), (5000, None)]
LIFE_EDGES = [0.0] + [10 ** (k / 2) for k in range(-10, 9)] + [None]
LIFE_BINS_PER_DECADE = 20
SPREAD_STATES = [("spread 1", 1, 1), ("spread 2+", 2, 1000000)]
QUEUE_BUCKETS = [(0, 999), (1000, 1999), (2000, 3999), (4000, 7999), (8000, 2000000000)]
MIN_LIFE_CELL = 100
MOVE_DIST = [(0, 0), (1, 2), (3, 5), (6, 1000000)]
MOVE_WINDOWS = [(0.0, 0.01), (0.01, 0.1), (0.1, 1.0)]
PLACEBO_STEP = 1.0
QUIET = 1.0
ADVERSE_HORIZONS = [0, 1, 5, 10, 30, 60]
ADVERSE_BLOCK = 300.0
JUMP = (0, 1)
JUMP_PARTS = ["same-side trades", "opposite-side trades", "cancels, hit side", "cancels, other side", "new orders, hit side", "new orders, other side"]
CLUSTER_GAPS = [("same timestamp", 0.0, 0.0), ("0-1 ms", 0.0, 0.001), ("1-10 ms", 0.001, 0.01), ("10-100 ms", 0.01, 0.1), ("100 ms-1 s", 0.1, 1.0), ("> 1 s", 1.0, math.inf)]
BURST_GAP = 0.1
BURST_BUCKETS = [(1, 1), (2, 2), (3, 3), (4, 5), (6, 10), (11, None)]
BURST_SENSITIVITY = [0.05, 0.1, 0.2]
REPLACE_NEAR = 2
REPLACE_AFTER_MOVE = 1.0
REPLACE_WINDOWS = [(0.0, 0.001), (0.001, 0.01), (0.01, 0.1), (0.1, 1.0)]
REPLACE_GROUPS = ["after_move", "other"]
REPLACE_BASELINE = 5
PLACE_BUCKETS = [("improve", -1000000, -1), ("join", 0, 0), ("behind 1-2", 1, 2), ("behind 3-5", 3, 5), ("behind 6-20", 6, 20), ("behind 21+", 21, 1000000)]
PAIR_FALSE_MAX = 0.1
PAIR_DELAYS = [("same timestamp", 0.0, 0.0), ("0-10 us", 0.0, 1e-5), ("10-100 us", 1e-5, 1e-4), ("0.1-1 ms", 1e-4, 1e-3), ("1-10 ms", 1e-3, 1e-2),
               ("10-100 ms", 1e-2, 1e-1)]
CHAIN_BUCKETS = [(0, 0), (1, 1), (2, 2), (3, 5), (6, 10), (11, None)]
QUOTE_CAUSES = ["emptied by execution", "emptied by cancel or move", "improved by new order", "other"]


class Book(convert_lobster.BookShape):
    def __init__(self):
        super().__init__()
        self.qty = {1: Counter(), -1: Counter()}

    def add(self, direction, ticks, size=0):
        super().add(direction, ticks)
        self.qty[direction][ticks] += size

    def remove(self, direction, ticks, size=0):
        super().remove(direction, ticks)
        self.reduce(direction, ticks, size)

    def reduce(self, direction, ticks, size):
        q = self.qty[direction]
        q[ticks] -= size
        if ticks not in self.levels[direction]:
            del q[ticks]

    def state(self):
        bid = self.best(1)
        ask = self.best(-1)
        nb = self.levels[1][bid] if bid is not None else 0
        na = self.levels[-1][ask] if ask is not None else 0
        qb = self.qty[1][bid] if bid is not None else 0
        qa = self.qty[-1][ask] if ask is not None else 0
        return bid, ask, nb, qb, na, qa


def rank(values, p):
    return values[min(len(values) - 1, int(p * len(values)))] if values else None


def wrank(weights, p):
    total = sum(weights.values())
    if not total:
        return None
    acc = 0.0
    for v in sorted(weights):
        acc += weights[v]
        if acc >= p * total:
            return v
    return max(weights)


def share(n, d):
    return round(n / d, 6) if d else None


class Window:
    def __init__(self, start, end):
        self.start = start
        self.end = end
        self.spread = Counter()
        self.depth = {k: Counter() for k in ("bid_orders", "bid_qty", "ask_orders", "ask_qty")}
        self.place = Counter()
        self.place_n = 0
        self.place_cross = 0
        self.place_no_best = 0
        self.queue = []

    def hold(self, t0, t1, st):
        a = max(t0, self.start)
        b = min(t1, self.end)
        if b <= a:
            return
        d = b - a
        bid, ask, nb, qb, na, qa = st
        self.spread["one_side_empty" if bid is None or ask is None else ask - bid] += d
        if bid is not None:
            self.depth["bid_orders"][nb] += d
            self.depth["bid_qty"][qb] += d
        if ask is not None:
            self.depth["ask_orders"][na] += d
            self.depth["ask_qty"][qa] += d

    def placement(self, t, direction, ticks, st):
        if t < self.start:
            return
        bid, ask = st[0], st[1]
        same, other = (bid, ask) if direction == 1 else (ask, bid)
        self.place_n += 1
        if other is not None and (ticks >= other if direction == 1 else ticks <= other):
            self.place_cross += 1
        if same is None:
            self.place_no_best += 1
            return
        self.place[(same - ticks) if direction == 1 else (ticks - same)] += 1

    def trade(self, t, queued):
        if t >= self.start:
            self.queue.append(queued)

    def summary(self, mids, origin):
        total = sum(self.spread.values())
        two = sum(v for k, v in self.spread.items() if k != "one_side_empty")
        spread = {
            "share_1": share(self.spread[1], total),
            "share_2": share(self.spread[2], total),
            "share_3plus": share(sum(v for k, v in self.spread.items() if k != "one_side_empty" and k >= 3), total),
            "share_locked_or_crossed": share(sum(v for k, v in self.spread.items() if k != "one_side_empty" and k <= 0), total),
            "share_one_side_empty": share(self.spread["one_side_empty"], total),
            "mean_ticks": round(sum(k * v for k, v in self.spread.items() if k != "one_side_empty") / two, 4) if two else None,
            "time_weighted": {str(k): share(v, total) for k, v in sorted(self.spread.items(), key=lambda kv: (isinstance(kv[0], str), kv[0]))},
        }
        first = int(round(self.start - origin))
        mid = {}
        for lag in (1, 10):
            diffs = [mids[k + lag] - mids[k] for k in range(max(first, 0), len(mids) - lag) if mids[k] is not None and mids[k + lag] is not None]
            mid[f"{lag}s"] = {
                "samples": len(diffs),
                "std_ticks": round(statistics.pstdev(diffs), 4) if len(diffs) > 1 else None,
                "share_unchanged": share(sum(1 for d in diffs if d == 0), len(diffs)),
            }
        depth = {k: {"median": wrank(v, 0.5), "p90": wrank(v, 0.9)} for k, v in self.depth.items()}
        q = sorted(self.queue)
        bins = [self.place[d] for d in range(PLACE_MIN, PLACE_MAX + 1)]
        below = sum(v for k, v in self.place.items() if k < PLACE_MIN)
        above = sum(v for k, v in self.place.items() if k > PLACE_MAX)
        known = sum(self.place.values())
        placement = {
            "orders": self.place_n,
            "no_same_side_best": self.place_no_best,
            "share_improve": share(sum(v for k, v in self.place.items() if k < 0), known),
            "share_join": share(self.place[0], known),
            "share_behind": share(sum(v for k, v in self.place.items() if k > 0), known),
            "share_cross_opposite": share(self.place_cross, self.place_n),
            "histogram": {
                "min": PLACE_MIN,
                "max": PLACE_MAX,
                "counts": bins,
                "shares": [share(c, known) for c in bins],
                "below_min": below,
                "above_max": above,
            },
        }
        return {
            "placement": placement,
            "spread": spread,
            "mid_change": mid,
            "best_depth": depth,
            "queue_at_trade": {"executions": len(q), "median": rank(q, 0.5), "p90": rank(q, 0.9)},
        }


class Flow:
    def __init__(self, start, end, exec_times):
        self.start = start
        self.end = end
        self.exec_times = exec_times
        self.spread_time = Counter()
        self.new = Counter()
        self.new_no_exec = Counter()
        self.place = {name: Counter() for name, _, _ in SPREAD_STATES}
        self.queue_time = Counter()
        self.agg_bucket = []
        self.emptied = None
        self.wide_side = Counter()
        self.wide_place = {"emptied": Counter(), "other": Counter()}
        self.gap = None
        self.gaps = Counter()
        self.last_mid = None
        self.last_up = None
        self.move_times = []
        self.reversals = Counter()
        self.adv_q = []
        self.opp_q = []
        self.quotes = Counter()

    @staticmethod
    def spread_state(st):
        bid, ask = st[0], st[1]
        sp = max(ask - bid, 1) if bid is not None and ask is not None else 1000000
        return next(name for name, lo, hi in SPREAD_STATES if lo <= sp <= hi)

    @staticmethod
    def queue_bucket(q):
        return next(i for i, (lo, hi) in enumerate(QUEUE_BUCKETS) if lo <= q <= hi)

    def hold(self, t0, t1, st):
        a = max(t0, self.start)
        b = min(t1, self.end)
        if b <= a:
            return
        self.spread_time[self.spread_state(st)] += b - a
        self.queue_time[self.queue_bucket(st[3])] += b - a
        self.queue_time[self.queue_bucket(st[5])] += b - a

    def new_order(self, t, stamp, direction, ticks, st):
        if t < self.start:
            return
        name = self.spread_state(st)
        self.new[name] += 1
        if stamp not in self.exec_times:
            self.new_no_exec[name] += 1
        same = st[0] if direction == 1 else st[1]
        d = None if same is None else ((same - ticks) if direction == 1 else (ticks - same))
        if d is not None and PLACE_MIN <= d <= PLACE_MAX:
            self.place[name][d] += 1
        if name != SPREAD_STATES[0][0] and self.emptied is not None:
            side = "emptied" if direction == self.emptied else "other"
            self.wide_side[side] += 1
            if d is not None and PLACE_MIN <= d <= PLACE_MAX:
                self.wide_place[side][d] += 1

    def transition(self, t, etype, prev, cur):
        b0, a0, b1, a1 = prev[0], prev[1], cur[0], cur[1]
        if self.spread_state(cur) == SPREAD_STATES[0][0]:
            self.emptied = None
        elif b0 is not None and (b1 is None or b1 < b0):
            self.emptied = 1
        elif a0 is not None and (a1 is None or a1 > a0):
            self.emptied = -1
        if t >= self.start:
            for x0, x1, s in ((b0, b1, 1), (a0, a1, -1)):
                if x0 is None or x1 == x0:
                    continue
                worse = x1 is None or (x1 < x0 if s == 1 else x1 > x0)
                if worse:
                    cause = QUOTE_CAUSES[0] if etype == 4 else QUOTE_CAUSES[1] if etype in (2, 3) else QUOTE_CAUSES[3]
                else:
                    cause = QUOTE_CAUSES[2] if etype == 1 else QUOTE_CAUSES[3]
                self.quotes[cause] += 1
        if None in (b0, a0, b1, a1) or t < self.start:
            return None
        if a0 - b0 == 1 and a1 - b1 >= 2:
            self.gap = (b0 + a0, "execution" if etype == 4 else "cancel")
        elif self.gap is not None and a1 - b1 == 1:
            self.gaps[(self.gap[1], b1 + a1 != self.gap[0])] += 1
            self.gap = None
        if a1 - b1 != 1:
            return None
        m = a1 + b1
        last = self.last_mid
        self.last_mid = m
        if last is None or m == last:
            return None
        up = m > last
        if self.last_up is not None:
            self.reversals[up != self.last_up] += 1
        self.last_up = up
        self.move_times.append(t)
        self.adv_q.append(cur[3] if up else cur[5])
        self.opp_q.append(cur[5] if up else cur[3])
        return up

    def quiet(self, t, st):
        if st[0] is None or st[1] is None or st[1] - st[0] != 1 or t < self.start:
            return False
        last = self.move_times[-1] if self.move_times else self.start
        return t - last >= QUIET

    def aggressor_start(self, t, direction, st):
        self.agg_bucket.append(self.queue_bucket(st[3] if direction == 1 else st[5]) if t >= self.start else None)

    def summary(self, aggressor):
        spread = []
        for name, lo, hi in SPREAD_STATES:
            tm = self.spread_time[name]
            spread.append({"name": name, "lo": lo, "hi": hi, "seconds": tm, "new": self.new[name], "new_no_exec": self.new_no_exec[name],
                           "rate": self.new[name] / tm if tm else None, "rate_no_exec": self.new_no_exec[name] / tm if tm else None,
                           "placement": sorted(self.place[name].items())})
        queue = []
        for i, (lo, hi) in enumerate(QUEUE_BUCKETS):
            sizes = sorted(a for a, b in zip(aggressor, self.agg_bucket) if b == i)
            tm = self.queue_time[i]
            queue.append({"lo": lo, "hi": hi, "seconds": tm, "count": len(sizes), "rate": len(sizes) / tm if tm else None, "sizes": sizes})
        gaps = {}
        for cause in ("execution", "cancel"):
            kept = self.gaps[(cause, True)]
            total = kept + self.gaps[(cause, False)]
            gaps[cause] = {"episodes": total, "kept": kept, "share_kept": kept / total if total else None}
        wide = {k: {"orders": self.wide_side[k], "placement": sorted(self.wide_place[k].items())} for k in ("emptied", "other")}
        rev = self.reversals[True] + self.reversals[False]
        moves = {
            "count": len(self.move_times),
            "share_reversed": self.reversals[True] / rev if rev else None,
            "adv_qty_median": rank(sorted(self.adv_q), 0.5),
            "opp_qty_median": rank(sorted(self.opp_q), 0.5),
        }
        quotes = {k: self.quotes[k] for k in QUOTE_CAUSES}
        return {"spread": spread, "queue": queue, "gaps": gaps, "wide": wide, "moves": moves, "quotes": quotes}


def dist_bucket(d):
    return next(i for i, (lo, hi) in enumerate(MOVE_DIST) if lo <= d <= hi)


def snapshot(orders, st, up):
    bid, ask = st[0], st[1]
    ids = array("q")
    codes = array("b")
    for oid, o in orders.items():
        d = (bid - o[1]) if o[2] == 1 else (o[1] - ask)
        toward = 0 if up is None else int((o[2] == -1) == up)
        ids.append(oid)
        codes.append(toward * len(MOVE_DIST) + dist_bucket(d))
    return ids, codes


def follow_rates(snaps, move_times, ends):
    expo = Counter()
    canc = Counter()
    cohort = Counter()
    inf = float("inf")
    for t0, up, ids, codes in snaps:
        kind = "placebo" if up is None else "move"
        k = bisect.bisect_right(move_times, t0)
        nxt = move_times[k] if k < len(move_times) else inf
        bounds = [(t0 + a, min(t0 + b, nxt)) for a, b in MOVE_WINDOWS]
        for oid, code in zip(ids, codes):
            cohort[(kind, code)] += 1
            et, cancelled = ends.get(oid, (inf, False))
            for w, (lo, hi) in enumerate(bounds):
                if hi <= lo or et <= lo:
                    break
                expo[(kind, code, w)] += min(et, hi) - lo
                if et <= hi:
                    if cancelled:
                        canc[(kind, code, w)] += 1
                    break
    cells = []
    nd = len(MOVE_DIST)
    for toward in (1, 0):
        for b, (dlo, dhi) in enumerate(MOVE_DIST):
            code = toward * nd + b
            for w, (wlo, whi) in enumerate(MOVE_WINDOWS):
                e = expo[("move", code, w)]
                c = canc[("move", code, w)]
                be = expo[("placebo", b, w)]
                bc = canc[("placebo", b, w)]
                rate = c / e if e else None
                base = bc / be if be else None
                extra = max(0.0, rate - base) if rate is not None and base is not None else 0.0
                cells.append({"side": "toward" if toward else "away", "dlo": dlo, "dhi": dhi, "wlo": wlo, "whi": whi,
                              "orders": cohort[("move", code)], "exposure": e, "cancels": c, "rate": rate,
                              "base_rate": base, "base_cancels": bc, "extra_rate": extra, "p_extra": 1 - math.exp(-extra * (whi - wlo))})
    return cells


def size_hist(sizes):
    c = Counter(sizes)
    n = len(sizes)
    exact = [v for v, k in c.most_common(10) if k / n >= 0.01] if n else []
    rest = [s for s in sizes if s not in exact]
    buckets = []
    for lo, hi in SIZE_BUCKETS:
        k = sum(1 for s in rest if s >= lo and (hi is None or s <= hi))
        buckets.append({"lo": lo, "hi": hi, "count": k, "share": share(k, n)})
    s = sorted(sizes)
    return {
        "count": n,
        "mean": round(sum(s) / n, 2) if n else None,
        "median": rank(s, 0.5),
        "p90": rank(s, 0.9),
        "exact": [{"size": v, "count": c[v], "share": share(c[v], n)} for v in exact],
        "other_buckets": buckets,
    }


def life_hist(lives):
    s = sorted(lives)
    n = len(s)
    buckets = []
    for lo, hi in zip(LIFE_EDGES, LIFE_EDGES[1:]):
        k = sum(1 for x in s if x >= lo and (hi is None or x < hi))
        buckets.append({"lo_s": lo, "hi_s": hi, "count": k, "share": share(k, n)})
    return {
        "count": n,
        "median_s": rank(s, 0.5),
        "p90_s": rank(s, 0.9),
        "histogram": buckets,
    }


class MidChanges:
    """Every change of the mid, attributed to the event that caused it.

    cum[c] is the running sum of mid changes caused by category c = 2 * kind + side, kind 0 execution, 1 cancel,
    2 new order, side 0 for events on the bid, 1 on the ask. While one side is empty there is no mid; the change is
    then counted, against the last two-sided mid, at the event that makes the book two-sided again.
    """

    def __init__(self):
        self.t = array("d")
        self.cum = [array("d", [0.0]) for _ in range(6)]
        self.last = math.nan

    def add(self, t, etype, direction, m):
        if math.isnan(m):
            return
        if not math.isnan(self.last) and m != self.last:
            c = 2 * (0 if etype == 4 else 1 if etype in (2, 3) else 2) + (0 if direction == 1 else 1)
            self.t.append(t)
            for k, a in enumerate(self.cum):
                a.append(a[-1] + (m - self.last if k == c else 0.0))
        self.last = m

    def parts(self, t0, t1, direction):
        """Move against a resting order of side direction from changes in (t0, t1], by JUMP_PARTS."""
        j0 = bisect.bisect_right(self.t, t0)
        j1 = bisect.bisect_right(self.t, t1)
        hit = 0 if direction == 1 else 1
        out = []
        for kind in range(3):
            for side in (hit, 1 - hit):
                a = self.cum[2 * kind + side]
                out.append(-direction * (a[j1] - a[j0]))
        return out


def adverse_moves(execs, aggressor, aggs, mid_t, mid_v, changes, start, end):
    """Move of the mid against the resting side of each visible execution, in ticks, weighted by executed quantity.

    The mid at execution is the one in force just before the aggressive order's first fill; the later mid is the one in
    force at t + h (h = 0: just after every event with the execution's timestamp). Only executions from start to
    end - max(h) with a two-sided book at every point are used, so every horizon uses the same executions. The move
    from JUMP[0] to JUMP[1] seconds is also split into the events that caused it (JUMP_PARTS; a cancel or new order
    can only move the mid at the best price), and the executions are also split by whether another aggressive order on
    the same side arrives in that interval ("followed" / "not_followed"). Standard errors are a jackknife over ADVERSE_BLOCK-second blocks of
    execution time.
    """
    last = ADVERSE_HORIZONS[-1]
    nh = len(ADVERSE_HORIZONS)
    i0, i1 = ADVERSE_HORIZONS.index(JUMP[0]), ADVERSE_HORIZONS.index(JUMP[1])
    side_t = {d: [t for t, x in aggs if x == d] for d in (1, -1)}
    rows = []
    dropped = 0
    for t, q, direction, m0, agg in execs:
        if t < start or t > end - last:
            continue
        later = [mid_v[bisect.bisect_right(mid_t, t + h) - 1] for h in ADVERSE_HORIZONS]
        if m0 is None or any(math.isnan(m) for m in later):
            dropped += 1
            continue
        moves = [(m0 - m) if direction == 1 else (m - m0) for m in later]
        parts = changes.parts(t + JUMP[0], t + JUMP[1], direction)
        jump = moves[i1] - moves[i0]
        st = side_t[direction]
        k = bisect.bisect_right(st, t + JUMP[0])
        followed = k < len(st) and st[k] <= t + JUMP[1]
        rows.append((int((t - start) // ADVERSE_BLOCK), q, agg, moves + [jump] + parts + [jump - sum(parts)], followed))
    sizes = sorted(aggressor[a] for a in {r[2] for r in rows})
    med = rank(sizes, 0.5)

    def stats(sel):
        qty = sum(r[1] for r in sel)
        blocks = sorted({r[0] for r in sel})
        nv = nh + len(JUMP_PARTS) + 2
        means, ses = [], []
        for i in range(nv):
            num = sum(r[1] * r[3][i] for r in sel)
            means.append(num / qty if qty else None)
            if len(blocks) < 2:
                ses.append(None)
                continue
            bq = Counter()
            bn = Counter()
            for r in sel:
                bq[r[0]] += r[1]
                bn[r[0]] += r[1] * r[3][i]
            jack = [(num - bn[b]) / (qty - bq[b]) for b in blocks if qty - bq[b] > 0]
            jm = sum(jack) / len(jack)
            ses.append(math.sqrt((len(jack) - 1) / len(jack) * sum((x - jm) ** 2 for x in jack)))
        return {"executions": len(sel), "aggressors": len({r[2] for r in sel}), "qty": qty,
                "mean_ticks": means[:nh], "block_se_ticks": ses[:nh],
                "jump": {"parts": ["total"] + JUMP_PARTS + ["residual"], "mean_ticks": means[nh:], "block_se_ticks": ses[nh:]}}

    return {
        "horizons_s": ADVERSE_HORIZONS,
        "jump_s": list(JUMP),
        "window": [start, end - last],
        "dropped_one_side_empty": dropped,
        "aggressor_median": med,
        "all": stats(rows),
        "big": stats([r for r in rows if aggressor[r[2]] > med]),
        "small": stats([r for r in rows if aggressor[r[2]] <= med]),
        "followed": stats([r for r in rows if r[4]]),
        "not_followed": stats([r for r in rows if not r[4]]),
    }


def clustering(aggs, start, end):
    """Side clustering of aggressive orders (an aggressor = executions with the same timestamp and resting side).

    For each pair of consecutive aggressors from start to end: whether the second is on the same side, by the time
    between them (bins are (lo, hi] seconds). Same-side executions with the same timestamp are one aggressor unless
    another message (such as a hidden execution) comes between them, so pairs with no time between them get their own
    row. A burst is a run of same-side aggressors
    each less than BURST_GAP seconds after the previous one.
    """
    a = [x for x in aggs if start <= x[0] <= end]
    n = Counter()
    same = Counter()
    for (t0, d0), (t1, d1) in zip(a, a[1:]):
        g = t1 - t0
        name = next(nm for nm, lo, hi in CLUSTER_GAPS if (g == 0 if hi == 0 else lo < g <= hi))
        n[name] += 1
        same[name] += d0 == d1
    runs = []
    for k, (t, d) in enumerate(a):
        if k and d == a[k - 1][1] and t - a[k - 1][0] < BURST_GAP:
            runs[-1] += 1
        else:
            runs.append(1)
    total = sum(n.values())
    return {
        "aggressors": len(a),
        "p_same": share(sum(same.values()), total),
        "by_gap": [{"name": nm, "pairs": n[nm], "same": same[nm], "p_same": share(same[nm], n[nm])} for nm, _, _ in CLUSTER_GAPS],
        "bursts": {
            "count": len(runs),
            "mean_len": round(sum(runs) / len(runs), 4) if runs else None,
            "max_len": max(runs) if runs else None,
            "buckets": [{"lo": lo, "hi": hi, "bursts": sum(1 for x in runs if x >= lo and (hi is None or x <= hi)),
                         "share_bursts": share(sum(1 for x in runs if x >= lo and (hi is None or x <= hi)), len(runs)),
                         "share_aggressors": share(sum(x for x in runs if x >= lo and (hi is None or x <= hi)), len(a))}
                        for lo, hi in BURST_BUCKETS],
        },
    }


def calibrate(path):
    m = NAME.match(path.name)
    return measure(path, m.group(1), m.group(2), int(m.group(3)) / 1000, int(m.group(4)) / 1000)


def measure(path, ticker, date, origin, end):
    windows = {"all": Window(origin, end), "after_warmup": Window(origin + WARMUP, end)}
    book = Book()
    orders = {}
    types = Counter()
    unknown = Counter()
    unknown_after = Counter()
    new_sizes = []
    exec_sizes = []
    aggressor = []
    last_exec = None
    exec_mid = None
    execs = []
    mid_t = array("d", [origin])
    mid_v = array("d", [math.nan])
    changes = MidChanges()
    aggs = []
    lives = []
    lives_by_place = []
    fate = Counter()
    mids = []
    st = book.state()
    last_t = origin
    with open(path, newline="") as f:
        exec_times = {row[0] for row in csv.reader(f) if row and row[1] in ("4", "5")}
    flow = Flow(origin + WARMUP, end, exec_times)
    ends = {}
    snaps = []
    grid_t = origin + WARMUP

    news = []
    replace_cancels = []
    with open(path, newline="") as f:
        for seq, row in enumerate(csv.reader(f)):
            if not row:
                continue
            t = float(row[0])
            etype, oid, size, raw, direction = (int(x) for x in row[1:6])
            types[etype] += 1
            while origin + len(mids) <= t:
                mids.append(None if st[0] is None or st[1] is None else (st[0] + st[1]) / 2)
            for w in windows.values():
                w.hold(last_t, t, st)
            flow.hold(last_t, t, st)
            while grid_t < t and grid_t < end:
                if flow.quiet(grid_t, st):
                    snaps.append((grid_t, None, *snapshot(orders, st, None)))
                grid_t += PLACEBO_STEP
            last_t = t
            if etype == 1:
                new_sizes.append(size)
            if etype == 4:
                exec_sizes.append(size)
                key = (row[0], direction)
                if key == last_exec:
                    aggressor[-1] += size
                else:
                    aggressor.append(size)
                    flow.aggressor_start(t, direction, st)
                    exec_mid = None if st[0] is None or st[1] is None else (st[0] + st[1]) / 2
                    aggs.append((t, direction))
                execs.append((t, size, direction, exec_mid, len(aggressor) - 1))
                last_exec = key
            else:
                last_exec = None
            if etype not in (1, 2, 3, 4):
                continue
            if etype != 1 and oid not in orders:
                unknown[etype] += 1
                if t >= origin + WARMUP:
                    unknown_after[etype] += 1
                continue
            ticks = raw // 100
            if etype == 1:
                for w in windows.values():
                    w.placement(t, direction, ticks, st)
                flow.new_order(t, row[0], direction, ticks, st)
                same = st[0] if direction == 1 else st[1]
                dist = None if same is None else ((same - ticks) if direction == 1 else (ticks - same))
                orders[oid] = [size, ticks, direction, t, False, dist, flow.spread_state(st)]
                news.append((t, seq, direction, size, dist))
                book.add(direction, ticks, size)
            else:
                o = orders[oid]
                if etype == 3 and t >= origin + WARMUP:
                    same = st[0] if o[2] == 1 else st[1]
                    d = None if same is None else ((same - o[1]) if o[2] == 1 else (o[1] - same))
                    if d is not None and 0 <= d <= REPLACE_NEAR:
                        moved = bool(flow.move_times) and t - flow.move_times[-1] <= REPLACE_AFTER_MOVE
                        replace_cancels.append((t, seq, o[2], o[0], 0 if moved else 1))
                if etype == 4:
                    for w in windows.values():
                        w.trade(t, book.levels[o[2]][o[1]])
                cut = o[0] if etype == 3 else min(size, o[0])
                o[0] -= cut
                if o[0] <= 0:
                    book.remove(o[2], o[1], cut)
                    del orders[oid]
                    ends[oid] = (t, etype != 4)
                    if etype == 4:
                        fate["executed"] += 1
                    else:
                        fate["cancelled_after_partial_fill" if o[4] else "cancelled"] += 1
                        lives.append(t - o[3])
                        lives_by_place.append((o[5], o[6], t - o[3]))
                else:
                    book.reduce(o[2], o[1], cut)
                    if etype == 4:
                        o[4] = True
            prev = st
            st = book.state()
            m = math.nan if st[0] is None or st[1] is None else (st[0] + st[1]) / 2
            if not (m == mid_v[-1] or (math.isnan(m) and math.isnan(mid_v[-1]))):
                mid_t.append(t)
                mid_v.append(m)
            changes.add(t, etype, direction, m)
            up = flow.transition(t, etype, prev, st)
            if up is not None:
                snaps.append((t, up, *snapshot(orders, st, up)))

    while origin + len(mids) <= end:
        mids.append(None if st[0] is None or st[1] is None else (st[0] + st[1]) / 2)
    for w in windows.values():
        w.hold(last_t, end, st)
    flow.hold(last_t, end, st)

    total = sum(types.values())
    cancels = types[2] + types[3]
    core = types[1] + cancels + types[4]
    placed = types[1] - unknown[1]
    cancelled = fate["cancelled"] + fate["cancelled_after_partial_fill"]
    still = len(orders)
    after = windows["after_warmup"].summary(mids, origin)
    every = windows["all"].summary(mids, origin)
    valid = [x for x in mids if x is not None]

    def pick(s):
        return {
            "placement_share_join": s["placement"]["share_join"],
            "placement_share_behind": s["placement"]["share_behind"],
            "placement_share_improve": s["placement"]["share_improve"],
            "placement_share_cross_opposite": s["placement"]["share_cross_opposite"],
            "placement_no_same_side_best": s["placement"]["no_same_side_best"],
            "spread_share_1": s["spread"]["share_1"],
            "spread_share_2": s["spread"]["share_2"],
            "spread_share_3plus": s["spread"]["share_3plus"],
            "spread_mean_ticks": s["spread"]["mean_ticks"],
            "mid_std_1s": s["mid_change"]["1s"]["std_ticks"],
            "mid_std_10s": s["mid_change"]["10s"]["std_ticks"],
            "bid_orders_median": s["best_depth"]["bid_orders"]["median"],
            "ask_orders_median": s["best_depth"]["ask_orders"]["median"],
            "bid_qty_median": s["best_depth"]["bid_qty"]["median"],
            "ask_qty_median": s["best_depth"]["ask_qty"]["median"],
            "queue_at_trade_median": s["queue_at_trade"]["median"],
            "queue_at_trade_p90": s["queue_at_trade"]["p90"],
        }

    a, b = pick(every), pick(after)
    burst = {g: bursts(aggs, aggressor, flow.agg_bucket, flow.queue_time, origin + WARMUP, end, g) for g in BURST_SENSITIVITY}
    repl = replacement(replace_cancels, news, origin + WARMUP, end)
    raw = {"bursts": burst[BURST_GAP][1], "replacement": repl[1], "new_sizes": new_sizes, "aggressor": aggressor, "lives": lives, "lives_by_place": lives_by_place, "flow": flow.summary(aggressor),
           "follow": follow_rates(snaps, flow.move_times, ends)}
    return raw, {
        "ticker": ticker,
        "date": date,
        "source": path.name,
        "window_seconds": end - origin,
        "warmup_seconds": WARMUP,
        "tick_dollars": 0.01,
        "mean_mid_dollars": round(sum(valid) / len(valid) / 100, 4) if valid else None,
        "events": {
            "total": total,
            "by_type": {str(k): types[k] for k in sorted(types)},
            "per_second": round(total / (end - origin), 3),
            "new_limit": {"count": types[1], "share": share(types[1], core)},
            "cancel": {"count": cancels, "share": share(cancels, core), "partial": types[2], "full_delete": types[3]},
            "visible_execution": {"count": types[4], "share": share(types[4], core)},
            "hidden_execution": {"count": types[5]},
            "share_base": "new_limit + cancel + visible_execution",
            "unknown_order_events": {str(k): unknown[k] for k in sorted(unknown)},
            "unknown_order_events_after_warmup": {str(k): unknown_after[k] for k in sorted(unknown_after)},
        },
        "placement": after["placement"],
        "sizes": {
            "new_limit": size_hist(new_sizes),
            "visible_execution": size_hist(exec_sizes),
            "aggressor_estimate": size_hist(aggressor),
        },
        "cancel_lifetime": life_hist(lives),
        "fates": {
            "placed": placed,
            "cancelled": cancelled,
            "cancelled_after_partial_fill": fate["cancelled_after_partial_fill"],
            "executed": fate["executed"],
            "resting_at_end": still,
            "share_cancelled": share(cancelled, placed),
            "share_executed": share(fate["executed"], placed),
            "share_resting_at_end": share(still, placed),
        },
        "targets": {k: after[k] for k in ("spread", "mid_change", "best_depth", "queue_at_trade")},
        "warmup_effect": {k: {"all_events": a[k], "after_warmup": b[k]} for k in a},
        "adverse_move": adverse_moves(execs, aggressor, aggs, mid_t, mid_v, changes, origin + WARMUP, end),
        "aggressor_clustering": clustering(aggs, origin + WARMUP, end),
        "bursts": {f"{g:g}": burst[g][0] for g in BURST_SENSITIVITY},
        "replacement": repl[0],
    }


def hist_line(name, pairs):
    return f"{name} {len(pairs)} " + " ".join(f"{v} {w}" for v, w in pairs)


def ks_distance(a, b):
    """Largest gap between the empirical distribution functions of a and b."""
    a, b = sorted(a), sorted(b)
    i = j = 0
    d = 0.0
    while i < len(a) and j < len(b):
        x = min(a[i], b[j])
        while i < len(a) and a[i] == x:
            i += 1
        while j < len(b) and b[j] == x:
            j += 1
        d = max(d, abs(i / len(a) - j / len(b)))
    return d


def bursts(aggs, sizes, buckets, queue_time, start, end, gap):
    """Aggressive orders grouped into bursts (parent orders): runs of same-side aggressors, each less than gap seconds
    after the previous one (the grouping clustering() uses). Only bursts whose first piece comes after start count. A
    burst's queue bucket is the quantity at the opposite best when its first piece arrives, and burst starts per second
    are per second of side-time in that bucket, as for aggressive_rate_queue. Returns the summary and the raw lists.
    """
    runs = []
    for k, (t, d) in enumerate(aggs):
        if k and d == aggs[k - 1][1] and t - aggs[k - 1][0] < gap:
            runs[-1].append(k)
        else:
            runs.append([k])
    runs = [r for r in runs if buckets[r[0]] is not None]
    window = end - start
    queue = []
    for i, (lo, hi) in enumerate(QUEUE_BUCKETS):
        n = sum(1 for r in runs if buckets[r[0]] == i)
        tm = queue_time[i]
        queue.append({"lo": lo, "hi": hi, "seconds": tm, "starts": n, "rate": n / tm if tm else None})
    lengths = [len(r) for r in runs]
    gaps = [aggs[k + 1][0] - aggs[k][0] for r in runs for k in r[:-1]]
    first = [sizes[r[0]] for r in runs]
    later = [sizes[k] for r in runs for k in r[1:]]
    first_by_queue = [[sizes[r[0]] for r in runs if buckets[r[0]] == i] for i in range(len(QUEUE_BUCKETS))]
    mean_len = sum(lengths) / len(lengths) if lengths else None
    implied = sum(q["rate"] * q["seconds"] for q in queue if q["rate"] is not None) / window * mean_len if lengths else None

    def sz(v):
        v = sorted(v)
        return {"count": len(v), "mean": round(sum(v) / len(v), 2) if v else None, "median": rank(v, 0.5), "p90": rank(v, 0.9),
                "share_100": share(sum(1 for x in v if x == 100), len(v))}

    g = sorted(gaps)
    summary = {
        "gap_s": gap,
        "bursts": len(runs),
        "rate": len(runs) / window,
        "queue": queue,
        "length": {"mean": round(mean_len, 4) if lengths else None, "median": rank(sorted(lengths), 0.5), "p90": rank(sorted(lengths), 0.9),
                   "max": max(lengths) if lengths else None,
                   "buckets": [{"lo": lo, "hi": hi, "share_bursts": share(sum(1 for x in lengths if x >= lo and (hi is None or x <= hi)), len(lengths))}
                               for lo, hi in BURST_BUCKETS]},
        "gaps": {"count": len(g), "median_s": rank(g, 0.5), "p90_s": rank(g, 0.9), "mean_s": sum(g) / len(g) if g else None},
        "size_first": sz(first),
        "size_later": sz(later),
        "size_ks": round(ks_distance(first, later), 4) if first and later else None,
        "size_first_by_queue": [sz(v) for v in first_by_queue],
        "implied_aggressive_rate": implied,
        "measured_aggressive_rate": sum(1 for t, _ in aggs if start <= t <= end) / window,
    }
    return summary, {"rate": len(runs) / window, "queue": queue, "lengths": lengths, "gaps": gaps, "first": first, "later": later,
                     "first_by_queue": first_by_queue}


def replacement(cancels, news, start, end):
    """Inferred re-placement of cancelled orders (LOBSTER does not link a cancel to a later new order).

    cancels: full cancels (type 3) of orders 0..REPLACE_NEAR ticks behind their side's best, as (time, message number,
    side, size, group), group 0 if the mid moved (at a 1-tick spread) within REPLACE_AFTER_MOVE seconds before, else 1.
    news: every new order as (time, message number, side, size, placement relative to its side's best, None if empty).
    For each cancel, the first later new order on the same side with the same size, if it arrives within the last
    REPLACE_WINDOWS bound, is put in the window its delay falls in. The baseline does the same after REPLACE_BASELINE
    random moments (fixed seed) per cancel, keeping the cancel's side and size. Excess probability = cancel - baseline,
    at least 0; the placement histogram of re-placed orders is the cancels' first matches minus the baseline's (per
    random moment), at least 0.
    """
    by_key = {}
    for t, seq, side, size, d in news:
        k = by_key.setdefault((side, size), ([], [], []))
        k[0].append(t)
        k[1].append(seq)
        k[2].append(d)
    last = REPLACE_WINDOWS[-1][1]

    def window(delay):
        return next(i for i, (lo, hi) in enumerate(REPLACE_WINDOWS) if delay <= hi)

    rng = random.Random(1)
    groups = []
    raw = []
    for g in range(len(REPLACE_GROUPS)):
        sel = [c for c in cancels if c[4] == g]
        hit = Counter()
        base = Counter()
        delays = [[] for _ in REPLACE_WINDOWS]
        place = Counter()
        place_base = Counter()
        for t, seq, side, size, _ in sel:
            k = by_key.get((side, size))
            if k is None:
                continue
            j = bisect.bisect_right(k[1], seq)
            if j < len(k[0]) and k[0][j] - t <= last:
                w = window(k[0][j] - t)
                hit[w] += 1
                delays[w].append(k[0][j] - t)
                if k[2][j] is not None:
                    place[k[2][j]] += 1
            for _ in range(REPLACE_BASELINE):
                u = rng.uniform(start, end - last)
                j = bisect.bisect_right(k[0], u)
                if j < len(k[0]) and k[0][j] - u <= last:
                    base[window(k[0][j] - u)] += 1
                    if k[2][j] is not None:
                        place_base[k[2][j]] += 1
        n = len(sel)
        wins = []
        for i, (lo, hi) in enumerate(REPLACE_WINDOWS):
            pc_ = hit[i] / n if n else None
            pb = base[i] / (REPLACE_BASELINE * n) if n else None
            wins.append({"lo": lo, "hi": hi, "matches": hit[i], "p_cancel": pc_, "p_baseline": pb,
                         "excess": max(0.0, pc_ - pb) if n else None,
                         "se": math.sqrt(pc_ * (1 - pc_) / n + pb * (1 - pb) / (REPLACE_BASELINE * n)) if n else None})
        excess_place = {d: max(0.0, place[d] - place_base[d] / REPLACE_BASELINE) for d in set(place) | set(place_base)}
        excess_place = {d: v for d, v in excess_place.items() if v > 0}
        tot = sum(excess_place.values())
        groups.append({"name": REPLACE_GROUPS[g], "cancels": n, "windows": wins, "excess_total": sum(w["excess"] for w in wins) if n else None,
                       "placement_share": {str(d): round(v / tot, 6) for d, v in sorted(excess_place.items())} if tot else {}})
        raw.append({"windows": wins, "delays": delays, "placement": sorted(excess_place.items())})
    return {"near_ticks": REPLACE_NEAR, "after_move_s": REPLACE_AFTER_MOVE, "baseline_moments": REPLACE_BASELINE, "groups": groups}, raw


def pair_window(repl):
    """Longest pairing window for replace pairs: the v7 windows, from the first, in which the random baseline explains at
    most PAIR_FALSE_MAX of the matches (p_baseline <= PAIR_FALSE_MAX * p_cancel) in both groups of cancels."""
    w = 0.0
    for i, (lo, hi) in enumerate(REPLACE_WINDOWS):
        if all(g["cancels"] == 0 or g["windows"][i]["p_baseline"] <= PAIR_FALSE_MAX * g["windows"][i]["p_cancel"] for g in repl["groups"]):
            w = hi
        else:
            break
    return w


def read_rows(path):
    rows = []
    with open(path, newline="") as f:
        for row in csv.reader(f):
            if row:
                rows.append((float(row[0]), int(row[1]), int(row[2]), int(row[3]), int(row[4]) // 100, int(row[5])))
    return rows


def replace_pairs(rows, window):
    """Replace pairs: each full delete (type 3), in time order, takes the first later new order (type 1) on the same side
    with the same size, at most window seconds later, that no earlier delete has taken. Returns {add message number:
    delete message number}."""
    waiting = {}
    pair = {}
    for seq, (t, etype, _, size, _, direction) in enumerate(rows):
        if etype == 3:
            waiting.setdefault((direction, size), deque()).append((t, seq))
        elif etype == 1:
            q = waiting.get((direction, size))
            while q and t - q[0][0] > window:
                q.popleft()
            if q:
                pair[seq] = q.popleft()[1]
    return pair


def merged_cells(items, enough):
    """items: (spread state name, placement, value). Per spread state, adjacent PLACE_BUCKETS are merged until enough(values)."""
    cells = []
    for sname, slo, shi in SPREAD_STATES:
        merged = []
        for _, lo, hi in PLACE_BUCKETS:
            v = [x for st, d, x in items if st == sname and d is not None and lo <= d <= hi]
            if merged and not enough(merged[-1][2]):
                merged[-1] = [merged[-1][0], hi, merged[-1][2] + v]
            else:
                merged.append([lo, hi, v])
        if len(merged) > 1 and not enough(merged[-1][2]):
            last = merged.pop()
            merged[-1] = [merged[-1][0], last[1], merged[-1][2] + last[2]]
        for lo, hi, v in merged:
            cells.append((sname, slo, shi, lo, hi, v))
    return cells


def follow_kinds(snaps, move_times, ends, dest_of):
    """follow_rates() on the cleaned stream: extra moves and extra final cancels after a mid move, each against its own
    baseline, by side and distance from the new best, in the same windows. Also the placement of moved orders after the
    move (dest_of), each post-move move weighted by the share of its cell's move rate that is extra."""
    expo = Counter()
    cnt = Counter()
    cohort = Counter()
    hits = []
    inf = float("inf")
    for t0, up, ids, codes in snaps:
        kind = "placebo" if up is None else "move"
        k = bisect.bisect_right(move_times, t0)
        nxt = move_times[k] if k < len(move_times) else inf
        bounds = [(t0 + a, min(t0 + b, nxt)) for a, b in MOVE_WINDOWS]
        for oid, code in zip(ids, codes):
            cohort[(kind, code)] += 1
            et, how = ends.get(oid, (inf, None))
            for w, (lo, hi) in enumerate(bounds):
                if hi <= lo or et <= lo:
                    break
                expo[(kind, code, w)] += min(et, hi) - lo
                if et <= hi:
                    if how in ("move", "cancel"):
                        cnt[(kind, code, w, how)] += 1
                        if how == "move" and kind == "move":
                            hits.append((code, w, oid))
                    break
    cells = []
    nd = len(MOVE_DIST)
    share_extra = {}
    for toward in (1, 0):
        for b, (dlo, dhi) in enumerate(MOVE_DIST):
            code = toward * nd + b
            for w, (wlo, whi) in enumerate(MOVE_WINDOWS):
                e = expo[("move", code, w)]
                be = expo[("placebo", b, w)]
                c = {"side": "toward" if toward else "away", "dlo": dlo, "dhi": dhi, "wlo": wlo, "whi": whi, "orders": cohort[("move", code)], "exposure": e}
                for how in ("move", "cancel"):
                    n = cnt[("move", code, w, how)]
                    bn = cnt[("placebo", b, w, how)]
                    rate = n / e if e else None
                    base = bn / be if be else None
                    extra = max(0.0, rate - base) if rate is not None and base is not None else 0.0
                    c[how] = {"count": n, "rate": rate, "base_count": bn, "base_rate": base, "extra_rate": extra, "p_extra": 1 - math.exp(-extra * (whi - wlo))}
                share_extra[(code, w)] = c["move"]["extra_rate"] / c["move"]["rate"] if c["move"]["rate"] else 0.0
                cells.append(c)
    place = {"toward": Counter(), "away": Counter()}
    for code, w, oid in hits:
        d = dest_of.get(oid)
        if d is not None and share_extra[(code, w)] > 0:
            place["toward" if code // nd else "away"][d] += share_extra[(code, w)]
    return cells, {k: sorted(v.items()) for k, v in place.items()}


def clean(path, origin, end, window):
    """Stage 1 and 2 of v8: replace pairs (replace_pairs) become moves of one order, every message gets exactly one
    category (genuine new order, move, partial cancel, final cancel, execution, other), and the cleaned stream is measured:
    genuine new orders, order segments (from placement or the last move to the next move, final cancel or execution), the
    placement of moved orders, and the reaction to mid moves."""
    rows = read_rows(path)
    pair = replace_pairs(rows, window)
    moved = set(pair.values())
    start = origin + WARMUP
    types = Counter(r[1] for r in rows)
    cat = Counter()
    for seq, r in enumerate(rows):
        if r[1] == 1:
            cat["move add" if seq in pair else "genuine"] += 1
        elif r[1] == 3:
            cat["move delete" if seq in moved else "final"] += 1
        elif r[1] == 2:
            cat["partial"] += 1
        elif r[1] in (4, 5):
            cat["execution"] += 1
        else:
            cat["other"] += 1
    budget = {"seconds": end - origin, "messages": len(rows), "raw_new": types[1], "raw_delete": types[3], "genuine": cat["genuine"],
              "moves": len(pair), "final": cat["final"], "partial": cat["partial"], "execution": cat["execution"], "other": cat["other"],
              "move_add": cat["move add"], "move_delete": cat["move delete"]}
    budget["ok"] = (len(moved) == len(pair) and cat["move add"] == len(pair) and cat["move delete"] == len(pair)
                    and cat["genuine"] + len(pair) == types[1] and cat["final"] + len(pair) == types[3]
                    and sum(cat.values()) == len(rows) and cat["partial"] == types[2] and cat["execution"] == types[4] + types[5])
    exec_times = {r[0] for r in rows if r[1] in (4, 5)}
    book = Book()
    orders = {}
    flow = Flow(start, end, exec_times)
    st = book.state()
    last_t = origin
    new_sizes = []
    place = Counter()
    segs = []
    move_from = {}
    dests = []
    dest_of = {}
    root = {}
    nmoves = {}
    delays = []
    ends = {}
    snaps = []
    grid_t = start
    adds = Counter()
    for seq, (t, etype, oid, size, ticks, direction) in enumerate(rows):
        flow.hold(last_t, t, st)
        while grid_t < t and grid_t < end:
            if flow.quiet(grid_t, st):
                snaps.append((grid_t, None, *snapshot(orders, st, None)))
            grid_t += PLACEBO_STEP
        last_t = t
        if etype not in (1, 2, 3, 4):
            continue
        if etype == 1:
            same = st[0] if direction == 1 else st[1]
            d = None if same is None else ((same - ticks) if direction == 1 else (ticks - same))
            sname = flow.spread_state(st)
            if seq in pair:
                ds = pair[seq]
                delays.append(t - rows[ds][0])
                old = rows[ds][2]
                r0 = root.get(old, old)
                root[oid] = r0
                nmoves[r0] = nmoves.get(r0, 0) + 1
                info = move_from.pop(ds, None)
                if info is not None:
                    dests.append((info[0], info[1], d, ticks == info[2]))
                dest_of[old] = d
                if t >= start:
                    adds[(sname, "move")] += 1
            else:
                root[oid] = oid
                nmoves[oid] = 0
                new_sizes.append(size)
                flow.new_order(t, t, direction, ticks, st)
                if t >= start:
                    adds[(sname, "genuine")] += 1
                    if d is not None:
                        place[d] += 1
            orders[oid] = [size, ticks, direction, t, d, sname]
            book.add(direction, ticks, size)
        else:
            if oid not in orders:
                continue
            o = orders[oid]
            if etype == 3 and seq in moved:
                same = st[0] if o[2] == 1 else st[1]
                move_from[seq] = ((same - o[1]) if o[2] == 1 else (o[1] - same), flow.spread_state(st), o[1])
            cut = o[0] if etype == 3 else min(size, o[0])
            o[0] -= cut
            if o[0] <= 0:
                book.remove(o[2], o[1], cut)
                del orders[oid]
                how = "exec" if etype == 4 else "move" if seq in moved else "cancel"
                ends[oid] = (t, how)
                segs.append((o[5], o[4], how, t - o[3]))
            else:
                book.reduce(o[2], o[1], cut)
        prev = st
        st = book.state()
        up = flow.transition(t, etype, prev, st)
        if up is not None:
            snaps.append((t, up, *snapshot(orders, st, up)))
    flow.hold(last_t, end, st)
    react, react_place = follow_kinds(snaps, flow.move_times, ends, dest_of)
    fl = flow.summary([])
    seg_cells = merged_cells([(s, d, (k, x)) for s, d, k, x in segs if k in ("move", "cancel")], lambda v: len(v) >= MIN_LIFE_CELL)
    move_cells = merged_cells([(s, d, x) for d, s, x, _ in dests if x is not None], lambda v: len(v) >= MIN_LIFE_CELL)
    return {"window": window, "budget": budget, "delays": delays, "dests": dests, "nmoves": list(nmoves.values()), "adds": adds,
            "new_sizes": new_sizes, "placement": sorted((d, c) for d, c in place.items() if PLACE_MIN <= d <= PLACE_MAX),
            "place_counts": place, "flow": fl, "segments": segs, "seg_cells": seg_cells, "move_cells": move_cells,
            "react": react, "react_place": react_place, "moves_count": len(flow.move_times)}


def life_pairs(lives):
    c = Counter(math.floor(math.log10(x) * LIFE_BINS_PER_DECADE) if x > 0 else None for x in lives)
    pairs = []
    if None in c:
        pairs.append(("0", c.pop(None)))
    for k in sorted(c):
        pairs.append((f"{10 ** ((k + 0.5) / LIFE_BINS_PER_DECADE):.6g}", c[k]))
    return pairs


def place_lives(raw):
    return [(name, lo, hi, sorted(x for d, _, x in raw["lives_by_place"] if d is not None and lo <= d <= hi)) for name, lo, hi in PLACE_BUCKETS]


def place_label(lo, hi):
    if lo <= PLACE_BUCKETS[0][1]:
        return "improve" if hi == -1 else f"<= {hi}"
    if hi >= PLACE_BUCKETS[-1][2]:
        return f">= {lo}"
    return str(lo) if lo == hi else f"{lo}..{hi}"


def life_cells(raw):
    cells = []
    for sname, slo, shi in SPREAD_STATES:
        merged = []
        for _, lo, hi in PLACE_BUCKETS:
            v = [x for d, st, x in raw["lives_by_place"] if st == sname and d is not None and lo <= d <= hi]
            if merged and len(merged[-1][2]) < MIN_LIFE_CELL:
                merged[-1] = [merged[-1][0], hi, merged[-1][2] + v]
            else:
                merged.append([lo, hi, v])
        if len(merged) > 1 and len(merged[-1][2]) < MIN_LIFE_CELL:
            last = merged.pop()
            merged[-1] = [merged[-1][0], last[1], merged[-1][2] + last[2]]
        for lo, hi, v in merged:
            cells.append((sname, slo, shi, lo, hi, sorted(v)))
    return cells


def params_text(r, raw, v7=False):
    """Simulator input for the main version, v6. With v7, also the first-piece sizes by queue and the re-placement
    lines that v7 reads (a negative result, kept for reproducibility; see README.md, "Market simulator")."""
    window = r["window_seconds"]
    h = r["placement"]["histogram"]
    place = [(d, c) for d, c in zip(range(h["min"], h["max"] + 1), h["counts"]) if c]
    lines = [
        f"new_rate {r['events']['new_limit']['count'] / window:.6f}",
        f"aggressive_rate {len(raw['aggressor']) / window:.6f}",
        hist_line("placement", place),
        hist_line("new_size", sorted(Counter(raw["new_sizes"]).items())),
        hist_line("aggressive_size", sorted(Counter(raw["aggressor"]).items())),
        hist_line("cancel_life", life_pairs(raw["lives"])),
    ]
    for _, lo, hi, v in place_lives(raw):
        if v:
            lines.append(hist_line(f"cancel_life_place {lo} {hi}", life_pairs(v)))
    for _, slo, shi, lo, hi, v in life_cells(raw):
        if v:
            lines.append(hist_line(f"cancel_life_cell {slo} {shi} {lo} {hi}", life_pairs(v)))
    wide = raw["flow"]["wide"]
    total = wide["emptied"]["orders"] + wide["other"]["orders"]
    if total and wide["emptied"]["placement"] and wide["other"]["placement"]:
        lines.append(f"wide_emptied_share {wide['emptied']['orders'] / total:.6f}")
        lines.append(hist_line("placement_wide_emptied", wide["emptied"]["placement"]))
        lines.append(hist_line("placement_wide_other", wide["other"]["placement"]))
    for c in raw["follow"]:
        lines.append(f"move_cancel {c['side']} {c['dlo']} {c['dhi']} {c['wlo']:g} {c['whi']:g} {c['extra_rate']:.6g}")
    for x in raw["flow"]["spread"]:
        if x["rate"] is not None and x["placement"]:
            lines.append(f"new_rate_spread {x['lo']} {x['hi']} {x['rate']:.6f}")
            lines.append(hist_line(f"placement_spread {x['lo']} {x['hi']}", x["placement"]))
    for q in raw["flow"]["queue"]:
        if q["rate"] is not None and q["sizes"]:
            lines.append(f"aggressive_rate_queue {q['lo']} {q['hi']} {q['rate']:.6f}")
            lines.append(hist_line(f"aggressive_size_queue {q['lo']} {q['hi']}", sorted(Counter(q["sizes"]).items())))
    b = raw["bursts"]
    if b["lengths"] and b["later"]:
        lines.append(f"burst_rate {b['rate']:.6f}")
        for q in b["queue"]:
            if q["rate"] is not None:
                lines.append(f"burst_rate_queue {q['lo']} {q['hi']} {q['rate']:.6f}")
        lines.append(hist_line("burst_length", sorted(Counter(b["lengths"]).items())))
        lines.append(hist_line("burst_gap", life_pairs(b["gaps"])))
        lines.append(hist_line("burst_size_first", sorted(Counter(b["first"]).items())))
        lines.append(hist_line("burst_size_later", sorted(Counter(b["later"]).items())))
        if v7:
            for q, v in zip(b["queue"], b["first_by_queue"]):
                if v:
                    lines.append(hist_line(f"burst_size_first_queue {q['lo']} {q['hi']}", sorted(Counter(v).items())))
    rp = raw["replacement"]
    if v7 and any(w["excess"] for g in rp for w in g["windows"]) and all(g["placement"] for g in rp):
        lines.append(f"replace_near {REPLACE_NEAR}")
        lines.append(f"replace_after_move {REPLACE_AFTER_MOVE:g}")
        for name, g in zip(REPLACE_GROUPS, rp):
            for w, dl in zip(g["windows"], g["delays"]):
                lines.append(f"replace_prob {name} {w['lo']:g} {w['hi']:g} {w['excess']:.6f}")
                if dl:
                    lines.append(hist_line(f"replace_delay {name} {w['lo']:g} {w['hi']:g}", life_pairs(dl)))
            lines.append(hist_line(f"replace_place {name}", [(d, f"{v:.4f}") for d, v in g["placement"]]))
    return "\n".join(lines) + "\n"


def params_text_v8(r, raw, c):
    """Simulator input for v8: genuine new orders, order segments that end in a move or a final cancel, moves, and
    extra moves and final cancels after mid moves, all measured on the cleaned stream (clean()); aggressive orders as in
    v6 plus v7's first-piece sizes by queue."""
    window = r["window_seconds"]
    lines = [
        f"new_rate {c['budget']['genuine'] / window:.6f}",
        f"aggressive_rate {len(raw['aggressor']) / window:.6f}",
        hist_line("placement", c["placement"]),
        hist_line("new_size", sorted(Counter(c["new_sizes"]).items())),
        hist_line("aggressive_size", sorted(Counter(raw["aggressor"]).items())),
        hist_line("cancel_life", life_pairs([x for _, _, k, x in c["segments"] if k == "cancel"])),
    ]
    wide = c["flow"]["wide"]
    total = wide["emptied"]["orders"] + wide["other"]["orders"]
    if total and wide["emptied"]["placement"] and wide["other"]["placement"]:
        lines.append(f"wide_emptied_share {wide['emptied']['orders'] / total:.6f}")
        lines.append(hist_line("placement_wide_emptied", wide["emptied"]["placement"]))
        lines.append(hist_line("placement_wide_other", wide["other"]["placement"]))
    for x in c["flow"]["spread"]:
        if x["rate"] is not None and x["placement"]:
            lines.append(f"new_rate_spread {x['lo']} {x['hi']} {x['rate']:.6f}")
            lines.append(hist_line(f"placement_spread {x['lo']} {x['hi']}", x["placement"]))
    for q in raw["flow"]["queue"]:
        if q["rate"] is not None and q["sizes"]:
            lines.append(f"aggressive_rate_queue {q['lo']} {q['hi']} {q['rate']:.6f}")
            lines.append(hist_line(f"aggressive_size_queue {q['lo']} {q['hi']}", sorted(Counter(q["sizes"]).items())))
    b = raw["bursts"]
    if b["lengths"] and b["later"]:
        lines.append(f"burst_rate {b['rate']:.6f}")
        for q in b["queue"]:
            if q["rate"] is not None:
                lines.append(f"burst_rate_queue {q['lo']} {q['hi']} {q['rate']:.6f}")
        lines.append(hist_line("burst_length", sorted(Counter(b["lengths"]).items())))
        lines.append(hist_line("burst_gap", life_pairs(b["gaps"])))
        lines.append(hist_line("burst_size_first", sorted(Counter(b["first"]).items())))
        lines.append(hist_line("burst_size_later", sorted(Counter(b["later"]).items())))
        for q, v in zip(b["queue"], b["first_by_queue"]):
            if v:
                lines.append(hist_line(f"burst_size_first_queue {q['lo']} {q['hi']}", sorted(Counter(v).items())))
    for _, slo, shi, lo, hi, v in c["seg_cells"]:
        mv = [x for k, x in v if k == "move"]
        cn = [x for k, x in v if k == "cancel"]
        if mv or cn:
            lines.append(f"segment_move_prob {slo} {shi} {lo} {hi} {len(mv) / (len(mv) + len(cn)):.6f}")
            if mv:
                lines.append(hist_line(f"segment_life move {slo} {shi} {lo} {hi}", life_pairs(mv)))
            if cn:
                lines.append(hist_line(f"segment_life cancel {slo} {shi} {lo} {hi}", life_pairs(cn)))
    for _, slo, shi, lo, hi, v in c["move_cells"]:
        if v:
            lines.append(hist_line(f"move_place {slo} {shi} {lo} {hi}", sorted(Counter(v).items())))
    for x in c["react"]:
        lines.append(f"react {x['side']} {x['dlo']} {x['dhi']} {x['wlo']:g} {x['whi']:g} {x['move']['extra_rate']:.6g} {x['cancel']['extra_rate']:.6g}")
    for side in ("toward", "away"):
        if c["react_place"][side]:
            lines.append(hist_line(f"react_place {side}", [(d, f"{v:.4f}") for d, v in c["react_place"][side]]))
    return "\n".join(lines) + "\n"


def bucket_shares(values, edges):
    n = len(values)
    out = []
    for lo, hi in edges:
        k = sum(1 for x in values if x is not None and lo <= x <= hi)
        out.append(k / n if n else None)
    return out


def print_clean(ticker, r, raw, c):
    """Stage 1 and 2 report of one stock. Returns False if the flow budget does not add up."""
    bd = c["budget"]
    sec = bd["seconds"]
    print(f"  {ticker}: pairing window {c['window'] * 1000:g} ms (v7 windows from the first in which the random baseline explains at most"
          f" {PAIR_FALSE_MAX:.0%} of the matches, in both groups of cancels)")
    print(f"    raw new orders/s   {bd['raw_new'] / sec:8.3f} = genuine new {bd['genuine'] / sec:8.3f} + moves {bd['moves'] / sec:8.3f}"
          f"   ({bd['raw_new']} = {bd['genuine']} + {bd['moves']})")
    print(f"    raw full deletes/s {bd['raw_delete'] / sec:8.3f} = final cancels {bd['final'] / sec:6.3f} + moves {bd['moves'] / sec:8.3f}"
          f"   ({bd['raw_delete']} = {bd['final']} + {bd['moves']})")
    print(f"    every message in one category: {bd['messages']} = genuine {bd['genuine']} + 2 x moves {bd['moves']} + final cancels {bd['final']}"
          f" + partial cancels {bd['partial']} + executions (4, 5) {bd['execution']} + other {bd['other']}")
    print(f"    budget {'adds up exactly' if bd['ok'] else 'DOES NOT ADD UP'}")
    if not bd["ok"]:
        return False
    dl = c["delays"]
    print(f"    {bd['moves']} replace pairs: {pc(share(bd['moves'], bd['raw_new']))} of raw new orders, {pc(share(bd['moves'], bd['raw_delete']))} of raw full deletes;"
          f" delay median {secs(rank(sorted(dl), 0.5))}, p90 {secs(rank(sorted(dl), 0.9))}")
    print("      delay: " + "; ".join(f"{nm} {pc(share(sum(1 for x in dl if (x == 0 if hi == 0 else lo < x <= hi)), len(dl)))}" for nm, lo, hi in PAIR_DELAYS))
    dests = c["dests"]
    dn = [x for _, _, x, _ in dests]
    names = [nm for nm, _, _ in PLACE_BUCKETS]
    edges = [(lo, hi) for _, lo, hi in PLACE_BUCKETS]
    print(f"      where moved orders go (ticks from the own-side best at the add; {len(dests)} moves of orders known from their placement):"
          f" same price {pc(share(sum(1 for *_, s in dests if s), len(dests)))}; "
          + ", ".join(f"{nm} {pc(v)}" for nm, v in zip(names, bucket_shares(dn, edges))) + f", own side empty {pc(share(dn.count(None), len(dn)))}")
    for nm, lo, hi in PLACE_BUCKETS[1:]:
        sub = [(x, s) for d, _, x, s in dests if lo <= d <= hi]
        if sub:
            print(f"        from {nm:10s} n={len(sub):6d}: same price {pc(share(sum(1 for _, s in sub if s), len(sub)))}; "
                  + ", ".join(f"{n2} {pc(v)}" for n2, v in zip(names, bucket_shares([x for x, _ in sub], edges))))
    nm_ = c["nmoves"]
    once = sum(1 for k in nm_ if k >= 1)
    print(f"      moves per order (genuine orders and orders resting at the start): {len(nm_)} orders, {once} moved at least once, "
          f"{sum(1 for k in nm_ if k >= 2)} more than once ({pc(share(sum(1 for k in nm_ if k >= 2), once))} of those that moved), longest {max(nm_)} moves; "
          + ", ".join(f"{lo}" + ("+" if hi is None else "" if lo == hi else f"-{hi}") + f": {sum(1 for k in nm_ if k >= lo and (hi is None or k <= hi))}"
                      for lo, hi in CHAIN_BUCKETS))
    wide_moves = c["adds"][(SPREAD_STATES[1][0], "move")]
    wide_all = wide_moves + c["adds"][(SPREAD_STATES[1][0], "genuine")]
    print(f"      after the warm-up, {pc(share(wide_moves, wide_all))} of the raw new orders that arrive while the spread is 2+ ticks are moves"
          f" (the add of a move sees the book after its delete)")
    return True


def print_old_new(ticker, r, raw, c):
    print(f"  {ticker}: v6 (all messages) vs v8 (cleaned stream)")
    win = r["window_seconds"]
    old_sp = {x["name"]: x for x in raw["flow"]["spread"]}
    new_sp = {x["name"]: x for x in c["flow"]["spread"]}
    rows = [("new orders per s (hour)", f"{r['events']['new_limit']['count'] / win:.3f}", f"{c['budget']['genuine'] / win:.3f}")]
    for name, _, _ in SPREAD_STATES:
        rows.append((f"new orders per s, {name}", fmt_num(old_sp[name]["rate"], 3), fmt_num(new_sp[name]["rate"], 3)))
    op = r["placement"]
    pcnt = c["place_counts"]
    known = sum(pcnt.values())
    rows.append(("placement improve / join / behind", f"{pc(op['share_improve'])} / {pc(op['share_join'])} / {pc(op['share_behind'])}",
                 f"{pc(share(sum(v for d, v in pcnt.items() if d < 0), known))} / {pc(share(pcnt[0], known))} / {pc(share(sum(v for d, v in pcnt.items() if d > 0), known))}"))
    def wide_share(fl):
        w = fl["wide"]
        return pc(share(w["emptied"]["orders"], w["emptied"]["orders"] + w["other"]["orders"]))

    rows.append(("wide spread: share on the emptied side", wide_share(raw["flow"]), wide_share(c["flow"])))
    so = sorted(raw["new_sizes"])
    sn = sorted(c["new_sizes"])
    rows.append(("new size mean / median", f"{sum(so) / len(so):.0f} / {rank(so, 0.5)}", f"{sum(sn) / len(sn):.0f} / {rank(sn, 0.5)}"))
    lv = sorted(raw["lives"])
    fc = sorted(x for _, _, k, x in c["segments"] if k == "cancel")
    mv = sorted(x for _, _, k, x in c["segments"] if k == "move")
    rows.append(("cancels per s (v6: types 2+3; v8: final + partial)",f"{r['events']['cancel']['count'] / win:.3f}", f"{(c['budget']['final'] + c['budget']['partial']) / win:.3f}"))
    rows.append(("time to cancel median (v6: order life)", secs(rank(lv, 0.5)), secs(rank(fc, 0.5))))
    rows.append(("time to move median", "-", secs(rank(mv, 0.5))))
    ex = sum(1 for _, _, k, _ in c["segments"] if k == "exec")
    rows.append(("segments ending in move / final cancel / execution", "-", f"{len(mv)} / {len(fc)} / {ex}"))
    rows.append(("price moves in the hour (after warm-up)", str(raw["flow"]["moves"]["count"]), str(c["moves_count"])))
    wd = max(len(a) for a, _, _ in rows)
    print(f"    {'':{wd}s} {'v6':>22s} {'v8':>22s}")
    for a, b, d in rows:
        print(f"    {a:{wd}s} {b:>22s} {d:>22s}")
    print("    lifetimes (v6: cancelled orders by spread at arrival and placement) vs segments (v8: by spread and placement at segment start):")
    for sname, _, _, lo, hi, v in life_cells(raw):
        print(f"      v6 {sname:10s} {place_label(lo, hi):10s} n={len(v):6d}  life median {secs(rank(v, 0.5)):>9s}")
    for sname, _, _, lo, hi, v in c["seg_cells"]:
        m = sorted(x for k, x in v if k == "move")
        n = sorted(x for k, x in v if k == "cancel")
        print(f"      v8 {sname:10s} {place_label(lo, hi):10s} n={len(v):6d}  P(move) {pc(share(len(m), len(v)))}  time to move median {secs(rank(m, 0.5)):>9s}"
              f"  time to cancel median {secs(rank(n, 0.5)):>9s}")
    print("    where moves go (v8), by spread and distance from the own best at the move: top placements after the move")
    for sname, _, _, lo, hi, v in c["move_cells"]:
        cnt = Counter(v)
        print(f"      {sname:10s} from {place_label(lo, hi):10s} n={len(v):6d}: " + ", ".join(f"{d:+d}: {pc(k / len(v))}" for d, k in cnt.most_common(4)))
    print("    extra reaction within 1 s after a mid move (P over the three windows 0-10 ms, 10-100 ms, 100 ms-1 s; v6: all full deletes counted as cancels):")
    print(f"      {'side':6s} {'dist':>5s} {'v6 P(extra cancel)':>19s} {'v8 P(extra move)':>17s} {'v8 P(extra final cancel)':>25s}")
    for side in ("toward", "away"):
        for dlo, dhi in MOVE_DIST:
            o = [x for x in raw["follow"] if x["side"] == side and x["dlo"] == dlo]
            n = [x for x in c["react"] if x["side"] == side and x["dlo"] == dlo]
            po = 1 - math.exp(-sum(x["extra_rate"] * (x["whi"] - x["wlo"]) for x in o))
            pm = 1 - math.exp(-sum(x["move"]["extra_rate"] * (x["whi"] - x["wlo"]) for x in n))
            pcn = 1 - math.exp(-sum(x["cancel"]["extra_rate"] * (x["whi"] - x["wlo"]) for x in n))
            dist = f"{dlo}+" if dhi >= 1000000 else (str(dlo) if dlo == dhi else f"{dlo}-{dhi}")
            print(f"      {side:6s} {dist:>5s} {pc(po):>19s} {pc(pm):>17s} {pc(pcn):>25s}")
    for side in ("toward", "away"):
        pl = c["react_place"][side]
        tot = sum(v for _, v in pl)
        print(f"    where post-move extra moves go, {side}: " + (", ".join(f"{d:+d}: {pc(v / tot)}" for d, v in sorted(pl, key=lambda kv: -kv[1])[:5]) if tot else "-"))
    print("    kept from v6: aggressive orders as sliced parent orders (burst lines); from v7: first-piece size by queue")


def fmt_num(v, nd=2):
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:,.{nd}f}"
    return f"{v:,}"


def pc(v):
    return "-" if v is None else f"{100 * v:.1f}%"


def secs(v):
    if v is None:
        return "-"
    return f"{v * 1000:.1f} ms" if v < 1 else f"{v:.1f} s"


def top_exact(h):
    return ", ".join(f"{e['size']} ({pc(e['share'])})" for e in h["exact"][:3]) or "-"


def main():
    files = sorted(p for p in LOBSTER.glob("*_message_50.csv") if NAME.match(p.name))
    if not files:
        print(f"No *_message_50.csv found in {LOBSTER}")
        sys.exit(1)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    res = []
    by_place = []
    flows = []
    cleaned = []
    for path in files:
        print(f"{path.name} ...", flush=True)
        raw, r = calibrate(path)
        m = NAME.match(path.name)
        c = clean(path, int(m.group(3)) / 1000, int(m.group(4)) / 1000, pair_window(r["replacement"]))
        cleaned.append((r["ticker"], r, raw, c))
        by_place.append((r["ticker"], place_lives(raw), life_cells(raw)))
        flows.append((r["ticker"], raw["flow"], raw["follow"]))
        out = OUT_DIR / f"{r['ticker']}.json"
        out.write_text(json.dumps(r, indent=1))
        print(f"  wrote {out.relative_to(ROOT)}")
        par = OUT_DIR / f"{r['ticker']}.params"
        par.write_text(params_text(r, raw))
        print(f"  wrote {par.relative_to(ROOT)} (main simulator version, v6)")
        par = OUT_DIR / f"{r['ticker']}_v7.params"
        par.write_text(params_text(r, raw, v7=True))
        print(f"  wrote {par.relative_to(ROOT)} (v7)")
        par = OUT_DIR / f"{r['ticker']}_v8.params"
        par.write_text(params_text_v8(r, raw, c))
        print(f"  wrote {par.relative_to(ROOT)} (v8)")
        res.append(r)
    print()
    print("Stage 1 (v8): replace pairs. A full delete followed by a new order on the same side with the same size within the pairing window"
          " is one move of one order:")
    for ticker, r, raw, c in cleaned:
        if not print_clean(ticker, r, raw, c):
            print("Stopped: the flow budget does not add up.")
            sys.exit(1)
    print()
    print("Stage 2 (v8): recalibrated on the cleaned stream (written to the _v8.params files):")
    for ticker, r, raw, c in cleaned:
        print_old_new(ticker, r, raw, c)
    print()

    rows = []

    def add(label, f):
        rows.append([label] + [f(r) for r in res])

    add("Ticker", lambda r: r["ticker"])
    add("Mean mid price ($)", lambda r: fmt_num(r["mean_mid_dollars"]))
    add("Events", lambda r: fmt_num(r["events"]["total"]))
    add("Events per second", lambda r: fmt_num(r["events"]["per_second"], 1))
    add("New limit share", lambda r: pc(r["events"]["new_limit"]["share"]))
    add("Cancel share (2+3)", lambda r: pc(r["events"]["cancel"]["share"]))
    add("Visible execution share", lambda r: pc(r["events"]["visible_execution"]["share"]))
    add("Hidden executions", lambda r: fmt_num(r["events"]["hidden_execution"]["count"]))
    add("Placement: improve best", lambda r: pc(r["placement"]["share_improve"]))
    add("Placement: join best (0)", lambda r: pc(r["placement"]["share_join"]))
    add("Placement: behind best", lambda r: pc(r["placement"]["share_behind"]))
    add("Placement: 1-5 ticks behind", lambda r: pc(sum(r["placement"]["histogram"]["shares"][-PLACE_MIN + 1:-PLACE_MIN + 6])))
    add("Placement: >50 ticks behind", lambda r: pc(share(r["placement"]["histogram"]["above_max"], sum(r["placement"]["histogram"]["counts"]) + r["placement"]["histogram"]["above_max"] + r["placement"]["histogram"]["below_min"])))
    add("Placement: crosses opposite", lambda r: pc(r["placement"]["share_cross_opposite"]))
    add("New size median / p90", lambda r: f"{r['sizes']['new_limit']['median']} / {r['sizes']['new_limit']['p90']}")
    add("New size top exact", lambda r: top_exact(r["sizes"]["new_limit"]))
    add("Exec size median / p90", lambda r: f"{r['sizes']['visible_execution']['median']} / {r['sizes']['visible_execution']['p90']}")
    add("Exec size top exact", lambda r: top_exact(r["sizes"]["visible_execution"]))
    add("Aggressor size median / p90", lambda r: f"{r['sizes']['aggressor_estimate']['median']} / {r['sizes']['aggressor_estimate']['p90']}")
    add("Cancel lifetime median", lambda r: secs(r["cancel_lifetime"]["median_s"]))
    add("Cancel lifetime p90", lambda r: secs(r["cancel_lifetime"]["p90_s"]))
    add("Cancelled under 100 ms", lambda r: pc(sum(b["share"] for b in r["cancel_lifetime"]["histogram"] if b["hi_s"] is not None and b["hi_s"] <= 0.1 + 1e-12)))
    add("Fate: cancelled", lambda r: pc(r["fates"]["share_cancelled"]))
    add("Fate: executed", lambda r: pc(r["fates"]["share_executed"]))
    add("Fate: resting at end", lambda r: pc(r["fates"]["share_resting_at_end"]))
    add("Spread 1 tick (time)", lambda r: pc(r["targets"]["spread"]["share_1"]))
    add("Spread 2 ticks", lambda r: pc(r["targets"]["spread"]["share_2"]))
    add("Spread 3+ ticks", lambda r: pc(r["targets"]["spread"]["share_3plus"]))
    add("Spread mean (ticks)", lambda r: fmt_num(r["targets"]["spread"]["mean_ticks"]))
    add("Mid change std 1 s (ticks)", lambda r: fmt_num(r["targets"]["mid_change"]["1s"]["std_ticks"]))
    add("Mid change std 10 s (ticks)", lambda r: fmt_num(r["targets"]["mid_change"]["10s"]["std_ticks"]))
    add("Mid unchanged over 1 s", lambda r: pc(r["targets"]["mid_change"]["1s"]["share_unchanged"]))
    for side in ("bid", "ask"):
        add(f"Best {side} orders median / p90", lambda r, s=side: f"{r['targets']['best_depth'][s + '_orders']['median']} / {r['targets']['best_depth'][s + '_orders']['p90']}")
        add(f"Best {side} qty median / p90", lambda r, s=side: f"{fmt_num(r['targets']['best_depth'][s + '_qty']['median'])} / {fmt_num(r['targets']['best_depth'][s + '_qty']['p90'])}")
    add("Queue at traded price med / p90", lambda r: f"{r['targets']['queue_at_trade']['median']} / {r['targets']['queue_at_trade']['p90']}")
    add("Unknown-order events (all)", lambda r: fmt_num(sum(r["events"]["unknown_order_events"].values())))
    add("  of which after 60 s", lambda r: fmt_num(sum(r["events"]["unknown_order_events_after_warmup"].values())))

    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    for i, row in enumerate(rows):
        print("  ".join(c.ljust(widths[j]) if j == 0 else c.rjust(widths[j]) for j, c in enumerate(row)))
        if i == 0:
            print("  ".join("-" * w for w in widths))
    print()
    print("Cancel lifetime by placement at entry (cancelled orders only; written to the .params files):")
    for ticker, buckets, _ in by_place:
        print(f"  {ticker}: " + "; ".join(f"{name} n={len(v)} median {secs(rank(v, 0.5))} mean {secs(sum(v) / len(v)) if v else '-'}" for name, _, _, v in buckets))
    print()
    print(f"Cancel lifetime by spread at arrival and placement (cells with fewer than {MIN_LIFE_CELL} orders merged; written to the .params files):")
    for ticker, _, cells in by_place:
        print(f"  {ticker}:")
        for sname, _, _, lo, hi, v in cells:
            print(f"    {sname:10s} {place_label(lo, hi):10s} n={len(v):6d}  median {secs(rank(v, 0.5)):>9s}  mean {secs(sum(v) / len(v)) if v else '-':>9s}")
    print()
    print(f"State-dependent order flow after the {WARMUP:.0f} s warm-up (written to the .params files):")
    for ticker, fl, _ in flows:
        print(f"  {ticker}: new limit orders per second of time in each spread state")
        for x in fl["spread"]:
            print(f"    {x['name']:10s} time {x['seconds']:8.1f} s  orders {x['new']:7d}  rate {fmt_num(x['rate'])}/s;"
                  f" without orders sharing a timestamp with an execution: {x['new_no_exec']:7d}, rate {fmt_num(x['rate_no_exec'])}/s")
        print(f"  {ticker}: aggressive orders per second per side, by quantity resting at the best price they hit")
        for q in fl["queue"]:
            label = f"{q['lo']}+" if q["hi"] >= 2000000000 else f"{q['lo']}-{q['hi']}"
            print(f"    {label:10s} side-time {q['seconds']:7.1f} s  orders {q['count']:5d}  rate {fmt_num(q['rate'], 4)}/s"
                  f"  size median {rank(q['sizes'], 0.5)}  mean {fmt_num(sum(q['sizes']) / len(q['sizes']) if q['sizes'] else None, 0)}")
    print()
    print("New orders during a wide spread, by side relative to the side whose best level just emptied (written to the .params files):")
    for ticker, fl, _ in flows:
        w = fl["wide"]
        total = w["emptied"]["orders"] + w["other"]["orders"]
        parts = []
        for k in ("emptied", "other"):
            pl = dict(w[k]["placement"])
            n = sum(pl.values())
            top = ", ".join(f"{d:+d}: {pc(c / n)}" for d, c in sorted(pl.items(), key=lambda kv: -kv[1])[:4]) if n else "-"
            parts.append(f"{k} side {w[k]['orders']} ({pc(share(w[k]['orders'], total))}), top placements {top}")
        print(f"  {ticker}: " + "; ".join(parts))
        g = fl["gaps"]
        print(f"    gaps where the price kept the move: opened by execution {pc(g['execution']['share_kept'])} of {g['execution']['episodes']},"
              f" opened by cancel {pc(g['cancel']['share_kept'])} of {g['cancel']['episodes']}")
    print()
    print(f"Extra cancellation after a mid-price move at a 1-tick spread (baseline: the same distance, at moments with no move for {QUIET:g} s;"
          " written to the .params files):")
    for ticker, fl, follow in flows:
        mv = fl["moves"]
        print(f"  {ticker}: {mv['count']} moves, {pc(mv['share_reversed'])} reverse the previous move")
        print(f"    {'side':6s} {'dist':>5s} {'window':>11s} {'orders':>7s} {'cancels':>7s} {'rate/s':>8s} {'base/s':>8s} {'x base':>7s} {'P(extra)':>8s}")
        for c in follow:
            dist = f"{c['dlo']}+" if c["dhi"] >= 1000000 else (str(c["dlo"]) if c["dlo"] == c["dhi"] else f"{c['dlo']}-{c['dhi']}")
            win = f"{c['wlo'] * 1000:g}-{c['whi'] * 1000:g} ms"
            ratio = f"{c['rate'] / c['base_rate']:.1f}" if c["rate"] is not None and c["base_rate"] else "-"
            print(f"    {c['side']:6s} {dist:>5s} {win:>11s} {c['orders']:7d} {c['cancels']:7d} {fmt_num(c['rate'], 3):>8s} {fmt_num(c['base_rate'], 3):>8s} {ratio:>7s} {pc(c['p_extra']):>8s}")
    print()
    print("Effect of ignoring the first 60 s (all events -> after warm-up):")
    for r in res:
        changed = []
        for k, v in r["warmup_effect"].items():
            x, y = v["all_events"], v["after_warmup"]
            if x != y:
                changed.append(f"{k} {fmt_num(x, 4)} -> {fmt_num(y, 4)}")
        print(f"  {r['ticker']}: " + ("; ".join(changed) if changed else "no change"))
    print()
    print("Move of the mid against the resting order after each visible execution, ticks, weighted by executed quantity"
          f" (+ = resting order lost; +- = jackknife s.e. over {ADVERSE_BLOCK:g} s blocks):")
    for r in res:
        a = r["adverse_move"]
        print(f"  {r['ticker']}: aggressor size median {a['aggressor_median']}, {a['dropped_one_side_empty']} executions dropped (one side empty)")
        print(f"    {'group':22s} {'execs':>6s} " + " ".join(f"{str(h) + ' s':>14s}" for h in a["horizons_s"]))
        for key, name in (("all", "all"), ("big", f"aggressor > {a['aggressor_median']}"), ("small", f"aggressor <= {a['aggressor_median']}")):
            g = a[key]
            print(f"    {name:22s} {g['executions']:6d} " + " ".join(f"{fmt_num(m, 3)} +- {fmt_num(e, 3)}".rjust(14) for m, e in zip(g["mean_ticks"], g["block_se_ticks"])))
        j = a["all"]["jump"]
        print(f"    move from {a['jump_s'][0]} s to {a['jump_s'][1]} s, by the events that caused it: "
              + "; ".join(f"{nm} {fmt_num(m, 3)}" for nm, m in zip(j["parts"], j["mean_ticks"])))
        c = r["aggressor_clustering"]
        print(f"    next aggressive order on the same side: {pc(c['p_same'])} overall; by time since the previous one: "
              + "; ".join(f"{g['name']} {pc(g['p_same'])} of {g['pairs']}" for g in c["by_gap"]))
        print(f"    bursts (same side, each < {BURST_GAP * 1000:g} ms after the previous): {c['bursts']['count']}, mean length {fmt_num(c['bursts']['mean_len'])},"
              f" longest {c['bursts']['max_len']}")
    print()
    print(f"Bursts as parent orders, by the gap that ends a burst ({BURST_GAP * 1000:g} ms is written to the .params files):")
    for r in res:
        bs = [r["bursts"][f"{g:g}"] for g in BURST_SENSITIVITY]
        print(f"  {r['ticker']}:")
        print(f"    {'gap':>34s} " + " ".join(f"{g * 1000:>10g} ms" for g in BURST_SENSITIVITY))
        rows = [("bursts", lambda b: str(b["bursts"])),
                ("burst starts per second", lambda b: f"{b['rate']:.4f}")]
        rows += [(f"  per s of side-time, queue {q['lo']}" + ("+" if q["hi"] >= QUEUE_BUCKETS[-1][1] else f"-{q['hi']}"), lambda b, i=i: fmt_num(b["queue"][i]["rate"], 4))
                 for i, q in enumerate(bs[0]["queue"])]
        rows += [("length mean / median / p90 / max", lambda b: f"{b['length']['mean']:.2f}/{b['length']['median']}/{b['length']['p90']}/{b['length']['max']}")]
        rows += [(f"  length {lo}" + ("+" if hi is None else "" if lo == hi else f"-{hi}"), lambda b, i=i: pc(b["length"]["buckets"][i]["share_bursts"]))
                 for i, (lo, hi) in enumerate(BURST_BUCKETS)]
        rows += [("gap within burst median / p90", lambda b: f"{secs(b['gaps']['median_s'])}/{secs(b['gaps']['p90_s'])}"),
                 ("first piece size mean / median / p90", lambda b: f"{b['size_first']['mean']:.0f}/{b['size_first']['median']}/{b['size_first']['p90']}"),
                 ("later piece size mean / median / p90", lambda b: f"{b['size_later']['mean']:.0f}/{b['size_later']['median']}/{b['size_later']['p90']}"),
                 ("first vs later size KS distance", lambda b: fmt_num(b["size_ks"], 3)),
                 ("aggressive orders/s implied", lambda b: f"{b['implied_aggressive_rate']:.4f}"),
                 ("aggressive orders/s measured", lambda b: f"{b['measured_aggressive_rate']:.4f}")]
        for name, f in rows:
            print(f"    {name:34s} " + " ".join(f"{f(b):>13s}" for b in bs))
        b = r["bursts"][f"{BURST_GAP:g}"]
        print(f"    first piece size by queue at the opposite best ({BURST_GAP * 1000:g} ms; written to the _v7.params files): "
              + "; ".join(f"{q['lo']}" + ("+" if q["hi"] >= QUEUE_BUCKETS[-1][1] else f"-{q['hi']}") + f" n={z['count']} mean {fmt_num(z['mean'], 0)} median {z['median']}"
                          for q, z in zip(b["queue"], b["size_first_by_queue"])))
    print()
    print(f"Re-placement of cancelled orders, inferred: a full cancel 0-{REPLACE_NEAR} ticks behind the best, then the first new order on the same side"
          f" with the same size (baseline: the same after {REPLACE_BASELINE} random moments per cancel; written to the _v7.params files):")
    for r in res:
        rp = r["replacement"]
        print(f"  {r['ticker']}:")
        for g in rp["groups"]:
            label = f"within {REPLACE_AFTER_MOVE:g} s after a price move" if g["name"] == "after_move" else "other cancels"
            print(f"    {label}: {g['cancels']} cancels, excess probability {pc(g['excess_total'])} in total")
            for w in g["windows"]:
                print(f"      {secs(w['lo']) if w['lo'] else '0':>8s} - {secs(w['hi']):>8s}: cancels {pc(w['p_cancel']):>6s}  baseline {pc(w['p_baseline']):>6s}"
                      f"  excess {pc(w['excess']):>6s} (s.e. {pc(w['se'])})")
            top = sorted(g["placement_share"].items(), key=lambda kv: -kv[1])[:6]
            print("      placement of re-placed orders (ticks behind the best, negative = improves): " + ", ".join(f"{d}: {pc(v)}" for d, v in top))


if __name__ == "__main__":
    main()
