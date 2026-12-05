#!/usr/bin/env python3
import csv
import glob
import heapq
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_PREFIX = ROOT / "real"
MAX_TICKS = 1000000
SKIP_REASON = {5: "type 5 hidden execution", 6: "type 6 cross trade", 7: "type 7 halt"}


def default_message_file():
    files = sorted(glob.glob(str(ROOT / "data" / "lobster" / "*_message_50.csv")))
    if not files:
        print("No *_message_50.csv found in data/lobster")
        sys.exit(1)
    return Path(files[0])


def output_paths(prefix):
    prefix = Path(prefix)
    return prefix.parent / (prefix.name + ".txt"), prefix.parent / (prefix.name + "_expected.csv")


def fmt(ticks):
    return f"{ticks // 100}.{ticks % 100:02d}"


class BookShape:
    def __init__(self):
        self.levels = {1: Counter(), -1: Counter()}
        self.heaps = {1: [], -1: []}
        self.resting = 0
        self.max_resting = 0
        self.max_levels = 0
        self.max_spread = None
        self.max_spread_at = None

    def add(self, direction, ticks):
        lv = self.levels[direction]
        if lv[ticks] == 0:
            heapq.heappush(self.heaps[direction], -ticks if direction == 1 else ticks)
        lv[ticks] += 1
        self.resting += 1

    def remove(self, direction, ticks):
        lv = self.levels[direction]
        lv[ticks] -= 1
        if lv[ticks] == 0:
            del lv[ticks]
        self.resting -= 1

    def best(self, direction):
        lv = self.levels[direction]
        h = self.heaps[direction]
        while h:
            p = -h[0] if direction == 1 else h[0]
            if p in lv:
                return p
            heapq.heappop(h)
        return None

    def observe(self, time):
        self.max_resting = max(self.max_resting, self.resting)
        self.max_levels = max(self.max_levels, len(self.levels[1]) + len(self.levels[-1]))
        bid = self.best(1)
        ask = self.best(-1)
        if bid is not None and ask is not None:
            spread = ask - bid
            if self.max_spread is None or spread > self.max_spread:
                self.max_spread = spread
                self.max_spread_at = (time, bid, ask)


def convert(src, prefix=DEFAULT_PREFIX):
    src = Path(src)
    txt_path, csv_path = output_paths(prefix)
    out_lines = []
    expected = []
    orders = {}
    written = Counter()
    skipped = Counter()
    shape = BookShape()
    events = 0
    next_id = 0

    with open(src, newline="") as f:
        for row in csv.reader(f):
            if not row:
                continue
            events += 1
            time = row[0]
            etype = int(row[1])
            oid = int(row[2])
            size = int(row[3])
            raw_price = int(row[4])
            direction = int(row[5])

            if etype in SKIP_REASON:
                skipped[SKIP_REASON[etype]] += 1
                continue
            if etype != 1 and oid not in orders:
                skipped[f"type {etype} unknown order id"] += 1
                continue
            if raw_price % 100 != 0:
                skipped[f"type {etype} price not a whole cent"] += 1
                continue
            ticks = raw_price // 100
            if ticks < 1 or ticks > MAX_TICKS:
                skipped[f"type {etype} price outside 1-{MAX_TICKS} ticks"] += 1
                continue

            if etype == 1:
                side = "BUY" if direction == 1 else "SELL"
                out_lines.append(f"{side} {size} {fmt(ticks)}")
                next_id += 1
                orders[oid] = [next_id, size, ticks, direction]
                shape.add(direction, ticks)
                written[side] += 1
            elif etype == 2:
                o = orders[oid]
                o[1] -= size
                if o[1] <= 0:
                    out_lines.append(f"CANCEL {o[0]}")
                    written["CANCEL (partial cancel to 0)"] += 1
                    shape.remove(o[3], o[2])
                    del orders[oid]
                else:
                    out_lines.append(f"MODIFY {o[0]} {o[1]} {fmt(o[2])}")
                    written["MODIFY"] += 1
            elif etype == 3:
                o = orders[oid]
                out_lines.append(f"CANCEL {o[0]}")
                written["CANCEL"] += 1
                shape.remove(o[3], o[2])
                del orders[oid]
            elif etype == 4:
                o = orders[oid]
                side = "SELL" if o[3] == 1 else "BUY"
                out_lines.append(f"{side} {size} {fmt(ticks)} IOC")
                next_id += 1
                written[f"{side} IOC"] += 1
                buy_id, sell_id = (o[0], next_id) if o[3] == 1 else (next_id, o[0])
                expected.append((buy_id, sell_id, size, fmt(ticks), o[0], next_id, len(out_lines)))
                o[1] -= size
                if o[1] <= 0:
                    shape.remove(o[3], o[2])
                    del orders[oid]
            else:
                skipped[f"type {etype} unhandled"] += 1
                continue
            shape.observe(time)

    txt_path.parent.mkdir(parents=True, exist_ok=True)
    txt_path.write_text("\n".join(out_lines) + "\n")
    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["buy_id", "sell_id", "qty", "price", "resting_id", "ioc_id", "ioc_line"])
        w.writerows(expected)

    return {
        "source": src,
        "txt": txt_path,
        "csv": csv_path,
        "events": events,
        "lines": len(out_lines),
        "written": written,
        "skipped": skipped,
        "expected": len(expected),
        "max_resting": shape.max_resting,
        "max_levels": shape.max_levels,
        "max_spread": shape.max_spread,
        "max_spread_at": shape.max_spread_at,
    }


def main():
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else default_message_file()
    prefix = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_PREFIX
    r = convert(src, prefix)
    print(f"Source: {src.name}")
    print(f"Lines written to {r['txt'].name}: {r['lines']}")
    for k in sorted(r["written"]):
        print(f"  {k}: {r['written'][k]}")
    print(f"Events skipped: {sum(r['skipped'].values())}")
    for k in sorted(r["skipped"]):
        print(f"  {k}: {r['skipped'][k]}")
    print(f"Expected trades: {r['expected']}")
    print(f"Book following the real events: at most {r['max_resting']} resting orders on {r['max_levels']} price levels")
    if r["max_spread"] is not None:
        t, bid, ask = r["max_spread_at"]
        print(f"Widest best bid to best ask: {r['max_spread']} ticks ({fmt(bid)} / {fmt(ask)} at {t} s)")


if __name__ == "__main__":
    main()
