"""mm_ablation.py [--seeds 60] [--market-seeds 20]: which part of v8 makes patient beat eager.

Runs the baseline eager market maker and patient tol 1 and tol 2 on v8, on v8
with each diagnostic switch of sim.cpp flipped alone (move_mode=split,
same_price=keep, first_piece=v6, move_react=off), on v6, and on v6 with
first_piece=queue (v6 plus v8's burst_size_first_queue lines). The switches
are diagnostics, not simulator versions (see docs/market-maker.md). Also runs
every variant without the market maker and measures its market statistics
with calibrate.py's code. Standard library only; outputs in data/mm/ablation/.
"""
import argparse
import csv
import math
import os
import statistics
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import mm_experiments as mx
import validate

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "mm" / "ablation"
V6 = ROOT / "data" / "calib" / "MSFT.params"
V8 = ROOT / "data" / "calib" / "MSFT_v8.params"
V6_QUEUE = OUT / "MSFT_v6_first_piece_queue.params"

VARIANTS = [
    ("v8", "v8 (default)", V8, []),
    ("v8_split", "v8, move_mode=split", V8, ["move_mode=split"]),
    ("v8_keep", "v8, same_price=keep", V8, ["same_price=keep"]),
    ("v8_first_v6", "v8, first_piece=v6", V8, ["first_piece=v6"]),
    ("v8_react_off", "v8, move_react=off", V8, ["move_react=off"]),
    ("v6", "v6 (default)", V6, []),
    ("v6_first_queue", "v6, first_piece=queue", V6_QUEUE, ["first_piece=queue"]),
]
POLICIES = [("eager", {}), ("patient tol 1", {"policy": "patient", "tol": "1"}), ("patient tol 2", {"policy": "patient", "tol": "2"})]
MARKET_STATS = [
    ("Spread 1 tick", "Spread 1 tick (time share)", "pct"),
    ("Price moves/h", "Price moves per hour (1-tick spread)", "num"),
    ("Reversals", "Price moves that reverse the previous move", "pct"),
    ("Best bid orders (median)", "Best bid orders median", "num"),
    ("Best bid qty (median)", "Best bid qty median", "num"),
    ("Trades/s", "Executions per s", "num"),
    ("1 s move vs resting", "Mid move vs resting, all, 1 s (ticks)", "num"),
]
LOOKUP = {label: get for label, get, _ in validate.TARGETS + validate.FLOW + validate.ADVERSE}


def write_v6_queue():
    lines = [l for l in V8.read_text().splitlines() if l.startswith("burst_size_first_queue ")]
    if len(lines) != 5:
        sys.exit(f"expected 5 burst_size_first_queue lines in {V8}, found {len(lines)}")
    OUT.mkdir(parents=True, exist_ok=True)
    text = V6.read_text()
    V6_QUEUE.write_text(text + ("" if text.endswith("\n") else "\n") + "\n".join(lines) + "\n")


def run_market(job):
    key, path, switches, seed = job
    folder = OUT / key / mx.NOMM
    folder.mkdir(parents=True, exist_ok=True)
    prefix = folder / f"s{seed:02d}"
    cmd = [str(mx.SIM), str(path), str(seed), str(validate.SECONDS), str(prefix)] + switches
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"sim failed: {' '.join(cmd)} (exit {p.returncode})\n{p.stderr}")
    r = validate.measure((prefix, "MSFT"))
    for s in ("_message.csv", "_orders.txt", "_trades.txt"):
        Path(f"{prefix}{s}").unlink(missing_ok=True)
    return key, seed, {label: LOOKUP[label](r) for _, label, _ in MARKET_STATS}


def queue_fates(job):
    # Eager run with its message file kept. Rebuilds each price level's FIFO queue (a move is a delete plus an add
    # with a new id, as the message file records it) and, for every passive fill of an order that joined an existing
    # queue, counts how the orders ahead of it at placement left before the fill (executed or pulled by a cancel or
    # move), and whether the level was empty once that timestamp's messages were done (the fill swept the level).
    key, path, switches, seed = job
    folder = OUT / key / "mechanism"
    folder.mkdir(parents=True, exist_ok=True)
    prefix = folder / f"s{seed:02d}"
    cmd = [str(mx.SIM), str(path), str(seed), str(mx.SECONDS), str(prefix)] + mx.sim_args(mx.setting_params({})) + switches
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"sim failed: {' '.join(cmd)} (exit {p.returncode})\n{p.stderr}")
    with open(f"{prefix}_mm_fills.csv", newline="") as f:
        passive = [r for r in csv.DictReader(f) if r["taker"] == "0"]
    with open(f"{prefix}_mm_orders.csv", newline="") as f:
        mm_ids = {r["order_id"] for r in csv.DictReader(f)}
    events = []
    with open(f"{prefix}_message.csv") as f:
        for line in f:
            t, typ, oid, size, price, d = line.rstrip("\n").split(",")
            events.append((t, int(typ), oid, int(size), (d == "1", int(price))))
    for s in ("_message.csv", "_orders.txt", "_trades.txt"):
        Path(f"{prefix}{s}").unlink(missing_ok=True)
    added = {e[2] for e in events if e[1] == 1}
    levels = {}
    where = {}
    remaining = {}
    for t, typ, oid, size, lv in events:
        if typ in (2, 3, 4) and oid not in added:
            if oid not in where:
                levels.setdefault(lv, {})[oid] = None
                where[oid] = lv
                remaining[oid] = 0
            remaining[oid] += size
    ahead_of = {}
    fate = {}
    out = []
    pending = []
    fill_i = 0
    stamp = None

    def leave(oid, how):
        k = where.pop(oid)
        del levels[k][oid]
        remaining.pop(oid, None)
        fate[oid] = how

    for t, typ, oid, size, lv in events + [(None, 0, "", 0, None)]:
        if t != stamp:
            for rec, k in pending:
                rec[1] = not levels.get(k)
            pending = []
            stamp = t
        if typ == 1:
            if oid in mm_ids:
                ahead_of[oid] = list(levels.get(lv, {}))
            levels.setdefault(lv, {})[oid] = None
            where[oid] = lv
            remaining[oid] = size
        elif oid in where:
            if typ == 4 and oid in mm_ids:
                row = passive[fill_i]
                fill_i += 1
                if row["order_id"] != oid or int(row["qty"]) != size:
                    raise RuntimeError(f"fill {fill_i} of {prefix} does not match the message file")
                ahead = ahead_of[oid]
                if ahead:
                    gone = [fate.get(a) for a in ahead]
                    sign = 1.0 if row["side"] == "BUY" else -1.0
                    mid = float(row["mid"])
                    rec = [len(ahead), None, gone.count("x"), gone.count("d"), sign * (mid - float(row["price"])) / mx.TICK,
                           sign * (mid - float(row["mid_1s"])) / mx.TICK if row["mid_1s"] else None,
                           sign * (mid - float(row["mid_60s"])) / mx.TICK if row["mid_60s"] else None]
                    out.append(rec)
                    pending.append((rec, where[oid]))
            if typ == 2:
                remaining[oid] -= size
            elif typ == 3:
                leave(oid, "d")
            elif typ == 4:
                remaining[oid] -= size
                if remaining[oid] <= 0:
                    leave(oid, "x")
    if fill_i != len(passive):
        raise RuntimeError(f"{prefix}: {len(passive)} passive fills, {fill_i} in the message file")
    return key, seed, out


def ratio_se(rows, num_i, den_i):
    # Pooled ratio sum(num) / sum(den) over seeds, with its standard error treating seeds as clusters.
    den = sum(r[den_i] for r in rows)
    ratio = sum(r[num_i] for r in rows) / den
    n = len(rows)
    resid = [(r[num_i] - ratio * r[den_i]) / (den / n) for r in rows]
    return ratio, resid, n


def cluster_se(resid):
    n = len(resid)
    return math.sqrt(sum(x * x for x in resid) / (n * (n - 1)))


def split_stats(rows):
    # Spread earned and 60 s markout per fill from per-seed sums [fills, spread sum, markout sum, fills with a markout].
    sp, e_sp, _ = ratio_se(rows, 1, 0)
    mk, e_mk, _ = ratio_se(rows, 2, 3)
    return sp, cluster_se(e_sp), mk, cluster_se(e_mk), sp - mk, cluster_se([a - b for a, b in zip(e_sp, e_mk)])


def fmt_market(v, kind, ref=None):
    # ref: the value whose size sets the decimals, so a standard error is shown like its mean.
    if v is None:
        return "-"
    if kind == "pct":
        return f"{100 * v:.2f}%"
    return f"{v:,.0f}" if abs(v if ref is None else ref) >= 100 else f"{v:.3f}"


def main():
    ap = argparse.ArgumentParser(description="Ablation of v8's parts for the eager vs patient market maker")
    ap.add_argument("--seeds", type=int, default=60)
    ap.add_argument("--market-seeds", type=int, default=20)
    ap.add_argument("--mechanism-seeds", type=int, default=20)
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if not mx.SIM.is_file():
        sys.exit(f"{mx.SIM} not found; build first")
    write_v6_queue()
    seeds = list(range(1, a.seeds + 1))
    mseeds = list(range(1, a.market_seeds + 1))
    jobs = []
    for key, _, path, switches in VARIANTS:
        for _, ov in POLICIES:
            p = mx.setting_params(ov)
            jobs += [(f"ablation/{key}", str(path), mx.setting_name(p), mx.sim_args(p) + switches, s, False, False) for s in seeds]
    mjobs = [(key, str(path), switches, s) for key, _, path, switches in VARIANTS for s in mseeds]
    qseeds = list(range(1, a.mechanism_seeds + 1))
    qjobs = [(key, str(path), switches, s) for key, _, path, switches in VARIANTS for s in qseeds]
    print(f"{len(VARIANTS)} variants x {len(POLICIES)} policies x {len(seeds)} seeds = {len(jobs)} market-maker runs, "
          f"{len(mjobs)} runs without the market maker and {len(qjobs)} eager runs for the queue rebuild, on {a.jobs} processes", flush=True)
    t0 = time.perf_counter()
    with ProcessPoolExecutor(max_workers=a.jobs) as ex:
        real_job = ex.submit(validate.measure_real, sorted(f for f in validate.calibrate.LOBSTER.glob("MSFT_*_message_50.csv"))[0])
        results = list(ex.map(mx.run_job, jobs, chunksize=4))
        mresults = list(ex.map(run_market, mjobs, chunksize=2))
        qresults = list(ex.map(queue_fates, qjobs, chunksize=2))
        real = real_job.result()
    elapsed = time.perf_counter() - t0
    print(f"Runs finished in {elapsed:.1f} s", flush=True)
    runs = {(r["market"].split("/")[1], r["setting"], r["seed"]): r for r in results}
    market = {(k, s): v for k, s, v in mresults}
    fates = {(k, s): v for k, s, v in qresults}
    names = [mx.setting_name(mx.setting_params(ov)) for _, ov in POLICIES]
    eager = names[0]

    text = [f"Ablation: {len(seeds)} seeds x {mx.SECONDS} s per variant and policy; market statistics without the market maker "
            f"from {len(mseeds)} seeds; {len(jobs) + len(mjobs)} runs in {elapsed:.1f} s on {a.jobs} processes",
            "Mean ± standard error across seeds; differences are paired by seed. Per-fill values pool all fills of all seeds "
            "(fills weighted equally, ticks per fill), with standard errors that treat each seed as a cluster.",
            "Market maker: " + " ".join(f"{k}={mx.BASE[k]}" for k in mx.ORDER) + " (eager), and policy=patient tol=1 or 2", ""]
    md = []
    csv_rows = []

    def table(title, header, rows):
        text.append(title)
        text.append(mx.render_text(header, rows))
        text.append("")
        md.append(f"**{title}**")
        md.append("")
        md.append(mx.render_md(header, rows))
        md.append("")

    def vals(key, name, metric):
        return [runs[(key, name, s)][metric] for s in seeds]

    def gap(key, name):
        return [runs[(key, name, s)]["net"] - runs[(key, eager, s)]["net"] for s in seeds]

    prof = []
    for key, label, _, _ in VARIANTS:
        row = [label]
        for name in names:
            m, se, n = mx.mean_se(vals(key, name, "net"))
            row.append(mx.fmt(m, se, 2))
            csv_rows.append(["net", key, name, m, se, n])
        for name in names[1:]:
            m, se, n = mx.mean_se(gap(key, name))
            row.append(mx.fmt(m, se, 2) + (" *" if abs(m) > 2 * se else ""))
            csv_rows.append(["patient_minus_eager", key, name, m, se, n])
        for name in names[1:]:
            if key == "v8":
                row.append("0")
                continue
            ref = "v6" if key.startswith("v6") else "v8"
            m, se, n = mx.mean_se([x - y for x, y in zip(gap(key, name), gap(ref, name))])
            row.append("-" if key == ref else mx.fmt(m, se, 2))
            csv_rows.append(["gap_change_vs_default", key, name, m, se, n])
        prof.append(row)
    table("Net profit ($ per hour) and paired difference patient - eager (* = more than 2 standard errors); "
          "last two columns: change of that difference from the same market's default (paired by seed)",
          ["Variant", "Net eager", "Net tol 1", "Net tol 2", "Tol 1 - eager", "Tol 2 - eager", "Change of tol 1 - eager", "Change of tol 2 - eager"], prof)

    for pi, (plabel, _) in enumerate(POLICIES):
        name = names[pi]
        erows = []
        for key, label, _, _ in VARIANTS:
            per_seed = [runs[(key, name, s)]["econ"] for s in seeds]
            join = split_stats([e[1] for e in per_seed])
            new = split_stats([e[0] for e in per_seed])
            n_all = sum(sum(x[0] for x in e) for e in per_seed)
            n_join = sum(e[1][0] for e in per_seed)
            row = [label]
            for metric, d in (("fills", 1), ("spread", 2), ("invpnl", 2), ("mk1", 3), ("mk60", 3)):
                m, se, _ = mx.mean_se(vals(key, name, metric))
                row.append(mx.fmt(m, se, d))
            row += [f"{100.0 * n_join / n_all:.1f}%", mx.fmt(join[0], join[1], 3), mx.fmt(join[2], join[3], 3),
                    f"{join[4]:+.3f} ± {join[5]:.3f}", f"{new[4]:+.3f} ± {new[5]:.3f}"]
            for metric, (m, se) in (("join_spread", join[0:2]), ("join_markout60", join[2:4]), ("join_spread_minus_markout60", join[4:6]),
                                    ("new_spread_minus_markout60", new[4:6]), ("join_share", (n_join / n_all, None))):
                csv_rows.append([metric, key, name, m, se, len(seeds)])
            erows.append(row)
        table(f"Per-fill economics, {plabel}: fills per hour, spread earned and inventory profit ($ per hour), quantity-weighted markouts "
              f"(ticks); fills that joined an existing queue (1+ ahead): share of fills, spread earned and 60 s markout (ticks per fill)",
              ["Variant", "Fills/h", "Spread earned $", "Inventory profit $", "Markout 1 s", "Markout 60 s", "Join share",
               "Join: spread", "Join: markout 60 s", "Join: spread - markout", "0 ahead: spread - markout"], erows)

    qrows = []
    for key, label, _, _ in VARIANTS:
        # Per seed: fills, orders ahead, of them pulled, fills with nothing still ahead, swept fills,
        # then for swept and other fills: count, spread sum, 60 s markout sum, fills with a 60 s markout.
        per = []
        for s in qseeds:
            recs = fates[(key, s)]
            row = [len(recs), sum(r[0] for r in recs), sum(r[3] for r in recs), sum(1 for r in recs if r[0] == r[2] + r[3]),
                   sum(1 for r in recs if r[1])]
            for swept in (True, False):
                g = [r for r in recs if r[1] == swept]
                row += [len(g), sum(r[4] for r in g), sum(r[6] for r in g if r[6] is not None), sum(1 for r in g if r[6] is not None)]
            per.append(row)
        n = sum(r[0] for r in per)
        exact = sum(r[3] for r in per) / n
        pulled, e_p, _ = ratio_se(per, 2, 1)
        swept, e_s, _ = ratio_se(per, 4, 0)
        sw = split_stats([r[5:9] for r in per])
        ot = split_stats([r[9:13] for r in per])
        fifo = key != "v8_keep"
        qrows.append([label, f"{n:,}", f"{100.0 * exact:.1f}%" if fifo else "-",
                      f"{100.0 * pulled:.1f}% ± {100.0 * cluster_se(e_p):.1f}%" if fifo else "-",
                      f"{100.0 * swept:.1f}% ± {100.0 * cluster_se(e_s):.1f}%", mx.fmt(sw[2], sw[3], 3), f"{sw[4]:+.3f} ± {sw[5]:.3f}",
                      mx.fmt(ot[2], ot[3], 3), f"{ot[4]:+.3f} ± {ot[5]:.3f}"])
        for metric, m, err in (("join_fifo_exact_share", exact, None), ("join_ahead_pulled_share", pulled, cluster_se(e_p)),
                              ("join_swept_share", swept, cluster_se(e_s)), ("join_swept_markout60", sw[2], sw[3]),
                              ("join_swept_spread_minus_markout60", sw[4], sw[5]), ("join_other_markout60", ot[2], ot[3]),
                              ("join_other_spread_minus_markout60", ot[4], ot[5])):
            csv_rows.append([metric, key, eager, m, err, len(qseeds)])
    table(f"Queue rebuild, eager, seeds 1-{len(qseeds)}: passive fills that joined an existing queue. FIFO exact = nothing rebuilt "
          f"as still ahead at the fill; pulled = share of the orders ahead at placement that left by a cancel or move (not an "
          f"execution) before the fill; swept = the level was empty after the fill's timestamp (ticks per fill; not rebuilt for "
          f"same_price=keep, whose message file writes a same-price move as a delete and an add although the order keeps its place)",
          ["Variant", "Join fills", "FIFO exact", "Ahead pulled", "Swept", "Swept: markout 60 s", "Swept: spread - markout",
           "Not swept: markout 60 s", "Not swept: spread - markout"], qrows)

    mrows = [["Real (MSFT 2012-06-21)"] + [fmt_market(LOOKUP[lbl](real), kind) for _, lbl, kind in MARKET_STATS]]
    for key, label, _, _ in VARIANTS:
        row = [label]
        for _, lbl, kind in MARKET_STATS:
            v = [market[(key, s)][lbl] for s in mseeds if market[(key, s)][lbl] is not None]
            m, se, n = mx.mean_se(v)
            row.append(f"{fmt_market(m, kind)} ± {fmt_market(se, kind, m)}")
            csv_rows.append(["market", key, lbl, m, se, n])
        mrows.append(row)
    table(f"Market statistics without the market maker ({len(mseeds)} seeds, calibrate.py's measures; depth = median orders "
          f"and shares at the best bid; 1 s move = mid move against the resting order 1 s after an execution, ticks)",
          ["Variant"] + [h for h, _, _ in MARKET_STATS], mrows)

    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "results.csv", "w", newline="", encoding="utf-8") as f:
        f.write("section,variant,setting,mean,se,n\n")
        for r in csv_rows:
            f.write(",".join("" if x is None else (f"{x:.6g}" if isinstance(x, float) else str(x)) for x in r) + "\n")
    (OUT / "tables.md").write_text("\n".join(md), encoding="utf-8")
    report = "\n".join(text)
    (OUT / "report.txt").write_text(report, encoding="utf-8")
    print(report)
    print(f"Wrote {OUT / 'results.csv'}, {OUT / 'tables.md'}, {OUT / 'report.txt'}")
    print(f"Total time {time.perf_counter() - t0:.1f} s")


if __name__ == "__main__":
    main()
