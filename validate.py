#!/usr/bin/env python3
"""validate.py <TICKER> <seeds> [label] [--params FILE]: compare the simulator with the real data.

Runs build/sim with FILE (default data/calib/<TICKER>.params, which calibrate.py
writes for the main simulator version, v6) for seeds 1..N over 3600
simulated seconds, measures every <prefix>_message.csv and the real LOBSTER
file in data/lobster/ with the same calibrate.py code, and prints each target statistic
for the real data next to the simulated mean +- standard error across seeds.
Every version can be selected by its file name: data/calib/MSFT_v4.params,
MSFT_v5.params, MSFT_v6.params (= MSFT.params), MSFT_v7.params, MSFT_v8.params.
Outputs go in data/sim/ (git-ignored). The table is also written to
data/sim/validation_<TICKER>_<label>.txt, or without a label to
data/sim/validation_<params file name>.txt.

Example: python validate.py MSFT 20 --params data/calib/MSFT_v6.params
"""
import math
import os
import statistics
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import calibrate

ROOT = Path(__file__).resolve().parent
EXE = ".exe" if os.name == "nt" else ""
SIM = ROOT / "build" / ("sim" + EXE)
CALIB = ROOT / "data" / "calib"
OUT = ROOT / "data" / "sim"
SECONDS = 3600
OPEN = 34200.0


def per_sec(r, n):
    return n / r["window_seconds"]


def per_hour(r, n):
    return n * 3600 / (r["window_seconds"] - calibrate.WARMUP)


def mid_ratio(r):
    a = r["targets"]["mid_change"]["1s"]["std_ticks"]
    b = r["targets"]["mid_change"]["10s"]["std_ticks"]
    return b / a if a and b is not None else None


def pick(*keys):
    def get(r):
        v = r
        for k in keys:
            v = v[k]
        return v
    return get


TARGETS = [
    ("Spread 1 tick (time share)", pick("targets", "spread", "share_1"), "pct"),
    ("Spread 2 ticks", pick("targets", "spread", "share_2"), "pct"),
    ("Spread 3+ ticks", pick("targets", "spread", "share_3plus"), "pct"),
    ("Spread mean (ticks)", pick("targets", "spread", "mean_ticks"), "num"),
    ("Mid change std 1 s (ticks)", pick("targets", "mid_change", "1s", "std_ticks"), "num"),
    ("Mid change std 10 s (ticks)", pick("targets", "mid_change", "10s", "std_ticks"), "num"),
    ("Mid unchanged over 1 s", pick("targets", "mid_change", "1s", "share_unchanged"), "pct"),
    ("Mid unchanged over 10 s", pick("targets", "mid_change", "10s", "share_unchanged"), "pct"),
    ("Best bid orders median", pick("targets", "best_depth", "bid_orders", "median"), "num"),
    ("Best bid orders p90", pick("targets", "best_depth", "bid_orders", "p90"), "num"),
    ("Best ask orders median", pick("targets", "best_depth", "ask_orders", "median"), "num"),
    ("Best ask orders p90", pick("targets", "best_depth", "ask_orders", "p90"), "num"),
    ("Best bid qty median", pick("targets", "best_depth", "bid_qty", "median"), "num"),
    ("Best bid qty p90", pick("targets", "best_depth", "bid_qty", "p90"), "num"),
    ("Best ask qty median", pick("targets", "best_depth", "ask_qty", "median"), "num"),
    ("Best ask qty p90", pick("targets", "best_depth", "ask_qty", "p90"), "num"),
    ("Queue at traded price median", pick("targets", "queue_at_trade", "median"), "num"),
    ("Queue at traded price p90", pick("targets", "queue_at_trade", "p90"), "num"),
    ("Gaps opened by execution: price keeps move", pick("gaps", "execution", "share_kept"), "pct"),
    ("Gaps opened by cancel: price keeps move", pick("gaps", "cancel", "share_kept"), "pct"),
    ("Mid std ratio 10 s / 1 s", lambda r: mid_ratio(r), "num"),
    ("Price moves per hour (1-tick spread)", lambda r: r["moves"]["count"] * 3600 / (r["window_seconds"] - calibrate.WARMUP), "num"),
    ("Price moves that reverse the previous move", pick("moves", "share_reversed"), "pct"),
    ("After a move: qty at new best, advancing side", pick("moves", "adv_qty_median"), "num"),
    ("After a move: qty at opposite best", pick("moves", "opp_qty_median"), "num"),
    ("Price moves per hour opened by an execution", lambda r: per_hour(r, r["gaps"]["execution"]["kept"]), "num"),
    ("Price moves per hour opened by a cancel or move", lambda r: per_hour(r, r["gaps"]["cancel"]["kept"]), "num"),
] + [(f"Best-quote changes per hour: {k}", lambda r, k=k: per_hour(r, r["quotes"][k]), "num") for k in calibrate.QUOTE_CAUSES]

FLOW = [
    ("New limit orders per s", lambda r: per_sec(r, r["events"]["new_limit"]["count"]), "num"),
    ("Cancels per s", lambda r: per_sec(r, r["events"]["cancel"]["count"]), "num"),
    ("Executions per s", lambda r: per_sec(r, r["events"]["visible_execution"]["count"]), "num"),
    ("Aggressor size median", pick("sizes", "aggressor_estimate", "median"), "num"),
    ("Aggressor size mean", pick("sizes", "aggressor_estimate", "mean"), "num"),
    ("Placement: join best", pick("placement", "share_join"), "pct"),
    ("Placement: improve best", pick("placement", "share_improve"), "pct"),
    ("Fate: executed", pick("fates", "share_executed"), "pct"),
    ("Cancel lifetime median (s)", pick("cancel_lifetime", "median_s"), "num"),
]


ADVERSE = [(f"Mid move vs resting, {name}, {h} s (ticks)", lambda r, k=key, i=i: r["adverse_move"][k]["mean_ticks"][i], "num")
           for key, name in (("all", "all"), ("big", "aggr > median"), ("small", "aggr <= median"))
           for i, h in enumerate(calibrate.ADVERSE_HORIZONS)]
ADVERSE.append(("Aggressor size median (these executions)", pick("adverse_move", "aggressor_median"), "num"))


def fmt(v, kind):
    if v is None:
        return "-"
    if kind == "pct":
        return f"{100 * v:.2f}%"
    if abs(v) >= 100:
        return f"{v:,.0f}"
    return f"{v:.3f}"


def run_sim(params, seed):
    prefix = OUT / f"{params.stem}_{seed}"
    p = subprocess.run([str(SIM), str(params), str(seed), str(SECONDS), str(prefix)], capture_output=True, text=True)
    if p.returncode != 0:
        print(f"sim failed for seed {seed} (exit {p.returncode}):\n{p.stderr}")
        sys.exit(1)
    return prefix


def with_gaps(raw, r):
    return {**r, "gaps": raw["flow"]["gaps"], "moves": raw["flow"]["moves"], "quotes": raw["flow"]["quotes"]}


def measure(args):
    prefix, ticker = args
    return with_gaps(*calibrate.measure(Path(f"{prefix}_message.csv"), ticker, "sim", OPEN, OPEN + SECONDS))


def measure_real(path):
    return with_gaps(*calibrate.calibrate(path))


def table(title, rows, real, sims):
    out = [[title, "Real", "Sim mean +- s.e.", "Sim - Real"]]
    for label, get, kind in rows:
        vals = [get(r) for r in sims]
        vals = [v for v in vals if v is not None]
        rv = get(real)
        if not vals:
            out.append([label, fmt(rv, kind), "-", "-"])
            continue
        m = statistics.fmean(vals)
        se = statistics.stdev(vals) / math.sqrt(len(vals)) if len(vals) > 1 else 0.0
        diff = "-" if rv is None else fmt(m - rv, kind)
        if diff != "-" and not diff.startswith("-"):
            diff = "+" + diff
        out.append([label, fmt(rv, kind), f"{fmt(m, kind)} +- {fmt(se, kind)}", diff])
    widths = [max(len(row[i]) for row in out) for i in range(len(out[0]))]
    lines = []
    for i, row in enumerate(out):
        lines.append("  ".join(c.ljust(widths[j]) if j == 0 else c.rjust(widths[j]) for j, c in enumerate(row)))
        if i == 0:
            lines.append("  ".join("-" * w for w in widths))
    return lines


def main():
    params = None
    if "--params" in sys.argv:
        i = sys.argv.index("--params")
        if i + 1 >= len(sys.argv):
            print("--params needs a file")
            sys.exit(1)
        params = Path(sys.argv[i + 1]).resolve()
        del sys.argv[i:i + 2]
    if len(sys.argv) not in (3, 4) or not sys.argv[2].isdigit() or int(sys.argv[2]) < 1:
        print("usage: python validate.py <TICKER> <seeds> [label] [--params FILE]")
        sys.exit(1)
    ticker = sys.argv[1]
    seeds = int(sys.argv[2])
    label = sys.argv[3] if len(sys.argv) == 4 else None
    if label is not None and not all(c.isalnum() or c in "-_." for c in label):
        print("label may only contain letters, digits, '-', '_' and '.'")
        sys.exit(1)
    params = params or CALIB / f"{ticker}.params"
    if not params.is_file():
        print(f"{params} not found; run python calibrate.py first")
        sys.exit(1)
    real_files = sorted(f for f in calibrate.LOBSTER.glob(f"{ticker}_*_message_50.csv") if calibrate.NAME.match(f.name))
    if len(real_files) != 1:
        print(f"expected one {ticker}_*_message_50.csv in {calibrate.LOBSTER.relative_to(ROOT)}, found {len(real_files)}")
        sys.exit(1)
    if not SIM.is_file():
        print('Build first: cmake -S . -B build -G "MinGW Makefiles" then cmake --build build')
        sys.exit(1)
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"Running {SIM.relative_to(ROOT)} for seeds 1..{seeds}, {SECONDS} s each ...", flush=True)
    prefixes = [run_sim(params, s) for s in range(1, seeds + 1)]
    print("Measuring the real and simulated message files ...", flush=True)
    with ProcessPoolExecutor() as ex:
        real_job = ex.submit(measure_real, real_files[0])
        sims = list(ex.map(measure, [(p, ticker) for p in prefixes]))
        real = real_job.result()
    name = f" ({label})" if label else ""
    lines = [f"{ticker}{name}: real {real['source']} vs {seeds} simulated hours from {params.name} (after calibrate.py's {calibrate.WARMUP:.0f} s warm-up)", ""]
    lines += table("Target statistic", TARGETS, real, sims)
    lines.append("")
    lines += table("Order flow (inputs, for reference)", FLOW, real, sims)
    lines.append("")
    lines += table("Mid move against resting orders after executions (qty-weighted)", ADVERSE, real, sims)
    text = "\n".join(lines) + "\n"
    print()
    print(text, end="")
    out = OUT / (f"validation_{ticker}_{label}.txt" if label else f"validation_{params.stem}.txt")
    out.write_text(text)
    print(f"\nwrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
