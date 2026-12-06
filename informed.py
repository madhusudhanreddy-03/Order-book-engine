#!/usr/bin/env python3
"""informed.py [--seeds N]: calibrate the informed-flow STRESS TEST (not part of the validated simulator).

The stress-test layer in build/sim (informed=<f> sigma=<s>) lets a fraction f of aggressive parent orders choose
their side by the sign of (hidden true price - mid), where the true price is a random walk with sigma ticks per
square root second. sigma is measured, not tuned: the real MSFT 10-second mid std (calibrate.py's definition)
divided by sqrt(10), rounded to 4 decimals.

For v6 (data/calib/MSFT_v6.params) and v8 (data/calib/MSFT_v8.params), runs f = 0, 0.1, ..., 1.0 for seeds 1..N
(default 10), 3600 simulated seconds each, and measures every run with calibrate.py's code. The target is
adverse.py's unexplained drift: the move of the mid against the resting order from 0 s to 1 s after an execution
that no same-side aggressive order follows within 1 s (real MSFT 0.294 ticks). The 1x level of each market is the
smallest f whose mean drift reaches the real value (the closest f if none does); 2x is min(2f, 1). Prints the whole
curve, the chosen levels, and validate.py's full table for real, f = 0, 1x and 2x. The output is also written to
data/sim/informed_MSFT.txt (git-ignored); the simulator's output files are deleted after each run is measured.

Example: python informed.py --seeds 10
"""
import argparse
import math
import statistics
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import calibrate
import validate

TICKER = "MSFT"
MARKETS = (("v6", validate.CALIB / "MSFT_v6.params"), ("v8", validate.CALIB / "MSFT_v8.params"))
FRACTIONS = [i / 10 for i in range(11)]
OUTPUTS = ("_orders.txt", "_trades.txt", "_message.csv")
DRIFT = "Unexplained drift: move 0 s to 1 s, executions not followed within 1 s (ticks)"


def drift(r):
    return r["adverse_move"]["not_followed"]["jump"]["mean_ticks"][0]


ROWS = ([(DRIFT, drift, "num")] + validate.TARGETS + validate.FLOW + validate.ADVERSE)
CURVE = [(DRIFT, "drift"),
         ("Mid change std 10 s (ticks)", "10 s std"),
         ("Price moves per hour (1-tick spread)", "moves/h"),
         ("Price moves that reverse the previous move", "reversals"),
         ("Mid move vs resting, all, 1 s (ticks)", "1 s move")]


def sim_job(args):
    label, params, f, seed, sigma = args
    prefix = validate.OUT / f"informed_{label}_f{round(f * 10):02d}_{seed}"
    cmd = [str(validate.SIM), str(params), str(seed), str(validate.SECONDS), str(prefix), f"informed={f:g}", f"sigma={sigma}"]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"sim failed for {label} f={f:g} seed {seed} (exit {p.returncode}):\n{p.stderr}")
    r = validate.measure((prefix, TICKER))
    for s in OUTPUTS:
        Path(f"{prefix}{s}").unlink()
    return {name: get(r) for name, get, _ in ROWS}


def real_job(path):
    r = validate.measure_real(path)
    return {name: get(r) for name, get, _ in ROWS}


def mean_se(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None, None
    return statistics.fmean(vals), (statistics.stdev(vals) / math.sqrt(len(vals)) if len(vals) > 1 else 0.0)


def cell(vals, kind):
    m, se = mean_se(vals)
    return "-" if m is None else f"{validate.fmt(m, kind)} +- {validate.fmt(se, kind)}"


def render(rows):
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    out = []
    for i, row in enumerate(rows):
        out.append("  ".join(c.ljust(widths[j]) if j == 0 else c.rjust(widths[j]) for j, c in enumerate(row)))
        if i == 0:
            out.append("  ".join("-" * w for w in widths))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seeds", type=int, default=10)
    a = ap.parse_args()
    if a.seeds < 1:
        print("--seeds must be at least 1")
        sys.exit(1)
    files = sorted(f for f in calibrate.LOBSTER.glob(f"{TICKER}_*_message_50.csv") if calibrate.NAME.match(f.name))
    if len(files) != 1:
        print(f"expected one {TICKER}_*_message_50.csv in {calibrate.LOBSTER}, found {len(files)}")
        sys.exit(1)
    for _, params in MARKETS:
        if not params.is_file():
            print(f"{params} not found; run python calibrate.py first")
            sys.exit(1)
    if not validate.SIM.is_file():
        print('Build first: cmake -S . -B build -G "MinGW Makefiles" then cmake --build build')
        sys.exit(1)
    validate.OUT.mkdir(parents=True, exist_ok=True)
    print(f"Measuring {files[0].name} ...", flush=True)
    real = real_job(files[0])
    std10 = real["Mid change std 10 s (ticks)"]
    sigma = round(std10 / math.sqrt(10), 4)
    print(f"sigma = real 10-second mid std {std10:.4f} / sqrt(10) = {sigma:.4f} ticks per square root second", flush=True)
    jobs = [(label, str(params), f, seed, f"{sigma:.4f}") for label, params in MARKETS for f in FRACTIONS for seed in range(1, a.seeds + 1)]
    print(f"Running and measuring {len(jobs)} simulated hours ({len(MARKETS)} markets x {len(FRACTIONS)} fractions x {a.seeds} seeds) ...", flush=True)
    with ProcessPoolExecutor() as ex:
        results = list(ex.map(sim_job, jobs))
    runs = {}
    for (label, _, f, _, _), r in zip(jobs, results):
        runs.setdefault((label, f), []).append(r)

    target = real[DRIFT]
    lines = [f"{TICKER}: informed-flow STRESS TEST, not part of the validated simulator ({a.seeds} seeds per point, {validate.SECONDS} s each)",
             f"sigma = real 10-second mid std {std10:.4f} ticks / sqrt(10) = {sigma:.4f} ticks per square root second (measured, not tuned)",
             f"Target: unexplained drift (adverse.py: move 0 s to 1 s after an execution that no same-side aggressive order follows within 1 s), real {validate.fmt(target, 'num')}",
             ""]
    chosen = {}
    for label, params in MARKETS:
        means = {f: mean_se([r[DRIFT] for r in runs[(label, f)]])[0] for f in FRACTIONS}
        reach = [f for f in FRACTIONS if means[f] is not None and means[f] >= target]
        f1 = reach[0] if reach else min((f for f in FRACTIONS if means[f] is not None), key=lambda f: abs(means[f] - target))
        f2 = min(round(2 * f1, 1), 1.0)
        chosen[label] = (f1, f2)
        lines.append(f"{label} ({params.name}): curve over f (mean +- s.e. across seeds)")
        rows = [["f"] + [short for _, short in CURVE]]
        kinds = {name: kind for name, _, kind in ROWS}
        for f in FRACTIONS:
            rows.append([f"{f:.1f}"] + [cell([r[name] for r in runs[(label, f)]], kinds[name]) for name, _ in CURVE])
        rows.append(["real"] + [validate.fmt(real[name], kinds[name]) for name, _ in CURVE])
        lines += render(rows)
        how = "smallest f whose mean drift reaches the real value" if reach else "no f reaches the real value; closest mean"
        lines += [f"{label}: 1x = f {f1:.1f} ({how}), 2x = f {f2:.1f}", ""]

    for label, params in MARKETS:
        f1, f2 = chosen[label]
        cols = [("f = 0", 0.0), (f"1x (f = {f1:.1f})", f1), (f"2x (f = {f2:.1f})", f2)]
        lines.append(f"{label} ({params.name}): validation table, real vs the stress test at f = 0, 1x and 2x (mean +- s.e., {a.seeds} seeds)")
        rows = [["Statistic", "Real"] + [c for c, _ in cols]]
        for name, _, kind in ROWS:
            rows.append([name, validate.fmt(real[name], kind)] + [cell([r[name] for r in runs[(label, f)]], kind) for _, f in cols])
        lines += render(rows)
        lines.append("")

    text = "\n".join(lines)
    print()
    print(text)
    out = validate.OUT / f"informed_{TICKER}.txt"
    out.write_text(text + "\n")
    print(f"wrote {out.relative_to(validate.ROOT)}")


if __name__ == "__main__":
    main()
