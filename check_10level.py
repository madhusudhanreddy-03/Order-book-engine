#!/usr/bin/env python3
import bisect
import csv
import sys
from collections import Counter
from pathlib import Path

import check_real
import convert_lobster
from replay_all import NAME, hindsight_cancels

ROOT = Path(__file__).resolve().parent
LOBSTER = ROOT / "data" / "lobster"
OUT_DIR = ROOT / "data" / "check_10level"
LEVELS = 10


def cut_levels(src, dst, levels=LEVELS):
    prices = {1: [], -1: []}
    count = {1: Counter(), -1: Counter()}
    known = {}
    kept = dropped = 0

    def rank(direction, price):
        side = prices[direction]
        if direction == 1:
            return len(side) - bisect.bisect_right(side, price) + 1
        return bisect.bisect_left(side, price) + 1

    with open(src, newline="") as f, open(dst, "w", newline="") as g:
        w = csv.writer(g)
        for row in csv.reader(f):
            if not row:
                continue
            etype, oid, size, price, direction = (int(x) for x in row[1:6])
            if etype == 7:
                w.writerow(row)
                kept += 1
                continue
            keep = rank(direction, price) <= levels
            if etype == 1:
                if count[direction][price] == 0:
                    bisect.insort(prices[direction], price)
                count[direction][price] += 1
                known[oid] = size
                keep = rank(direction, price) <= levels
            elif etype in (2, 3, 4) and oid in known:
                known[oid] = 0 if etype == 3 else known[oid] - size
                if known[oid] <= 0:
                    del known[oid]
                    count[direction][price] -= 1
                    if count[direction][price] == 0:
                        del count[direction][price]
                        prices[direction].pop(bisect.bisect_left(prices[direction], price))
            if keep:
                w.writerow(row)
                kept += 1
            else:
                dropped += 1
    return kept, dropped


def exact(src, prefix):
    convert_lobster.convert(src, prefix)
    r = check_real.check(prefix)
    if "error" in r:
        raise SystemExit(r["error"])
    return len(r["by_class"][check_real.EXACT]), r["total"]


def pct(n, d):
    return f"{100.0 * n / d:.1f}%" if d else "-"


def main():
    files = sorted(LOBSTER.glob("*_message_50.csv"))
    if not files:
        print(f"No *_message_50.csv found in {LOBSTER}")
        sys.exit(1)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for path in files:
        m = NAME.match(path.name)
        if not m:
            print(f"{path.name}: file name not in LOBSTER format, skipped")
            continue
        ticker = m.group(1)
        print(f"{ticker}: replaying 50 levels, cut to {LEVELS}, cut and corrected ...", flush=True)
        cut = OUT_DIR / path.name.replace("_message_50", f"_message_{LEVELS}")
        kept, dropped = cut_levels(path, cut)
        corrected = OUT_DIR / f"corrected_{cut.name}"
        added = hindsight_cancels(cut, corrected)
        e50 = exact(path, OUT_DIR / f"replay_{ticker}_50")
        e10 = exact(cut, OUT_DIR / f"replay_{ticker}_{LEVELS}")
        efix = exact(corrected, OUT_DIR / f"replay_{ticker}_{LEVELS}_corrected")
        rows.append([
            ticker,
            pct(dropped, kept + dropped),
            f"{pct(*e50)} of {e50[1]:,}",
            f"{pct(*e10)} of {e10[1]:,}",
            f"{added:,}",
            f"{pct(*efix)} of {efix[1]:,}",
        ])
    print()
    head = ["Ticker", "Events dropped", "Exact, 50 levels", f"Exact, cut to {LEVELS}", "Hindsight cancels", f"Exact, cut to {LEVELS} and corrected"]
    table = [head] + rows
    widths = [max(len(r[i]) for r in table) for i in range(len(head))]
    for n, r in enumerate(table):
        print("  ".join([r[0].ljust(widths[0])] + [c.rjust(w) for c, w in zip(r[1:], widths[1:])]))
        if n == 0:
            print("  ".join("-" * w for w in widths))
    print()
    print(f"Cut to {LEVELS}: an event is kept when its price is within the best {LEVELS} price levels on its side, counting levels from")
    print("the orders known in the file (after the event for a new order, before it for a cancel or execution). Halts are kept.")
    print("Corrected: the hindsight cancels of replay_all.py.")


if __name__ == "__main__":
    main()
