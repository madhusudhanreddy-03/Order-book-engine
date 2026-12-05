#!/usr/bin/env python3
import csv
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXE = ROOT / "build" / ("ob.exe" if os.name == "nt" else "ob")
DEFAULT_PREFIX = ROOT / "real"

EXACT = "exact"
DIFF_REST = "same price and qty, different resting order"
DIFF_PRICE = "different price"
NO_FILL = "no fill"
OTHER = "other"
CLASSES = [EXACT, DIFF_REST, DIFF_PRICE, NO_FILL, OTHER]


def input_paths(prefix):
    prefix = Path(prefix)
    return prefix.parent / (prefix.name + ".txt"), prefix.parent / (prefix.name + "_expected.csv")


def check(prefix=DEFAULT_PREFIX):
    input_path, expected_path = input_paths(prefix)
    if not EXE.is_file():
        raise SystemExit(f"{EXE} not found. Build first: cmake --build build")
    for p in (input_path, expected_path):
        if not p.is_file():
            raise SystemExit(f"{p} not found. Run convert_lobster.py first.")

    with open(expected_path, newline="") as f:
        expected = [
            {
                "ioc": int(r["ioc_id"]),
                "resting": int(r["resting_id"]),
                "qty": int(r["qty"]),
                "price": r["price"],
            }
            for r in csv.DictReader(f)
        ]
    expected_by_ioc = {e["ioc"]: e for e in expected}

    input_lines = input_path.read_text().splitlines()
    id_line = {}
    ioc_side = {}
    remaining = {}
    fully_executed_at = {}
    next_id = 0
    for n, line in enumerate(input_lines, 1):
        w = line.split()
        if not w:
            continue
        if w[0] in ("BUY", "SELL"):
            next_id += 1
            id_line[next_id] = n
            if len(w) == 4 and w[3] == "IOC":
                ioc_side[next_id] = w[0]
                e = expected_by_ioc.get(next_id)
                if e and e["resting"] in remaining:
                    remaining[e["resting"]] -= e["qty"]
                    if remaining[e["resting"]] <= 0:
                        fully_executed_at[e["resting"]] = next_id
                        del remaining[e["resting"]]
            else:
                remaining[next_id] = int(w[1])
        elif w[0] == "MODIFY":
            remaining[int(w[1])] = int(w[2])
        elif w[0] == "CANCEL":
            remaining.pop(int(w[1]), None)

    with open(input_path, "rb") as f:
        run = subprocess.run([str(EXE)], stdin=f, capture_output=True)
    if run.returncode != 0:
        return {"error": f"ob exited with code {run.returncode}\n{run.stderr.decode(errors='replace')}"}

    fills = {}
    engine_trades = 0
    no_ioc_trades = 0
    stale_trades = 0
    stale_iocs = set()
    for line in run.stdout.decode().splitlines():
        if not line.startswith("TRADE "):
            continue
        engine_trades += 1
        w = line.split()
        buy_id, sell_id, qty, price = int(w[2][1:]), int(w[4][1:]), int(w[5]), w[7]
        if ioc_side.get(buy_id) == "BUY":
            ioc, resting = buy_id, sell_id
        elif ioc_side.get(sell_id) == "SELL":
            ioc, resting = sell_id, buy_id
        else:
            no_ioc_trades += 1
            continue
        done = fully_executed_at.get(resting)
        stale = done is not None and done < ioc
        if stale:
            stale_trades += 1
            stale_iocs.add(ioc)
        fills.setdefault(ioc, []).append((resting, qty, price, stale))

    def classify(e):
        got = fills.get(e["ioc"], [])
        if not got:
            return NO_FILL
        if [g[:3] for g in got] == [(e["resting"], e["qty"], e["price"])]:
            return EXACT
        if any(g[2] != e["price"] for g in got):
            return DIFF_PRICE
        if sum(g[1] for g in got) == e["qty"]:
            return DIFF_REST
        return OTHER

    by_class = {c: [] for c in CLASSES}
    for e in expected:
        by_class[classify(e)].append(e)

    return {
        "total": len(expected),
        "by_class": by_class,
        "engine_trades": engine_trades,
        "no_ioc_trades": no_ioc_trades,
        "stale_trades": stale_trades,
        "stale_iocs": len(stale_iocs),
        "fills": fills,
        "fully_executed_at": fully_executed_at,
        "id_line": id_line,
        "input_lines": input_lines,
    }


def examples(r, count=3):
    out = []

    def show(oid):
        n = r["id_line"].get(oid)
        return f"line {n}: {r['input_lines'][n - 1]}" if n else "not in input"

    for c in CLASSES[1:]:
        if not r["by_class"][c]:
            continue
        out.append("")
        out.append(f"First examples: {c}")
        for e in r["by_class"][c][:count]:
            out.append(f"  IOC #{e['ioc']} {show(e['ioc'])}")
            out.append(f"    expected: resting #{e['resting']} {e['qty']} @ {e['price']}   {show(e['resting'])}")
            got = r["fills"].get(e["ioc"], [])
            if not got:
                out.append("    engine:   no fill")
            for resting, qty, price, stale in got:
                note = f"  [stale: fully executed at IOC #{r['fully_executed_at'][resting]}]" if stale else ""
                out.append(f"    engine:   resting #{resting} {qty} @ {price}   {show(resting)}{note}")
    return out


def main():
    prefix = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PREFIX
    r = check(prefix)
    if "error" in r:
        print(r["error"])
        return
    total = r["total"]
    print(f"Expected trades (one per IOC): {total}")
    print(f"Engine trades: {r['engine_trades']}")
    if r["no_ioc_trades"]:
        print(f"Engine trades without an IOC: {r['no_ioc_trades']}")
    print()
    for c in CLASSES:
        n = len(r["by_class"][c])
        pct = 100.0 * n / total if total else 0.0
        print(f"  {c:<45} {n:>6}  {pct:5.1f}%")
    print()
    print(f"Engine trades against an order already fully executed in the real data: {r['stale_trades']} (in {r['stale_iocs']} IOCs)")
    for line in examples(r):
        print(line)


if __name__ == "__main__":
    main()
