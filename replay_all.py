#!/usr/bin/env python3
import bisect
import csv
import re
import sys
from collections import Counter
from pathlib import Path

import check_real
import convert_lobster

ROOT = Path(__file__).resolve().parent
LOBSTER = ROOT / "data" / "lobster"
OUT_DIR = ROOT / "data"
NAME = re.compile(r"^([A-Za-z0-9.]+)_(\d{4}-\d{2}-\d{2})_(\d+)_(\d+)_message_(\d+)\.csv$")
THRESHOLD = 95.0


def check_prices(path):
    low = high = None
    outside = Counter()
    with open(path, newline="") as f:
        for row in csv.reader(f):
            if not row or int(row[1]) == 7:
                continue
            ticks = int(row[4]) / 100
            low = ticks if low is None else min(low, ticks)
            high = ticks if high is None else max(high, ticks)
            if ticks < 1 or ticks > convert_lobster.MAX_TICKS:
                outside[f"type {row[1]}"] += 1
    return low, high, outside


def queue_stats(path):
    levels = {}
    known = set()
    executions = oldest = 0
    depth = []
    with open(path, newline="") as f:
        for row in csv.reader(f):
            etype, oid, size, price, direction = (int(x) for x in row[1:6])
            if etype == 1:
                levels.setdefault((direction, price), {})[oid] = size
                known.add(oid)
                continue
            if etype not in (2, 3, 4) or oid not in known:
                continue
            level = levels.get((direction, price), {})
            if oid not in level:
                continue
            if etype == 4:
                executions += 1
                depth.append(len(level))
                if next(iter(level)) == oid:
                    oldest += 1
            level[oid] = 0 if etype == 3 else level[oid] - size
            if level[oid] <= 0:
                del level[oid]
    depth.sort()
    median = depth[len(depth) // 2] if depth else 0
    p90 = depth[int(len(depth) * 0.9)] if depth else 0
    return executions, oldest, median, p90


def hindsight_cancels(src, dst):
    with open(src, newline="") as f:
        rows = [row for row in csv.reader(f) if row]
    last = {}
    for i, row in enumerate(rows):
        last[int(row[2])] = i
    live = {}
    orphans = {1: {}, -1: {}}
    prices = {1: [], -1: []}
    added = 0

    def drop(direction, price, oid):
        del orphans[direction][price][oid]
        if not orphans[direction][price]:
            del orphans[direction][price]
            prices[direction].pop(bisect.bisect_left(prices[direction], price))

    with open(dst, "w", newline="") as g:
        w = csv.writer(g)
        for i, row in enumerate(rows):
            etype, oid, size, price, direction = (int(x) for x in row[1:6])
            if etype == 4 and oid in live:
                side = prices[direction]
                if direction == 1:
                    ahead = side[bisect.bisect_right(side, price):]
                else:
                    ahead = side[:bisect.bisect_left(side, price)]
                if price in orphans[direction]:
                    ahead = ahead + [price]
                for p in ahead:
                    for o, (remaining, arrival) in list(orphans[direction][p].items()):
                        if p != price or arrival < live[oid][2]:
                            w.writerow([row[0], 3, o, remaining, p, direction])
                            added += 1
                            drop(direction, p, o)
                            del live[o]
            w.writerow(row)
            if etype == 1:
                live[oid] = [size, price, i]
            elif etype in (2, 3, 4) and oid in live:
                live[oid][0] = 0 if etype == 3 else live[oid][0] - size
                if live[oid][0] <= 0:
                    del live[oid]
            if oid in live and last[oid] == i:
                p = live[oid][1]
                if p not in orphans[direction]:
                    orphans[direction][p] = {}
                    bisect.insort(prices[direction], p)
                orphans[direction][p][oid] = (live[oid][0], live[oid][2])
    return added


def num(n):
    return f"{n:,}"


def pct(n, d):
    return f"{100.0 * n / d:.1f}%" if d else "-"


def main():
    files = sorted(LOBSTER.glob("*_message_*.csv"))
    if not files:
        print(f"No *_message_*.csv found in {LOBSTER}")
        sys.exit(1)

    runs = []
    print("Price check (engine accepts 1 to 1,000,000 ticks):")
    for path in files:
        m = NAME.match(path.name)
        if not m:
            print(f"  {path.name}: file name not in LOBSTER format, skipped")
            continue
        ticker, date, start, end, levels = m.group(1), m.group(2), int(m.group(3)), int(m.group(4)), int(m.group(5))
        low, high, outside = check_prices(path)
        if outside:
            detail = ", ".join(f"{k}: {v}" for k, v in sorted(outside.items()))
            print(f"  {ticker}: {sum(outside.values())} rows outside the range ({detail}); these rows are skipped")
        else:
            print(f"  {ticker}: ok, {convert_lobster.fmt(int(low))} to {convert_lobster.fmt(int(high))}")
        prefix = OUT_DIR / f"replay_{ticker}_{date}_{levels}"
        print(f"  {ticker}: converting and replaying ...", flush=True)
        conv = convert_lobster.convert(path, prefix)
        chk = check_real.check(prefix)
        if "error" in chk:
            print(f"  {ticker}: {chk['error']}")
            continue
        corrected_src = OUT_DIR / f"corrected_{path.name}"
        added = hindsight_cancels(path, corrected_src)
        corrected_prefix = OUT_DIR / f"replay_{ticker}_{date}_{levels}_corrected"
        convert_lobster.convert(corrected_src, corrected_prefix)
        fixed = check_real.check(corrected_prefix)
        if "error" in fixed:
            print(f"  {ticker}: {fixed['error']}")
            continue
        runs.append({
            "queue": queue_stats(path),
            "queue_fixed": queue_stats(corrected_src),
            "added": added,
            "fixed_exact": len(fixed["by_class"][check_real.EXACT]),
            "fixed_total": fixed["total"],
            "ticker": ticker,
            "levels": levels,
            "hours": (end - start) / 3600000,
            "start": start,
            "end": end,
            "low": low,
            "high": high,
            "outside": sum(outside.values()),
            "conv": conv,
            "chk": chk,
        })
    print()

    reasons = sorted({k for r in runs for k in r["conv"]["skipped"]})
    rows = []

    def add(label, f):
        rows.append([label] + [f(r) for r in runs])

    def clock(ms):
        return f"{ms // 3600000}:{ms // 60000 % 60:02d}"

    add("Ticker", lambda r: r["ticker"])
    add("Levels", lambda r: str(r["levels"]))
    add("Hours covered", lambda r: f"{r['hours']:g} ({clock(r['start'])}-{clock(r['end'])})")
    add("Price range (dollars)", lambda r: f"{r['low'] / 100:.2f}-{r['high'] / 100:.2f}")
    add("Rows outside 1-1,000,000 ticks", lambda r: num(r["outside"]))
    add("Events", lambda r: num(r["conv"]["events"]))
    add("Events per hour", lambda r: num(round(r["conv"]["events"] / r["hours"])))
    add("Lines written", lambda r: num(r["conv"]["lines"]))
    add("Skipped events, total", lambda r: num(sum(r["conv"]["skipped"].values())))
    for k in reasons:
        add(f"  {k}", lambda r, k=k: num(r["conv"]["skipped"][k]))
    add("Expected trades (IOCs)", lambda r: num(r["chk"]["total"]))
    add("Exact", lambda r: f"{num(len(r['chk']['by_class'][check_real.EXACT]))} ({pct(len(r['chk']['by_class'][check_real.EXACT]), r['chk']['total'])})")
    for c in check_real.CLASSES[1:]:
        add(f"  {c}", lambda r, c=c: f"{num(len(r['chk']['by_class'][c]))} ({pct(len(r['chk']['by_class'][c]), r['chk']['total'])})")
    add("Exact without the 10-level cause", lambda r: f"{num(r['fixed_exact'])} ({pct(r['fixed_exact'], r['fixed_total'])})")
    add("  hindsight cancels added", lambda r: num(r["added"]))
    add("Real executions on the oldest order", lambda r: pct(r["queue"][1], r["queue"][0]))
    add("  after hindsight cancels", lambda r: pct(r["queue_fixed"][1], r["queue_fixed"][0]))
    add("Orders queued at traded price, median/p90", lambda r: f"{r['queue'][2]} / {r['queue'][3]}")
    add("  after hindsight cancels", lambda r: f"{r['queue_fixed'][2]} / {r['queue_fixed'][3]}")
    add("Engine trades", lambda r: num(r["chk"]["engine_trades"]))
    add("  against an order already used up", lambda r: num(r["chk"]["stale_trades"]))
    add("  without an IOC", lambda r: num(r["chk"]["no_ioc_trades"]))
    add("Cancel share of lines", lambda r: pct(r["conv"]["written"]["CANCEL"] + r["conv"]["written"]["CANCEL (partial cancel to 0)"], r["conv"]["lines"]))
    add("Max resting orders", lambda r: num(r["conv"]["max_resting"]))
    add("Max price levels in use", lambda r: num(r["conv"]["max_levels"]))
    add("Widest bid-ask (ticks)", lambda r: "-" if r["conv"]["max_spread"] is None else num(r["conv"]["max_spread"]))

    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    for n, row in enumerate(rows):
        print("  ".join([row[0].ljust(widths[0])] + [cell.rjust(w) for cell, w in zip(row[1:], widths[1:])]))
        if n == 0:
            print("  ".join("-" * w for w in widths))

    print()
    print("Max resting orders, price levels and bid-ask follow the real events as converted (orders placed before the file starts are not known).")
    for r in runs:
        at = r["conv"]["max_spread_at"]
        if at:
            t, bid, ask = at
            print(f"  {r['ticker']} widest bid-ask: {convert_lobster.fmt(bid)} / {convert_lobster.fmt(ask)} at {float(t):.3f} s after midnight")
    print("Real executions on the oldest order and orders queued use the message file only, no engine: an execution counts as on the oldest")
    print("order when no live order at that price and side arrived earlier in the file.")
    print("Hindsight cancels: just before each real execution, every live order on that side that is never seen again in the file and is")
    print("ahead of the executed order (better price, or same price and earlier) is cancelled. In a 10-level file such an order was")
    print("cancelled out of view; the corrected replay shows the exact share without that cause.")

    for r in runs:
        exact = len(r["chk"]["by_class"][check_real.EXACT])
        share = 100.0 * exact / r["chk"]["total"] if r["chk"]["total"] else 100.0
        if share >= THRESHOLD:
            continue
        print()
        print(f"=== {r['ticker']} ({r['levels']} levels): {share:.1f}% exact, below {THRESHOLD:g}% ===")
        for line in check_real.examples(r["chk"]):
            print(line)


if __name__ == "__main__":
    main()
