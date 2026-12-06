#!/usr/bin/env python3
"""informed.py [--seeds N]: the upper bound and levels of the informed-flow STRESS TEST (not part of the validated simulator).

The stress-test layer in build/sim (informed=<f> sigma=<s>) lets a fraction f of aggressive parent orders choose
their side by the sign of (hidden true price - mid), where the true price is a random walk with sigma ticks per
square root second. sigma is measured, not tuned: the real MSFT 10-second mid std (calibrate.py's definition)
divided by sqrt(10), rounded to 4 decimals.

For v6 (data/calib/MSFT_v6.params) and v8 (data/calib/MSFT_v8.params), runs f = 0, 0.1, ..., 1.0 for seeds 1..N
(default 20), 3600 simulated seconds each, and measures every run with calibrate.py's code. Upper-bound rule, fixed
before it was run: f_max is the largest f on the grid such that on BOTH markets the mean across seeds has
  (a) the spread at 1 tick at least 90% of the time,
  (b) the 10-second mid std at most 2 x real (2 x 1.2663 = 2.53 ticks),
  (c) the 60-second move of the mid against resting orders at most 1.65 ticks (real 0.79 + 2 x its jackknife
      standard error 0.43, from adverse.py).
The stress-test levels are 0, f_max / 2 (rounded to the grid, halves up) and f_max. Prints the table per f and
market (with adverse.py's unexplained drift for reference), f_max, and validate.py's full table for real and the
three levels. The output is also written to data/sim/informed_MSFT.txt (git-ignored); the simulator's output files
are deleted after each run is measured.

Example: python informed.py --seeds 20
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
SPREAD = "Spread 1 tick (time share)"
STD10 = "Mid change std 10 s (ticks)"
MOVE60 = "Mid move vs resting, all, 60 s (ticks)"
MIN_SPREAD_1 = 0.90
MAX_STD10_FACTOR = 2.0
MAX_MOVE60 = 1.65  # real 0.79 + 2 x 0.43 (jackknife s.e. over 300 s blocks, adverse.py)


def drift(r):
    return r["adverse_move"]["not_followed"]["jump"]["mean_ticks"][0]


ROWS = ([(DRIFT, drift, "num")] + validate.TARGETS + validate.FLOW + validate.ADVERSE)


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
    ap.add_argument("--seeds", type=int, default=20)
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
    std10 = real[STD10]
    sigma = round(std10 / math.sqrt(10), 4)
    max_std10 = MAX_STD10_FACTOR * std10
    print(f"sigma = real 10-second mid std {std10:.4f} / sqrt(10) = {sigma:.4f} ticks per square root second", flush=True)
    jobs = [(label, str(params), f, seed, f"{sigma:.4f}") for label, params in MARKETS for f in FRACTIONS for seed in range(1, a.seeds + 1)]
    print(f"Running and measuring {len(jobs)} simulated hours ({len(MARKETS)} markets x {len(FRACTIONS)} fractions x {a.seeds} seeds) ...", flush=True)
    with ProcessPoolExecutor() as ex:
        results = list(ex.map(sim_job, jobs))
    runs = {}
    for (label, _, f, _, _), r in zip(jobs, results):
        runs.setdefault((label, f), []).append(r)

    kinds = {name: kind for name, _, kind in ROWS}
    lines = [f"{TICKER}: informed-flow STRESS TEST, not part of the validated simulator ({a.seeds} seeds per point, {validate.SECONDS} s each)",
             f"sigma = real 10-second mid std {std10:.4f} ticks / sqrt(10) = {sigma:.4f} ticks per square root second (measured, not tuned)",
             f"Upper-bound rule (fixed before the run), means across seeds, on both markets: (a) spread at 1 tick >= {100 * MIN_SPREAD_1:.0f}%,"
             f" (b) 10 s mid std <= {MAX_STD10_FACTOR:g} x real = {max_std10:.3f}, (c) 60 s move against resting orders <= {MAX_MOVE60:.2f} ticks",
             ""]
    ok = {}
    for label, params in MARKETS:
        lines.append(f"{label} ({params.name}): mean +- s.e. across seeds; (a) (b) (c) = parts of the rule")
        rows = [["f", "spread 1 tick", "(a)", "10 s std", "(b)", "60 s move", "(c)", "all", "drift (reference)"]]
        for f in FRACTIONS:
            rs = runs[(label, f)]
            sp, sd, mv = (mean_se([r[k] for r in rs])[0] for k in (SPREAD, STD10, MOVE60))
            parts = [sp is not None and sp >= MIN_SPREAD_1, sd is not None and sd <= max_std10, mv is not None and mv <= MAX_MOVE60]
            ok[(label, f)] = all(parts)
            yn = ["yes" if p else "no" for p in parts]
            rows.append([f"{f:.1f}", cell([r[SPREAD] for r in rs], "pct"), yn[0], cell([r[STD10] for r in rs], "num"), yn[1],
                         cell([r[MOVE60] for r in rs], "num"), yn[2], "yes" if all(parts) else "no", cell([r[DRIFT] for r in rs], "num")])
        rows.append(["real", validate.fmt(real[SPREAD], "pct"), "", validate.fmt(real[STD10], "num"), "", validate.fmt(real[MOVE60], "num"), "", "",
                     validate.fmt(real[DRIFT], "num")])
        lines += render(rows)
        lines.append("")
    passing = [f for f in FRACTIONS if all(ok[(label, f)] for label, _ in MARKETS)]
    f_max = max(passing) if passing else None
    if f_max is None:
        lines.append("f_max: no f passes on both markets (not even f = 0)")
        levels = [0.0]
    else:
        half = math.floor(f_max * 10 / 2 + 0.5) / 10
        levels = sorted({0.0, half, f_max})
        lines.append(f"f_max = {f_max:.1f} (largest f passing (a), (b) and (c) on both markets; passing: {', '.join(f'{f:.1f}' for f in passing)})")
        lines.append(f"Stress-test levels: 0, f_max / 2 = {half:.1f}, f_max = {f_max:.1f}")
    lines.append("")

    for label, params in MARKETS:
        cols = [(f"f = {f:.1f}", f) for f in levels]
        lines.append(f"{label} ({params.name}): validation table, real vs the stress-test levels (mean +- s.e., {a.seeds} seeds)")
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
