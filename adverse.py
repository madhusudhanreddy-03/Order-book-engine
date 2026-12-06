#!/usr/bin/env python3
"""adverse.py <TICKER> [--seeds N] [--sim LABEL=PARAMS ...]: what happens to resting orders after they trade.

Measures the real LOBSTER hour data/lobster/<TICKER>_*_message_50.csv and, for each --sim, build/sim run with
PARAMS for seeds 1..N (default 20) over 3600 simulated seconds, all with calibrate.py's code, and prints:
  1. the move of the mid against the resting order 0-60 s after each visible execution (all executions, and those
     from aggressive orders above / at or below the median size), and its growth after 1 s;
  2. the move from 0 s to 1 s split into the events that caused it, and by whether a same-side aggressive order
     follows within that second;
  3. how often the next aggressive order is on the same side, by the time since the previous one;
  4. the length of same-side bursts of aggressive orders.
Real values carry a jackknife standard error over 300 s blocks where one is defined; simulated values are the mean
+- standard error across seeds. The output is also written to data/sim/adverse_<TICKER>.txt (git-ignored).

Example: python adverse.py MSFT --sim v5=data/calib/MSFT_v5.params --sim v6=data/calib/MSFT_v6.params --sim v7=data/calib/MSFT_v7.params
"""
import argparse
import math
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import calibrate
import validate

KEYS = ("adverse_move", "aggressor_clustering")


def keep(r):
    return {k: r[k] for k in KEYS}


def real_job(path):
    return keep(calibrate.calibrate(Path(path))[1])


def sim_job(args):
    params, seed, ticker = args
    prefix = validate.run_sim(Path(params), seed)
    return keep(calibrate.measure(Path(f"{prefix}_message.csv"), ticker, "sim", validate.OPEN, validate.OPEN + validate.SECONDS)[1])


def summary(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None, None
    return statistics.fmean(vals), (statistics.stdev(vals) / math.sqrt(len(vals)) if len(vals) > 1 else 0.0)


def num(v, nd=3):
    return "-" if v is None else f"{v:.{nd}f}"


def pct(v):
    return "-" if v is None else f"{100 * v:.1f}%"


def render(header, rows):
    widths = [max(len(r[i]) for r in [header] + rows) for i in range(len(header))]
    out = ["  ".join(c.ljust(widths[j]) if j == 0 else c.rjust(widths[j]) for j, c in enumerate(header)),
           "  ".join("-" * w for w in widths)]
    out += ["  ".join(c.ljust(widths[j]) if j == 0 else c.rjust(widths[j]) for j, c in enumerate(r)) for r in rows]
    return out


def compare(label, real_val, real_se, sim_vals, fmt):
    """One row: real (+- s.e.), then for each simulator mean +- s.e. and z."""
    row = [label, fmt(real_val) + (f" +- {fmt(real_se)}" if real_se is not None else "")]
    for vals in sim_vals:
        m, se = summary(vals)
        row.append("-" if m is None else f"{fmt(m)} +- {fmt(se)}")
        if m is None or real_val is None:
            row.append("-")
        else:
            d = math.sqrt(se ** 2 + (real_se or 0.0) ** 2)
            row.append(f"{(real_val - m) / d:.1f}" if d > 0 else "-")
    return row


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("ticker")
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--sim", action="append", default=[], metavar="LABEL=PARAMS")
    a = ap.parse_args()
    sims = []
    for s in a.sim:
        label, _, path = s.partition("=")
        p = Path(path).resolve()
        if not label or not p.is_file():
            print(f"--sim {s}: expected LABEL=PARAMS with an existing params file")
            sys.exit(1)
        sims.append((label, p))
    files = sorted(f for f in calibrate.LOBSTER.glob(f"{a.ticker}_*_message_50.csv") if calibrate.NAME.match(f.name))
    if len(files) != 1:
        print(f"expected one {a.ticker}_*_message_50.csv in {calibrate.LOBSTER}, found {len(files)}")
        sys.exit(1)
    if sims and not validate.SIM.is_file():
        print('Build first: cmake -S . -B build -G "MinGW Makefiles" then cmake --build build')
        sys.exit(1)
    validate.OUT.mkdir(parents=True, exist_ok=True)
    print(f"Measuring {files[0].name}" + (f" and {a.seeds} seeds of " + ", ".join(l for l, _ in sims) if sims else "") + " ...", flush=True)
    with ProcessPoolExecutor() as ex:
        rj = ex.submit(real_job, str(files[0]))
        runs = {label: list(ex.map(sim_job, [(str(p), seed, a.ticker) for seed in range(1, a.seeds + 1)])) for label, p in sims}
        real = rj.result()

    labels = [l for l, _ in sims]
    head = ["", "Real"] + [x for l in labels for x in (f"{l} (mean +- s.e., {a.seeds} seeds)", "z")]
    ra = real["adverse_move"]
    H = ra["horizons_s"]
    lines = [f"{a.ticker}: real {files[0].name}" + (" vs " + ", ".join(f"{l} = {p.name}" for l, p in sims) if sims else ""),
             f"Executions from {calibrate.WARMUP:.0f} s to {H[-1]} s before the end. Ticks, weighted by executed quantity; + = against the resting order.",
             f"Real +- jackknife s.e. over {calibrate.ADVERSE_BLOCK:g} s blocks; z = (real - sim mean) / sqrt(real s.e.^2 + sim s.e.^2), sim s.e. alone where real has none.",
             ""]

    groups = (("all", "all executions"), ("big", "aggressor > median"), ("small", "aggressor <= median"))
    lines.append("1. Move of the mid against the resting order after a visible execution")
    for key, name in groups:
        lines.append("")
        g = ra[key]
        counts = ", ".join(f"{l} {statistics.fmean(r['adverse_move'][key]['executions'] for r in runs[l]):.0f}" for l in labels)
        lines.append(f"{name}: executions real {g['executions']}" + (f", sim mean {counts}" if counts else "")
                     + f"; share of real executed qty {pct(g['qty'] / ra['all']['qty'] if ra['all']['qty'] else None)}"
                     + (f"; real aggressor median {ra['aggressor_median']}" if key != "all" else ""))
        rows = []
        for i, h in enumerate(H):
            rows.append(compare(f"{h} s", g["mean_ticks"][i], g["block_se_ticks"][i],
                                [[r["adverse_move"][key]["mean_ticks"][i] for r in runs[l]] for l in labels], num))
        b = H.index(1)
        for i, h in enumerate(H):
            if h > 1:
                rows.append(compare(f"{h} s - 1 s", g["mean_ticks"][i] - g["mean_ticks"][b], None,
                                    [[r["adverse_move"][key]["mean_ticks"][i] - r["adverse_move"][key]["mean_ticks"][b] for r in runs[l]] for l in labels], num))
        lines += render(head, rows)

    j0, j1 = ra["jump_s"]
    lines += ["", f"2. Move from {j0} s to {j1} s after the execution, split by the event that changed the mid (hit side = side of the resting order;"
              " cancels and new orders can only move the mid at the best price; residual = changes across moments with one side empty)"]
    for key, name in groups:
        lines.append("")
        lines.append(name)
        g = ra[key]["jump"]
        rows = []
        tot = g["mean_ticks"][0]
        for i, part in enumerate(g["parts"]):
            row = compare(part, g["mean_ticks"][i], g["block_se_ticks"][i],
                          [[r["adverse_move"][key]["jump"]["mean_ticks"][i] for r in runs[l]] for l in labels], num)
            row.insert(2, pct(g["mean_ticks"][i] / tot) if tot else "-")
            rows.append(row)
        lines += render(head[:2] + ["real share"] + head[2:], rows)

    lines += ["", f"2b. Executions split by whether another aggressive order on the same side arrives from {j0} s to {j1} s after them", ""]
    rows = []
    for key, name in (("followed", "followed"), ("not_followed", "not followed")):
        g = ra[key]
        row = compare(f"{name}: share of executed qty", g["qty"] / ra["all"]["qty"] if ra["all"]["qty"] else None, None,
                      [[r["adverse_move"][key]["qty"] / r["adverse_move"]["all"]["qty"] for r in runs[l]] for l in labels], pct)
        rows.append(row)
        for i, h in enumerate(H):
            if h in (j0, j1):
                rows.append(compare(f"{name}: move at {h} s", g["mean_ticks"][i], g["block_se_ticks"][i],
                                    [[r["adverse_move"][key]["mean_ticks"][i] for r in runs[l]] for l in labels], num))
        rows.append(compare(f"{name}: move {j0} s to {j1} s", g["jump"]["mean_ticks"][0], g["jump"]["block_se_ticks"][0],
                            [[r["adverse_move"][key]["jump"]["mean_ticks"][0] for r in runs[l]] for l in labels], num))
        rows.append(compare(f"{name}: of which same-side trades", g["jump"]["mean_ticks"][1], g["jump"]["block_se_ticks"][1],
                            [[r["adverse_move"][key]["jump"]["mean_ticks"][1] for r in runs[l]] for l in labels], num))
    lines += render(head, rows)

    rc = real["aggressor_clustering"]
    lines += ["", "3. Next aggressive order on the same side, by time since the previous one (an aggressor = consecutive executions with one timestamp and side;"
              " same-timestamp pairs are aggressors split by another message, such as a hidden execution)", ""]
    rows = [compare("all pairs", rc["p_same"], None, [[r["aggressor_clustering"]["p_same"] for r in runs[l]] for l in labels], pct)]
    rows[0].insert(2, str(rc["aggressors"] - 1))
    for i, gb in enumerate(rc["by_gap"]):
        row = compare(gb["name"], gb["p_same"], None, [[r["aggressor_clustering"]["by_gap"][i]["p_same"] for r in runs[l]] for l in labels], pct)
        row.insert(2, str(gb["pairs"]))
        for k, l in enumerate(labels):
            row[3 + 2 * k] += f" (n {statistics.fmean(r['aggressor_clustering']['by_gap'][i]['pairs'] for r in runs[l]):.0f})"
        rows.append(row)
    lines += render(head[:2] + ["real pairs"] + head[2:], rows)

    rb = rc["bursts"]
    lines += ["", f"4. Bursts: runs of same-side aggressive orders, each less than {calibrate.BURST_GAP * 1000:g} ms after the previous"
              " (share of bursts / share of aggressive orders in bursts of that length)", ""]
    rows = [compare("bursts", rb["count"], None, [[r["aggressor_clustering"]["bursts"]["count"] for r in runs[l]] for l in labels], lambda v: f"{v:.0f}"),
            compare("mean length", rb["mean_len"], None, [[r["aggressor_clustering"]["bursts"]["mean_len"] for r in runs[l]] for l in labels], num),
            compare("longest", rb["max_len"], None, [[r["aggressor_clustering"]["bursts"]["max_len"] for r in runs[l]] for l in labels], lambda v: f"{v:.1f}")]
    for i, bk in enumerate(rb["buckets"]):
        name = f"length {bk['lo']}" if bk["lo"] == bk["hi"] else (f"length {bk['lo']}+" if bk["hi"] is None else f"length {bk['lo']}-{bk['hi']}")
        for field, tag in (("share_bursts", "bursts"), ("share_aggressors", "orders")):
            rows.append(compare(f"{name}, {tag}", bk[field], None, [[r["aggressor_clustering"]["bursts"]["buckets"][i][field] for r in runs[l]] for l in labels], pct))
    lines += render(head, rows)

    text = "\n".join(lines) + "\n"
    print()
    print(text, end="")
    out = validate.OUT / f"adverse_{a.ticker}.txt"
    out.write_text(text)
    print(f"\nwrote {out.relative_to(validate.ROOT)}")


if __name__ == "__main__":
    main()
