import argparse
import csv
import json
import math
import os
import re
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import mm_experiments as mx
import validate

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "mm" / "compete"
MODES = ("improve", "retreat")
SECONDS = mx.SECONDS
AGENT_KEYS = tuple(k for k in mx.ORDER if k != "informed")
BASE = {k: mx.BASE[k] for k in AGENT_KEYS}
TAGS = ("mm", "mm2")
F = "0.4"

SETTINGS = [
    ("none", "no market maker", None, None, "0"),
    ("one", "one market maker", {}, None, "0"),
    ("two", "two identical", {}, {}, "0"),
    ("lat_0_1", "latency 0 vs 1 ms", {}, {"latency": "1"}, "0"),
    ("lat_0_5", "latency 0 vs 5 ms", {}, {"latency": "5"}, "0"),
    ("lat_1_5", "latency 1 vs 5 ms", {"latency": "1"}, {"latency": "5"}, "0"),
    ("lat1_alone", "latency 1 ms alone", {"latency": "1"}, None, "0"),
    ("lat5_alone", "latency 5 ms alone", {"latency": "5"}, None, "0"),
    ("eager_patient", "eager vs patient tol 2", {}, {"policy": "patient", "tol": "2"}, "0"),
    ("patient_alone", "patient tol 2 alone", {"policy": "patient", "tol": "2"}, None, "0"),
    ("off0_off1", "offset 0 vs offset 1", {}, {"offset": "1"}, "0"),
    ("off1_alone", "offset 1 alone", {"offset": "1"}, None, "0"),
    ("none_f", "no market maker, f = 0.4", None, None, F),
    ("one_f", "one market maker, f = 0.4", {}, None, F),
    ("two_f", "two identical, f = 0.4", {}, {}, F),
    ("lat_0_1_f", "latency 0 vs 1 ms, f = 0.4", {}, {"latency": "1"}, F),
    ("lat_0_5_f", "latency 0 vs 5 ms, f = 0.4", {}, {"latency": "5"}, F),
    ("lat_1_5_f", "latency 1 vs 5 ms, f = 0.4", {"latency": "1"}, {"latency": "5"}, F),
    ("skew0", "skew 0 alone", {"skew": "0"}, None, "0"),
    ("skew0.25", "skew 0.25 alone", {"skew": "0.25"}, None, "0"),
    ("skew1", "skew 1 alone", {"skew": "1"}, None, "0"),
    ("skew2", "skew 2 alone", {"skew": "2"}, None, "0"),
]
SKEWS = (("0", "skew0"), ("0.25", "skew0.25"), ("0.5", "one"), ("1", "skew1"), ("2", "skew2"))
BY_KEY = {s[0]: s for s in SETTINGS}
MEASURED = {"none", "one", "two", "none_f", "one_f", "two_f"}
RUNAWAY = 150

MARKET = [
    ("spread1", "Spread 1 tick (time share)", "pct", 2),
    ("spread_mean", "Spread mean (ticks)", "num", 4),
    ("bid_orders", "Best bid orders median", "num", 2),
    ("bid_qty", "Best bid qty median", "num", 0),
    ("moves", "Price moves per hour (1-tick spread)", "num", 1),
    ("reversals", "Price moves that reverse the previous move", "pct", 2),
    ("mid10", "Mid change std 10 s (ticks)", "num", 3),
    ("trades", "Executions per s", "num", 3),
]
LOOKUP = {label: get for label, get, _ in validate.TARGETS + validate.FLOW}
MARKET_LABELS = {"spread1": "Spread at 1 tick (time share, %)", "spread_mean": "Mean spread (ticks)", "bid_orders": "Orders at the best bid (median)",
                 "bid_qty": "Shares at the best bid (median)", "moves": "Price moves per hour", "reversals": "Price moves that reverse (%)",
                 "mid10": "Mid change std over 10 s (ticks)", "trades": "Trades per second (all)", "bg_tps": "Trades per second (background only)"}

AGENT_METRICS = [
    ("net", "Net profit ($)", 2),
    ("gross", "Gross trading profit ($)", 2),
    ("spread", "Spread earned ($)", 2),
    ("invpnl", "Inventory profit ($)", 2),
    ("rebates", "Rebates ($)", 2),
    ("fees", "Fees ($)", 2),
    ("fills", "Fills per hour", 1),
    ("taker_fills", "Taker fills per hour", 1),
    ("shares", "Shares traded", 0),
    ("mk1", "Markout 1 s (ticks)", 3),
    ("mk10", "Markout 10 s (ticks)", 3),
    ("mk60", "Markout 60 s (ticks)", 3),
    ("maxinv", "Max absolute inventory", 0),
    ("maxdd", "Max drawdown ($)", 2),
    ("other_fills", "Fills with the other market maker", 1),
    ("other_taker", "Of which as taker", 1),
    ("mmonly_share", "Passive fills at a level without background orders (share)", 3),
    ("mmonly_mk1", "Their markout 1 s (ticks)", 3),
    ("bgl_mk1", "Markout 1 s of the other passive fills (ticks)", 3),
]
DEC = {k: d for k, _, d in AGENT_METRICS}

RE_FILLS = re.compile(r": (\d+) fills \([^,]*, (\d+) as taker\), buy volume (\d+), sell volume (\d+)")
RE_OTHER = re.compile(r": (\d+) fills with the other market maker \((\d+) shares, (\d+) as taker\)")
RE_NET = re.compile(r"net profit (-?[\d.]+) = gross trading profit (-?[\d.]+) \+ rebates earned (-?[\d.]+) - fees paid (-?[\d.]+)")
RE_SPREAD = re.compile(r"= spread earned (-?[\d.]+) \+ inventory profit (-?[\d.]+)")
RE_CROSS = re.compile(r"sim: two market makers; (\d+) trades between them \((\d+) shares\); (\d+) events triggered both with the same latency, mm2 reacted first after (\d+)")


def agent_params(ov):
    return None if ov is None else {**BASE, **ov}


def sim_args(setting, mode):
    _, _, a1, a2, f = setting
    extra = [] if mode == "improve" else [("skew_mode", mode)]
    args = []
    if a1 is not None:
        p = agent_params(a1)
        args += ["mm=1"] + [f"{k}={p[k]}" for k in AGENT_KEYS] + [f"{k}={v}" for k, v in extra]
    if a2 is not None:
        p = agent_params(a2)
        args += ["mm2=1"] + [f"mm2_{k}={p[k]}" for k in AGENT_KEYS] + [f"mm2_{k}={v}" for k, v in extra]
    if a1 is not None or float(f) > 0:
        args.append(f"informed={f}")
    if float(f) > 0:
        args.append(f"sigma={mx.SIGMA}")
    return args


def tags_of(setting):
    return TAGS[:(setting[2] is not None) + (setting[3] is not None)]


def level_split(prefix, tags):
    owner = {}
    for i, tag in enumerate(tags):
        with open(f"{prefix}_{tag}_orders.csv", newline="") as f:
            for r in csv.DictReader(f):
                owner[r["order_id"]] = i
    passive = [defaultdict(list) for _ in tags]
    for i, tag in enumerate(tags):
        with open(f"{prefix}_{tag}_fills.csv", newline="") as f:
            for r in csv.DictReader(f):
                if r["taker"] == "0":
                    passive[i][r["order_id"]].append(r)
    with open(f"{prefix}_message.csv") as f:
        events = [line.rstrip("\n").split(",") for line in f]
    added = {e[2] for e in events if e[1] == "1"}
    left = defaultdict(int)
    for t, typ, oid, size, price, d in events:
        if oid not in added:
            left[oid] += int(size)
    remaining = {}
    where = {}
    bg = defaultdict(int)
    first = {}
    for t, typ, oid, size, price, d in events:
        if oid not in added and oid not in first:
            first[oid] = (d, price)
    for oid, key in first.items():
        where[oid] = key
        remaining[oid] = left[oid]
        bg[key] += 1
    out = [[[0, 0, 0.0, 0, 0.0, 0, 0.0] for _ in range(2)] for _ in tags]
    burst = None
    snap = 0
    for t, typ, oid, size, price, d in events:
        key = (d, price)
        size = int(size)
        if typ == "1":
            where[oid] = key
            remaining[oid] = size
            if oid not in owner:
                bg[key] += 1
            continue
        if oid not in where:
            continue
        if typ == "4":
            if burst != (t, key):
                burst = (t, key)
                snap = bg[key]
            if oid in owner:
                i = owner[oid]
                rows = passive[i][oid]
                if rows:
                    r = rows.pop(0)
                    acc = out[i][0 if snap > 0 else 1]
                    q = int(r["qty"])
                    sign = 1.0 if r["side"] == "BUY" else -1.0
                    acc[0] += 1
                    acc[5] += q
                    acc[6] += q * sign * (float(r["mid"]) - float(r["price"])) / mx.TICK
                    if r["mid_1s"]:
                        acc[1] += q
                        acc[2] += q * sign * (float(r["mid"]) - float(r["mid_1s"])) / mx.TICK
                    if r["mid_60s"]:
                        acc[3] += q
                        acc[4] += q * sign * (float(r["mid"]) - float(r["mid_60s"])) / mx.TICK
        if typ in ("2", "4"):
            remaining[oid] -= size
            if remaining[oid] > 0:
                continue
        key = where.pop(oid)
        remaining.pop(oid, None)
        if oid not in owner:
            bg[key] -= 1
    return out


def mid_range(prefix):
    with open(f"{prefix}_mm_pnl.csv", newline="") as f:
        mids = [float(r["mid"]) for r in csv.DictReader(f)]
    return round((max(mids) - min(mids)) / mx.TICK) if mids else None


def parse_agent(err, tag):
    text = "\n".join(line for line in err.splitlines() if line.startswith(tag + ": "))
    r = {}
    fl = RE_FILLS.search(text)
    r["fills"] = int(fl.group(1)) * 3600.0 / SECONDS
    r["taker_fills"] = int(fl.group(2)) * 3600.0 / SECONDS
    r["shares"] = int(fl.group(3)) + int(fl.group(4))
    r["maxinv"] = int(mx.RE_INV.search(text).group(1))
    r["net"], r["gross"], r["rebates"], r["fees"] = (float(x) for x in RE_NET.search(text).groups())
    r["spread"], r["invpnl"] = (float(x) for x in RE_SPREAD.search(text).groups())
    r["mk1"], r["mk10"], r["mk60"] = (mx.num(x) for x in mx.RE_MK.search(text).groups())
    r["maxdd"] = float(mx.RE_DD.search(text).group(1))
    o = RE_OTHER.search(text)
    r["other_fills"] = int(o.group(1)) * 3600.0 / SECONDS if o else 0.0
    r["other_taker"] = int(o.group(3)) * 3600.0 / SECONDS if o else 0.0
    return r


def run_job(job):
    market, params_path, key, seed, reuse, mode = job
    setting = BY_KEY[key]
    folder = OUT / mode / market / key
    folder.mkdir(parents=True, exist_ok=True)
    prefix = folder / f"s{seed:02d}"
    cache = Path(f"{prefix}.json")
    if reuse and cache.is_file():
        r = json.loads(cache.read_text(encoding="utf-8"))
        if "range" not in r:
            r["range"] = mid_range(prefix) if tags_of(setting) else None
            cache.write_text(json.dumps(r), encoding="utf-8")
        return r
    cmd = [str(mx.SIM), str(params_path), str(seed), str(SECONDS), str(prefix)] + sim_args(setting, mode)
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"sim failed: {' '.join(cmd)} (exit {p.returncode})\n{p.stderr}")
    err = p.stderr
    Path(f"{prefix}.err").write_text(err, encoding="utf-8")
    tags = tags_of(setting)
    r = {"market": market, "setting": key, "seed": seed, "agents": {}}
    r["sim_moves"] = float(mx.RE_MOVES.search(err).group(1)) * 3600.0 / SECONDS
    r["total_tps"] = int(mx.RE_TRADES.search(err).group(1)) / SECONDS
    ids = set()
    for tag in tags:
        with open(f"{prefix}_{tag}_orders.csv", newline="") as f:
            ids |= {o["order_id"] for o in csv.DictReader(f)}
    background = 0
    with open(f"{prefix}_trades.txt") as f:
        for line in f:
            m = mx.RE_TRADE.match(line)
            if m and m.group(1) not in ids and m.group(2) not in ids:
                background += 1
    r["bg_tps"] = background / SECONDS
    c = RE_CROSS.search(err)
    r["cross_trades"] = int(c.group(1)) if c else 0
    r["order_draws"] = int(c.group(3)) if c else 0
    r["mm2_first"] = int(c.group(4)) if c else 0
    r["range"] = mid_range(prefix) if tags else None
    split = level_split(prefix, tags) if tags else []
    for i, tag in enumerate(tags):
        a = parse_agent(err, tag)
        with_bg, mm_only = split[i]
        n = with_bg[0] + mm_only[0]
        a["mmonly_share"] = mm_only[0] / n if n else None
        a["mmonly_mk1"] = mm_only[2] / mm_only[1] if mm_only[1] else None
        a["bgl_mk1"] = with_bg[2] / with_bg[1] if with_bg[1] else None
        a["mmonly_fills"] = mm_only[0]
        a["mmonly_w"] = mm_only[1:]
        a["bgl_w"] = with_bg[1:]
        r["agents"][tag] = a
    if key in MEASURED:
        m = validate.measure((prefix, "MSFT"))
        for k, label, _, _ in MARKET:
            r[k] = LOOKUP[label](m)
    for s in ("_message.csv", "_orders.txt", "_trades.txt"):
        Path(f"{prefix}{s}").unlink(missing_ok=True)
    cache.write_text(json.dumps(r), encoding="utf-8")
    return r


def p5(v):
    return statistics.quantiles(v, n=20, method="inclusive")[0]


def fmt(m, se, d, star=False):
    if m is None:
        return "-"
    s = f"{m:,.{d}f} ± {se:,.{d}f}"
    return s + (" *" if star and se is not None and abs(m) > 2 * se else "")


def load(mode, seeds):
    runs = {}
    for mk, _ in mx.MARKETS:
        for key in BY_KEY:
            for s in seeds:
                f = OUT / mode / mk / key / f"s{s:02d}.json"
                if not f.is_file():
                    return None
                runs[(mk, key, s)] = json.loads(f.read_text(encoding="utf-8"))
    return runs


def main():
    ap = argparse.ArgumentParser(description="Two competing market makers on the v6 and v8 MSFT simulators")
    ap.add_argument("--seeds", type=int, default=60)
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--skew-mode", choices=MODES, default="retreat")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if not mx.SIM.is_file():
        sys.exit(f"{mx.SIM} not found; build first")
    for _, path in mx.MARKETS:
        if not path.is_file():
            sys.exit(f"{path} not found")
    mode = a.skew_mode
    out = OUT / mode
    seeds = list(range(1, a.seeds + 1))
    jobs = [(mk, str(path), key, s, a.reuse, mode) for key in sorted(BY_KEY, key=lambda k: k not in MEASURED) for mk, path in mx.MARKETS for s in seeds]
    print(f"skew_mode={mode}: {len(SETTINGS)} settings, {len(mx.MARKETS)} markets, {len(seeds)} seeds: {len(jobs)} simulated hours on {a.jobs} processes; "
          f"market statistics measured for {len(MEASURED)} settings", flush=True)
    t0 = time.perf_counter()
    with ProcessPoolExecutor(max_workers=a.jobs) as ex:
        results = list(ex.map(run_job, jobs, chunksize=1))
    elapsed = time.perf_counter() - t0
    print(f"Runs finished in {elapsed:.1f} s", flush=True)
    runs = {(r["market"], r["setting"], r["seed"]): r for r in results}
    markets = [mk for mk, _ in mx.MARKETS]

    def av(mk, key, tag, metric, R=runs):
        return [R[(mk, key, s)]["agents"][tag][metric] for s in seeds]

    def total(mk, key, metric, R=runs):
        return [sum(R[(mk, key, s)]["agents"][t][metric] for t in tags_of(BY_KEY[key])) for s in seeds]

    def mv(mk, key, metric):
        return [runs[(mk, key, s)][metric] for s in seeds]

    def diff(x, y):
        return [None if u is None or v is None else u - v for u, v in zip(x, y)]

    def describe(v):
        w = [x for x in v if x is not None]
        m, se, n = mx.mean_se(w)
        if m is None:
            return None
        return {"mean": m, "se": se, "n": n, "median": statistics.median(w), "p5": p5(w) if len(w) > 1 else w[0]}

    csv_rows = []
    text = [f"Competing market makers, skew_mode={mode} for every market maker: {len(seeds)} seeds x {SECONDS} s per setting and market; "
            f"{len(jobs)} runs in {elapsed:.1f} s on {a.jobs} processes",
            "All seeds, no exclusions. Mean ± standard error across seeds; median and P5 (5th percentile) of hourly values. "
            "Δ = paired difference (same seed and market); * = more than 2 standard errors.",
            "Baseline for every market maker: " + " ".join(f"{k}={BASE[k]}" for k in AGENT_KEYS) + f" skew_mode={mode}; each setting changes what its name says.",
            f"Informed flow f = {F} uses sigma={mx.SIGMA} (stress test, not part of the validated simulator).", ""]
    md = []

    def table(title, header, rows):
        text.append(title)
        text.append(mx.render_text(header, rows))
        text.append("")
        md.append(f"**{title}**")
        md.append("")
        md.append(mx.render_md(header, rows))
        md.append("")

    def record(section, key, who, mk, metric, v):
        d = describe(v)
        if d:
            csv_rows.append([section, key, who, mk, metric, d["mean"], d["se"], d["n"], d["median"], d["p5"]])
        return d

    def cell(d, dec, star=False, tails=False):
        if d is None:
            return "-"
        s = fmt(d["mean"], d["se"], dec, star)
        return s + (f" ({d['median']:,.{dec}f}, {d['p5']:,.{dec}f})" if tails else "")

    alone = {}
    for key, _, a1, a2, f in SETTINGS:
        if a2 is None:
            continue
        for tag, ov in (("mm", a1), ("mm2", a2)):
            for akey, _, b1, b2, g in SETTINGS:
                if b2 is None and b1 is not None and g == f and agent_params(b1) == agent_params(ov) and (key, tag) not in alone:
                    alone[(key, tag)] = akey

    def agent_rows(entries, section):
        prof, act = [], []
        for label, key, kind, arg in entries:
            p_row, a_row = [label], [label]
            cells = {}
            for mk in markets:
                if kind == "agent":
                    get = lambda metric: av(mk, key, arg, metric)
                elif kind == "total":
                    get = lambda metric: total(mk, key, metric)
                elif kind == "mean":
                    get = lambda metric: [x / 2 for x in total(mk, key, metric)]
                else:
                    get = lambda metric: diff(av(mk, key, arg[0], metric), av(mk, key, arg[1], metric))
                who = arg if kind == "agent" else kind if kind != "diff" else f"{arg[0]}-{arg[1]}"
                c = {}
                for metric in ("net", "gross", "rebates", "fills", "taker_fills", "mk1", "mk10", "mk60", "maxinv", "other_fills", "mmonly_share", "mmonly_mk1"):
                    if kind in ("total", "mean") and metric in ("mk1", "mk10", "mk60", "maxinv", "mmonly_share", "mmonly_mk1"):
                        c[metric] = "-"
                        continue
                    if kind == "diff" and metric in ("maxinv", "other_fills", "mmonly_share", "mmonly_mk1"):
                        c[metric] = "-"
                        continue
                    d = record(section, key, who, mk, metric, get(metric))
                    c[metric] = cell(d, DEC[metric], star=kind == "diff", tails=metric == "net")
                c["dnet"] = "-"
                ref = alone.get((key, arg)) if kind == "agent" else arg if kind in ("total", "mean") else None
                if ref:
                    d = record(section, key, f"{who} minus alone", mk, "net", diff(get("net"), av(mk, ref, "mm", "net")))
                    c["dnet"] = cell(d, 2, star=True)
                cells[mk] = c
            for k in ("net", "dnet", "gross", "rebates"):
                p_row += [cells[mk][k] for mk in markets]
            for k in ("fills", "taker_fills", "other_fills", "mk1", "mk10", "mk60", "maxinv", "mmonly_share", "mmonly_mk1"):
                a_row += [cells[mk][k] for mk in markets]
            prof.append(p_row)
            act.append(a_row)
        return prof, act

    def two(label):
        return [f"{label} v6", f"{label} v8"]

    prof_header = ["Market maker"] + two("Net $ (median, P5)") + two("Δ net vs alone") + two("Gross $") + two("Rebates $")
    act_header = ["Market maker"] + two("Fills/h") + two("Taker fills/h") + two("Fills with other MM/h") + two("Markout 1 s") + two("Markout 10 s") \
        + two("Markout 60 s") + two("Max |inv|") + two("MM-only level share") + two("MM-only markout 1 s")

    def experiment(code, title, entries):
        prof, act = agent_rows(entries, code)
        table(f"{code}. {title}: profit per hour ($)", prof_header, prof)
        table(f"{code}. {title}: activity and markouts (ticks, + = against the market maker); MM-only level = passive fills at a price "
              f"with no background order when the aggressive order arrived", act_header, act)

    def h2h(key, l1, l2):
        return [(f"{l1} (mm)", key, "agent", "mm"), (f"{l2} (mm2)", key, "agent", "mm2"),
                (f"difference {l1} - {l2}", key, "diff", ("mm", "mm2")), ("total of both", key, "total", "one_f" if key.endswith("_f") else "one")]

    for suffix, flabel in (("", ""), ("_f", f", informed f = {F}")):
        code = "1" if not suffix else "5a"
        experiment(code, f"One market maker vs two identical ones{flabel}",
                   [("alone (mm)", "one" + suffix, "agent", "mm")] + h2h("two" + suffix, "first", "second")
                   + [("per market maker, mean of the two", "two" + suffix, "mean", "one" + suffix)])
        rows = []
        for metric in [k for k, _, _, _ in MARKET] + ["bg_tps"]:
            row = [MARKET_LABELS[metric]]
            scale = 100.0 if metric in ("spread1", "reversals") else 1.0
            dec = next((d for k, _, _, d in MARKET if k == metric), 3)
            for mk in markets:
                vals = {n: [x * scale for x in mv(mk, k + suffix, metric)] for n, k in (("0", "none"), ("1", "one"), ("2", "two"))}
                for n in ("0", "1", "2"):
                    row.append(cell(record(f"{code}_market", n, "market", mk, metric, vals[n]), dec))
                for x, y in (("1", "0"), ("2", "0"), ("2", "1")):
                    row.append(cell(record(f"{code}_market", f"{x}-{y}", "market", mk, metric, diff(vals[x], vals[y])), dec, star=True))
            rows.append(row)
        table(f"{code}. Market statistics with 0, 1 and 2 market makers{flabel} (calibrate.py's measures from the message file, market makers' "
              f"orders included; background trades from the trades file)",
              ["Statistic"] + [f"{c} {mk}" for mk in markets for c in ("0 MM", "1 MM", "2 MM", "Δ 1-0", "Δ 2-0", "Δ 2-1")], rows)
        code = "2" if not suffix else "5b"
        entries = []
        for key, l1, l2 in (("two", "0 ms", "0 ms"), ("lat_0_1", "0 ms", "1 ms"), ("lat_0_5", "0 ms", "5 ms"), ("lat_1_5", "1 ms", "5 ms")):
            entries += [(f"{l1} vs {l2}: {l1} (mm)", key + suffix, "agent", "mm"), (f"{l1} vs {l2}: {l2} (mm2)", key + suffix, "agent", "mm2"),
                        (f"{l1} vs {l2}: difference", key + suffix, "diff", ("mm", "mm2")), (f"{l1} vs {l2}: total", key + suffix, "total", "one" + suffix)]
        experiment(code, f"Speed race, two identical eager market makers{flabel}", entries)
        if not suffix:
            experiment("3", "Eager vs patient tol 2, head to head", [("eager alone", "one", "agent", "mm"), ("patient tol 2 alone", "patient_alone", "agent", "mm")]
                       + h2h("eager_patient", "eager", "patient tol 2"))
            experiment("4", "Offset 0 vs offset 1, head to head", [("offset 0 alone", "one", "agent", "mm"), ("offset 1 alone", "off1_alone", "agent", "mm")]
                       + h2h("off0_off1", "offset 0", "offset 1"))
    experiment("6", "Inventory skew, one market maker", [(f"skew {sk}" + (" (baseline)" if key == "one" else ""), key, "agent", "mm") for sk, key in SKEWS])

    wild = []
    for key, label, _, _, _ in SETTINGS:
        for mk in markets:
            for s in seeds:
                r = runs[(mk, key, s)]
                if (r["range"] or 0) > RUNAWAY:
                    wild.append([label, mk, s, f"{r['range']:,}"] + [f"{r['agents'][t]['net']:,.2f}" if t in r["agents"] else "-" for t in TAGS]
                                + [str(r["agents"][t]["maxinv"]) if t in r["agents"] else "-" for t in TAGS])
                    csv_rows.append(["runaway", key, "both", mk, "mid_range_ticks", r["range"], "", s, "", ""])
        if BY_KEY[key][2] is not None:
            for mk in markets:
                v = sorted(runs[(mk, key, s)]["range"] for s in seeds)
                csv_rows.append(["mid_range", key, "mm", mk, "max_ticks", v[-1], "", len(v), statistics.median(v), ""])
    table(f"Runs whose mid moved over a range of more than {RUNAWAY} ticks within the hour (range of the first market maker's per-second mid)",
          ["Setting", "Market", "Seed", "Mid range (ticks)", "Net mm $", "Net mm2 $", "Max |inv| mm", "Max |inv| mm2"], wild)

    order_rows = []
    for key in [k for k, _, a1, a2, _ in SETTINGS if a1 is not None and a2 is not None]:
        row = [BY_KEY[key][1]]
        for mk in markets:
            draws = sum(runs[(mk, key, s)]["order_draws"] for s in seeds)
            first = sum(runs[(mk, key, s)]["mm2_first"] for s in seeds)
            cross = mx.mean_se([runs[(mk, key, s)]["cross_trades"] for s in seeds])
            row += [f"{draws:,}", f"{100.0 * first / draws:.2f}%" if draws else "-", fmt(cross[0], cross[1], 1)]
            csv_rows.append(["order", key, "both", mk, "mm2_first_share", first / draws if draws else None, "", draws, "", ""])
        order_rows.append(row)
    table("Same-latency events (both market makers triggered with equal latency, order drawn at random) and trades between the two market makers per hour",
          ["Setting"] + [f"{c} {mk}" for mk in markets for c in ("Events", "mm2 first", "Trades between them")], order_rows)

    pooled = []
    for key, label in (("one", "one market maker"), ("two", "two identical"), ("one_f", f"one, f = {F}"), ("two_f", f"two identical, f = {F}")):
        row = [label]
        for mk in markets:
            n_only = n_all = 0
            w = {"mmonly_w": [0.0] * 6, "bgl_w": [0.0] * 6}
            for s in seeds:
                for tag in tags_of(BY_KEY[key]):
                    ag = runs[(mk, key, s)]["agents"][tag]
                    n_only += ag["mmonly_fills"]
                    n_all += ag["fills"] * SECONDS / 3600.0 - ag["taker_fills"] * SECONDS / 3600.0
                    for k in w:
                        for i in range(6):
                            w[k][i] += ag[k][i]
            row += [f"{n_only:,}", f"{100.0 * n_only / n_all:.1f}%" if n_all else "-",
                    f"{w['mmonly_w'][1] / w['mmonly_w'][0]:.3f}" if w["mmonly_w"][0] else "-",
                    f"{w['bgl_w'][1] / w['bgl_w'][0]:.3f}" if w["bgl_w"][0] else "-"]
            for k in ("mmonly_w", "bgl_w"):
                x = w[k]
                row.append(f"{x[5] / x[4]:.3f} - {x[3] / x[2]:.3f} = {x[5] / x[4] - x[3] / x[2]:+.3f}" if x[2] and x[4] else "-")
            csv_rows.append(["mm_only_levels", key, "pooled", mk, "share", n_only / n_all if n_all else None, "", len(seeds), "", ""])
        pooled.append(row)
    table(f"Passive fills at a price with no background order when the aggressive order arrived (only market makers there), {len(seeds)} seeds pooled; "
          f"quantity-weighted markouts and spread earned (fill price vs mid at the fill), ticks per share",
          ["Setting"] + [f"{c} {mk}" for mk in markets for c in ("MM-only fills", "Share of passive fills", "Markout 1 s, MM-only", "Markout 1 s, others",
                                                         "Spread - markout 60 s, MM-only", "Spread - markout 60 s, others")], pooled)

    both = {m: (runs if m == mode else load(m, seeds)) for m in MODES}
    if all(both.values()):
        rows = []
        for label, two_mm in (("one market maker", False), ("two market makers", True)):
            keys = [k for k, _, a1, a2, _ in SETTINGS if a1 is not None and (a2 is not None) == two_mm]
            row = [f"{label} ({len(keys) * len(seeds)} hours per market)"]
            for m in MODES:
                for mk in markets:
                    v = [both[m][(mk, k, s)]["range"] for k in keys for s in seeds]
                    n = sum(1 for x in v if x > RUNAWAY)
                    row.append(f"{n} (largest {max(v):,})")
                    csv_rows.append(["runaway_count", m, label, mk, f"hours_above_{RUNAWAY}", n, "", len(v), max(v), ""])
            rows.append(row)
        table(f"Hours with a mid range of more than {RUNAWAY} ticks, both skew modes (largest range in ticks)",
              ["Market makers"] + [f"{m} {mk}" for m in MODES for mk in markets], rows)

        comparisons = [
            ("Each of two identical - alone", lambda R, mk: diff([x / 2 for x in total(mk, "two", "net", R)], av(mk, "one", "mm", "net", R))),
            ("Total of two identical - one alone", lambda R, mk: diff(total(mk, "two", "net", R), av(mk, "one", "mm", "net", R))),
            ("Two identical, first - second", lambda R, mk: diff(av(mk, "two", "mm", "net", R), av(mk, "two", "mm2", "net", R))),
            ("Faster - slower, 0 vs 1 ms", lambda R, mk: diff(av(mk, "lat_0_1", "mm", "net", R), av(mk, "lat_0_1", "mm2", "net", R))),
            ("Faster - slower, 0 vs 5 ms", lambda R, mk: diff(av(mk, "lat_0_5", "mm", "net", R), av(mk, "lat_0_5", "mm2", "net", R))),
            ("Faster - slower, 1 vs 5 ms", lambda R, mk: diff(av(mk, "lat_1_5", "mm", "net", R), av(mk, "lat_1_5", "mm2", "net", R))),
            ("Eager - patient tol 2, head to head", lambda R, mk: diff(av(mk, "eager_patient", "mm", "net", R), av(mk, "eager_patient", "mm2", "net", R))),
            ("Eager - patient tol 2, alone", lambda R, mk: diff(av(mk, "one", "mm", "net", R), av(mk, "patient_alone", "mm", "net", R))),
            ("Offset 0 - offset 1, head to head", lambda R, mk: diff(av(mk, "off0_off1", "mm", "net", R), av(mk, "off0_off1", "mm2", "net", R))),
            ("Offset 0 - offset 1, alone", lambda R, mk: diff(av(mk, "one", "mm", "net", R), av(mk, "off1_alone", "mm", "net", R))),
            ("f = 0.4: each of two identical - alone", lambda R, mk: diff([x / 2 for x in total(mk, "two_f", "net", R)], av(mk, "one_f", "mm", "net", R))),
            ("f = 0.4: faster - slower, 0 vs 1 ms", lambda R, mk: diff(av(mk, "lat_0_1_f", "mm", "net", R), av(mk, "lat_0_1_f", "mm2", "net", R))),
            ("f = 0.4: faster - slower, 0 vs 5 ms", lambda R, mk: diff(av(mk, "lat_0_5_f", "mm", "net", R), av(mk, "lat_0_5_f", "mm2", "net", R))),
            ("f = 0.4: faster - slower, 1 vs 5 ms", lambda R, mk: diff(av(mk, "lat_1_5_f", "mm", "net", R), av(mk, "lat_1_5_f", "mm2", "net", R))),
            ("Each of two identical, net", lambda R, mk: [x / 2 for x in total(mk, "two", "net", R)]),
            ("One alone, net", lambda R, mk: av(mk, "one", "mm", "net", R)),
        ]
        rows = []
        for label, get in comparisons:
            row = [label]
            for m in MODES:
                for mk in markets:
                    d = record("modes", m, label, mk, "net", get(both[m], mk))
                    row.append(cell(d, 2, star=not label.endswith("net"), tails=True))
            rows.append(row)
        table("Competition findings in both skew modes: net profit and paired differences ($ per hour, all seeds; median, P5)",
              ["Comparison"] + [f"{m} {mk}" for m in MODES for mk in markets], rows)

        prof, act = [], []
        for sk, key in SKEWS:
            p_row, a_row = [f"skew {sk}"], [f"skew {sk}"]
            for mk in markets:
                for m in MODES:
                    p_row.append(cell(record("skew_modes", m, sk, mk, "net", av(mk, key, "mm", "net", both[m])), 2, tails=True))
                p_row.append(cell(record("skew_modes", "retreat-improve", sk, mk, "net",
                                         diff(av(mk, key, "mm", "net", both["retreat"]), av(mk, key, "mm", "net", both["improve"]))), 2, star=True))
            for metric in ("fills", "maxinv", "mk1", "mk60", "invpnl", "maxdd"):
                for mk in markets:
                    for m in MODES:
                        a_row.append(cell(record("skew_modes", m, sk, mk, metric, av(mk, key, "mm", metric, both[m])), DEC[metric]))
            prof.append(p_row)
            act.append(a_row)
        table("Inventory skew, one market maker, both skew modes: net profit ($ per hour; median, P5) and paired difference retreat - improve",
              ["Skew"] + [f"{c} {mk}" for mk in markets for c in ("Improve", "Retreat", "Δ retreat - improve")], prof)
        table("Inventory skew, one market maker, both skew modes: activity and risk (inventory profit and max drawdown in $)",
              ["Skew"] + [f"{lbl} {m} {mk}" for lbl in ("Fills/h", "Max |inv|", "Markout 1 s", "Markout 60 s", "Inventory profit", "Max drawdown")
                          for mk in markets for m in MODES], act)

    out.mkdir(parents=True, exist_ok=True)
    with open(out / "results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["section", "setting", "who", "market", "metric", "mean", "se", "n", "median", "p5"])
        for r in csv_rows:
            w.writerow([("" if x is None else (f"{x:.6g}" if isinstance(x, float) else x)) for x in r])
    keys = [k for k, _, _ in AGENT_METRICS]
    with open(out / "runs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["market", "setting", "seed", "agent"] + keys + ["bg_tps", "total_tps", "sim_moves", "cross_trades", "range"] + [k for k, _, _, _ in MARKET])
        for r in results:
            base = [r.get(k) for k in ("bg_tps", "total_tps", "sim_moves", "cross_trades", "range")] + [r.get(k) for k, _, _, _ in MARKET]
            for tag, ag in r["agents"].items():
                w.writerow([r["market"], r["setting"], r["seed"], tag] + ["" if ag.get(k) is None else ag.get(k) for k in keys] + ["" if x is None else x for x in base])
            if not r["agents"]:
                w.writerow([r["market"], r["setting"], r["seed"], ""] + [""] * len(keys) + ["" if x is None else x for x in base])
    (out / "tables.md").write_text("\n".join(md), encoding="utf-8")
    report = "\n".join(text)
    (out / "report.txt").write_text(report, encoding="utf-8")
    print(report)
    print(f"Wrote {out / 'results.csv'}, {out / 'runs.csv'}, {out / 'tables.md'}, {out / 'report.txt'}")
    print(f"Total time {time.perf_counter() - t0:.1f} s")


if __name__ == "__main__":
    main()
