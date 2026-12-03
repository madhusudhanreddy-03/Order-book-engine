#!/usr/bin/env python3
import csv
import glob
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def find_message_file():
    if len(sys.argv) > 1:
        return Path(sys.argv[1])
    files = sorted(glob.glob(str(ROOT / "data" / "lobster" / "*_message_50.csv")))
    if not files:
        print("No *_message_50.csv found in data/lobster")
        sys.exit(1)
    return Path(files[0])


def fmt(ticks):
    return f"{ticks // 100}.{ticks % 100:02d}"


def main():
    src = find_message_file()
    out_lines = []
    expected = []
    orders = {}
    written = Counter()
    skipped = Counter()
    next_id = 0
    skip_reason = {5: "type 5 hidden execution", 6: "type 6 cross trade", 7: "type 7 halt"}

    with open(src, newline="") as f:
        for row in csv.reader(f):
            if not row:
                continue
            etype = int(row[1])
            oid = int(row[2])
            size = int(row[3])
            raw_price = int(row[4])
            direction = int(row[5])

            if etype in skip_reason:
                skipped[skip_reason[etype]] += 1
                continue
            if etype != 1 and oid not in orders:
                skipped[f"type {etype} unknown order id"] += 1
                continue
            if raw_price % 100 != 0:
                skipped[f"type {etype} price not a whole cent"] += 1
                continue
            ticks = raw_price // 100

            if etype == 1:
                side = "BUY" if direction == 1 else "SELL"
                out_lines.append(f"{side} {size} {fmt(ticks)}")
                next_id += 1
                orders[oid] = [next_id, size, ticks, direction]
                written[side] += 1
            elif etype == 2:
                o = orders[oid]
                o[1] -= size
                if o[1] <= 0:
                    out_lines.append(f"CANCEL {o[0]}")
                    written["CANCEL (partial cancel to 0)"] += 1
                    del orders[oid]
                else:
                    out_lines.append(f"MODIFY {o[0]} {o[1]} {fmt(o[2])}")
                    written["MODIFY"] += 1
            elif etype == 3:
                out_lines.append(f"CANCEL {orders[oid][0]}")
                written["CANCEL"] += 1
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
                    del orders[oid]
            else:
                skipped[f"type {etype} unhandled"] += 1

    (ROOT / "real.txt").write_text("\n".join(out_lines) + "\n")
    with open(ROOT / "real_expected.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["buy_id", "sell_id", "qty", "price", "resting_id", "ioc_id", "ioc_line"])
        w.writerows(expected)

    print(f"Source: {src.name}")
    print(f"Lines written to real.txt: {len(out_lines)}")
    for k in sorted(written):
        print(f"  {k}: {written[k]}")
    print(f"Events skipped: {sum(skipped.values())}")
    for k in sorted(skipped):
        print(f"  {k}: {skipped[k]}")
    print(f"Expected trades: {len(expected)}")


if __name__ == "__main__":
    main()
