import argparse
import csv
import math
import os
import re
import statistics
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SIM = ROOT / "build" / ("sim.exe" if (ROOT / "build" / "sim.exe").is_file() else "sim")
OUT = ROOT / "data" / "mm"
MARKETS = (("v6", ROOT / "data" / "calib" / "MSFT.params"), ("v8", ROOT / "data" / "calib" / "MSFT_v8.params"))
SECONDS = 3600
SIGMA = "0.4004"
TICK = 0.01
ORDER = ("offset", "size", "skew", "limit", "policy", "tol", "latency", "rebate", "take_fee", "informed")
BASE = {"offset": "0", "size": "100", "skew": "0.5", "limit": "1000", "policy": "eager", "tol": "0",
        "latency": "0", "rebate": "0.0020", "take_fee": "0.0030", "informed": "0"}
NOMM = "no-mm"
BUCKETS = (("0", 0, 0), ("1-2", 1, 2), ("3-5", 3, 5), ("6-10", 6, 10), (">10", 11, None))
DELETE = ("_message.csv", "_orders.txt")

EXPERIMENTS = [
    ("A", "Quote offset", [(f"offset {k}", {"offset": str(k)}) for k in range(4)]),
    ("B", "Policy", [("eager", {})] + [(f"patient tol {t}", {"policy": "patient", "tol": str(t)}) for t in (1, 2, 3)]),
    ("C", "Inventory skew", [(f"skew {s}", {"skew": s}) for s in ("0", "0.25", "0.5", "1", "2")]),
    ("D", "Latency", [(f"latency {l} ms", {"latency": str(l)}) for l in (0, 1, 5, 20, 50, 200)]),
    ("E", "Informed flow (stress test)", [(f"f = {f}", {"informed": f}) for f in ("0", "0.4", "0.8")]),
    ("F", "Rebate tier", [("rebate $0", {"rebate": "0"}), ("rebate $0.0020 (base)", {"rebate": "0.0020"}),
                          ("rebate $0.0029 (high tier)", {"rebate": "0.0029"})]),
    ("G", "Offset x informed flow", [(f"offset {k}, f = {f}", {"offset": str(k), "informed": f})
                                     for k in range(4) for f in ("0", "0.4", "0.8")]),
]

METRICS = [
    ("net", "Net profit ($)", 2),
    ("gross", "Gross trading profit ($)", 2),
    ("spread", "Spread earned ($)", 2),
    ("invpnl", "Inventory profit ($)", 2),
    ("rebates", "Rebates ($)", 2),
    ("fees", "Fees ($)", 2),
    ("fills", "Fills per hour", 1),
    ("taker_fills", "Taker fills per hour", 1),
    ("shares", "Shares traded", 0),
    ("nps", "Net profit per share ($)", 5),
    ("nps_ticks", "Net profit per share (ticks)", 3),
    ("mk1", "Markout 1 s (ticks)", 3),
    ("mk10", "Markout 10 s (ticks)", 3),
    ("mk60", "Markout 60 s (ticks)", 3),
    ("maxinv", "Max absolute inventory", 0),
    ("maxdd", "Max drawdown ($)", 2),
    ("bg_tps", "Background trades per second", 3),
    ("moves", "Mid moves per hour", 1),
]
DECIMALS = {k: d for k, _, d in METRICS}

RE_FILLS = re.compile(r"mm: (\d+) fills \([^,]*, (\d+) as taker\), buy volume (\d+), sell volume (\d+)")
RE_INV = re.compile(r"max absolute inventory (\d+)")
RE_NET = re.compile(r"mm: net profit (-?[\d.]+) = gross trading profit (-?[\d.]+) \+ rebates earned (-?[\d.]+) - fees paid (-?[\d.]+)")
RE_TOTAL = re.compile(r"mm: total profit (-?[\d.]+)")
RE_SPREAD = re.compile(r"= spread earned (-?[\d.]+) \+ inventory profit (-?[\d.]+)")
POSITIONS = ("improves the best", "at the best", "behind the best", "side empty")
VACATED = 1.0
RE_MK = re.compile(r"1s (\S+) \(\d+ fills\) 10s (\S+) \(\d+ fills\) 60s (\S+) \(\d+ fills\)")
RE_DD = re.compile(r"max drawdown (-?[\d.]+)")
RE_MOVES = re.compile(r"sim: (\d+) mid-price moves")
RE_TRADES = re.compile(r"sim: \d+ orders, \d+ cancels, (\d+) trades")
RE_TRADE = re.compile(r"TRADE buy #(\d+) sell #(\d+) ")


def setting_params(overrides):
    p = dict(BASE)
    p.update(overrides)
    return p


def setting_name(params):
    if params is None:
        return NOMM
    diff = [f"{k}-{params[k]}" for k in ORDER if params[k] != BASE[k]]
    return "_".join(diff) if diff else "base"


def sim_args(params):
    if params is None:
        return []
    args = ["mm=1"] + [f"{k}={params[k]}" for k in ORDER]
    if float(params["informed"]) > 0:
        args.append(f"sigma={SIGMA}")
    return args


def bucket_of(ahead):
    for i, (_, lo, hi) in enumerate(BUCKETS):
        if ahead >= lo and (hi is None or ahead <= hi):
            return i
    return len(BUCKETS) - 1


def num(s):
    return None if s == "n/a" else float(s)


def level_check(prefix, mm_ahead):
    events = []
    with open(f"{prefix}_message.csv") as f:
        for line in f:
            t, typ, oid, size, price, d = line.rstrip("\n").split(",")
            events.append((float(t), int(typ), oid, int(size), int(price), d == "1"))
    added = {e[2] for e in events if e[1] == 1}
    initial = {}
    for t, typ, oid, size, price, buy in events:
        if typ in (2, 3, 4) and oid not in added:
            o = initial.setdefault(oid, [0, (buy, price)])
            o[0] += size
    start = events[0][0] if events else 0.0
    end = events[-1][0] if events else 0.0
    count = {}
    background = ({}, {})
    since = {}
    last_empty = {}
    remaining = {}
    where = {}
    watches = {}
    info = {}

    def add(oid, key, size, t, mm):
        if count.get(key, 0) == 0:
            since[key] = t
        count[key] = count.get(key, 0) + 1
        if not mm:
            side = background[0 if key[0] else 1]
            side[key[1]] = side.get(key[1], 0) + 1
        remaining[oid] = size
        where[oid] = key

    def remove(oid, t):
        key = where.pop(oid)
        remaining.pop(oid, None)
        count[key] -= 1
        if oid in info:
            info[oid]["order_life"] = t - info[oid]["t0"]
        else:
            side = background[0 if key[0] else 1]
            side[key[1]] -= 1
            if side[key[1]] == 0:
                del side[key[1]]
        if count[key] == 0:
            last_empty[key] = t
            for w in watches.pop(key, []):
                info[w]["level_life"] = t - info[w]["t0"]

    for oid, (size, key) in initial.items():
        add(oid, key, size, start, False)
        since[key] = None
    for t, typ, oid, size, price, buy in events:
        key = (buy, price)
        if typ == 1:
            if oid in mm_ahead:
                n = count.get(key, 0)
                bids, asks = background
                best = (max(bids) if bids else None) if buy else (min(asks) if asks else None)
                if best is None:
                    pos = 3
                elif price == best:
                    pos = 1
                elif (price > best) == buy:
                    pos = 0
                else:
                    pos = 2
                le = last_empty.get(key)
                info[oid] = {"t0": t, "ahead_rec": n, "pos": pos,
                             "age": (None if since.get(key) is None else t - since[key]) if n else 0.0,
                             "vacated": None if n or le is None else t - le,
                             "level_life": None, "order_life": None}
                add(oid, key, size, t, True)
                watches.setdefault(key, []).append(oid)
            else:
                add(oid, key, size, t, False)
        elif oid in where:
            if typ == 2:
                remaining[oid] -= size
            elif typ == 3:
                remove(oid, t)
            elif typ == 4:
                remaining[oid] -= size
                if remaining[oid] <= 0:
                    remove(oid, t)
    out = {}
    for oid, x in info.items():
        censored = x["level_life"] is None
        out[oid] = (mm_ahead[oid], x["ahead_rec"], x["pos"], x["age"], x["vacated"],
                    end - x["t0"] if censored else x["level_life"], censored,
                    end - x["t0"] if x["order_life"] is None else x["order_life"])
    return out


def run_job(job):
    market, params_path, name, args, seed, reuse, check = job
    folder = OUT / market / name
    folder.mkdir(parents=True, exist_ok=True)
    prefix = folder / f"s{seed:02d}"
    err_path = Path(f"{prefix}.err")
    if check or not (reuse and err_path.is_file() and Path(f"{prefix}_trades.txt").is_file()):
        cmd = [str(SIM), str(params_path), str(seed), str(SECONDS), str(prefix)] + args
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0:
            raise RuntimeError(f"sim failed: {' '.join(cmd)} (exit {p.returncode})\n{p.stderr}")
        err_path.write_text(p.stderr, encoding="utf-8")
    levels = None
    if check:
        with open(f"{prefix}_mm_orders.csv", newline="") as f:
            mm_ahead = {o["order_id"]: int(o["ahead"]) for o in csv.DictReader(f)}
        levels = level_check(prefix, mm_ahead)
    for s in DELETE:
        Path(f"{prefix}{s}").unlink(missing_ok=True)
    err = err_path.read_text(encoding="utf-8")
    r = {"market": market, "setting": name, "seed": seed}
    r["moves"] = float(RE_MOVES.search(err).group(1)) * 3600.0 / SECONDS
    total_trades = int(RE_TRADES.search(err).group(1))
    mm_ids = set()
    if args:
        with open(f"{prefix}_mm_orders.csv", newline="") as f:
            orders = list(csv.DictReader(f))
        mm_ids = {o["order_id"] for o in orders}
    background = 0
    with open(f"{prefix}_trades.txt") as f:
        for line in f:
            m = RE_TRADE.match(line)
            if m and m.group(1) not in mm_ids and m.group(2) not in mm_ids:
                background += 1
    r["total_tps"] = total_trades / SECONDS
    r["bg_tps"] = background / SECONDS
    if not args:
        return r
    fl = RE_FILLS.search(err)
    r["fills"] = int(fl.group(1)) * 3600.0 / SECONDS
    r["taker_fills"] = int(fl.group(2)) * 3600.0 / SECONDS
    r["shares"] = int(fl.group(3)) + int(fl.group(4))
    r["maxinv"] = int(RE_INV.search(err).group(1))
    m = RE_NET.search(err)
    if m:
        r["net"], r["gross"], r["rebates"], r["fees"] = (float(x) for x in m.groups())
    else:
        r["net"] = r["gross"] = float(RE_TOTAL.search(err).group(1))
        r["rebates"] = r["fees"] = 0.0
    sp = RE_SPREAD.search(err)
    r["spread"], r["invpnl"] = float(sp.group(1)), float(sp.group(2))
    r["nps"] = r["net"] / r["shares"] if r["shares"] else None
    r["nps_ticks"] = r["nps"] / TICK if r["shares"] else None
    r["mk1"], r["mk10"], r["mk60"] = (num(x) for x in RE_MK.search(err).groups())
    r["maxdd"] = float(RE_DD.search(err).group(1))
    placed = [0] * len(BUCKETS)
    order_bucket = {}
    for o in orders:
        b = bucket_of(int(o["ahead"]))
        placed[b] += 1
        order_bucket[o["order_id"]] = b
    filled_ids = [set() for _ in BUCKETS]
    fills = [0] * len(BUCKETS)
    mk = [[[0.0, 0.0, 0.0, 0] for _ in BUCKETS] for _ in range(2)]
    per_order = {}
    econ = [[0, 0.0, 0.0, 0] for _ in range(3)]
    with open(f"{prefix}_mm_fills.csv", newline="") as f:
        for row in csv.DictReader(f):
            b = bucket_of(int(row["ahead"]))
            fills[b] += 1
            per_order[row["order_id"]] = per_order.get(row["order_id"], 0) + 1
            filled_ids[b].add(row["order_id"])
            q = int(row["qty"])
            mid = float(row["mid"])
            sign = 1.0 if row["side"] == "BUY" else -1.0
            e = econ[2 if row["taker"] == "1" else (0 if int(row["ahead"]) == 0 else 1)]
            e[0] += 1
            e[1] += sign * (mid - float(row["price"])) / TICK
            if row["mid_60s"]:
                e[2] += sign * (mid - float(row["mid_60s"])) / TICK
                e[3] += 1
            for h, col in enumerate(("mid_1s", "mid_10s")):
                if row[col]:
                    x = sign * (mid - float(row[col])) / TICK
                    acc = mk[h][b]
                    acc[0] += q
                    acc[1] += q * x
                    acc[2] += q * x * x
                    acc[3] += 1
    r["queue"] = {"placed": placed, "filled": [len(s) for s in filled_ids], "fills": fills, "mk": mk}
    r["econ"] = econ
    if levels is not None:
        r["levels"] = [v + (per_order.get(oid, 0),) for oid, v in levels.items()]
    return r


def mean_se(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None, None, 0
    m = statistics.fmean(vals)
    se = statistics.stdev(vals) / math.sqrt(len(vals)) if len(vals) > 1 else 0.0
    return m, se, len(vals)


def fmt(m, se, d):
    if m is None:
        return "-"
    return f"{m:,.{d}f} ± {se:,.{d}f}"


def render_text(header, rows):
    widths = [max(len(str(r[i])) for r in [header] + rows) for i in range(len(header))]
    out = ["  ".join(str(c).ljust(widths[j]) if j == 0 else str(c).rjust(widths[j]) for j, c in enumerate(header)),
           "  ".join("-" * w for w in widths)]
    for r in rows:
        out.append("  ".join(str(c).ljust(widths[j]) if j == 0 else str(c).rjust(widths[j]) for j, c in enumerate(r)))
    return "\n".join(out)


def render_md(header, rows):
    esc = lambda c: str(c).replace("|", "\\|")
    out = ["| " + " | ".join(esc(c) for c in header) + " |", "|" + "---|" * len(header)]
    for r in rows:
        out.append("| " + " | ".join(esc(c) for c in r) + " |")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="Market-maker experiments on the v6 and v8 MSFT simulators")
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--reuse", action="store_true")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if not SIM.is_file():
        sys.exit(f"{SIM} not found; build first")
    for _, path in MARKETS:
        if not path.is_file():
            sys.exit(f"{path} not found")
    seeds = list(range(1, a.seeds + 1))
    settings = {}
    for _, _, rows in EXPERIMENTS:
        for _, ov in rows:
            p = setting_params(ov)
            settings.setdefault(setting_name(p), p)
    base_name = setting_name(BASE)
    all_settings = dict(settings)
    all_settings[NOMM] = None
    jobs = [(mk, str(path), name, sim_args(p), s, a.reuse, name == base_name) for mk, path in MARKETS for name, p in all_settings.items() for s in seeds]
    print(f"{len(settings)} distinct market-maker settings + no market maker, {len(MARKETS)} markets, {len(seeds)} seeds: "
          f"{len(jobs)} simulated hours on {a.jobs} processes", flush=True)
    t0 = time.perf_counter()
    with ProcessPoolExecutor(max_workers=a.jobs) as ex:
        results = list(ex.map(run_job, jobs, chunksize=4))
    elapsed = time.perf_counter() - t0
    print(f"Runs finished in {elapsed:.1f} s", flush=True)

    runs = {}
    for r in results:
        runs[(r["market"], r["setting"], r["seed"])] = r

    def vals(mk, name, key):
        return [runs[(mk, name, s)].get(key) for s in seeds]

    def stat(mk, name, key):
        return mean_se(vals(mk, name, key))

    def paired(mk, name, key, ref=base_name):
        return mean_se([runs[(mk, name, s)][key] - runs[(mk, ref, s)][key] for s in seeds])

    def sharpe(mk, name):
        v = vals(mk, name, "net")
        sd = statistics.stdev(v)
        return sd, (statistics.fmean(v) / sd if sd > 0 else None)

    def tails(mk, name):
        v = vals(mk, name, "net")
        return statistics.median(v), statistics.quantiles(v, n=20, method="inclusive")[0]

    csv_rows = []
    for mk, _ in MARKETS:
        for name in all_settings:
            keys = ["bg_tps", "total_tps", "moves"] if name == NOMM else [k for k, _, _ in METRICS] + ["total_tps"]
            for key in keys:
                m, se, n = stat(mk, name, key)
                csv_rows.append(["summary", "", name, mk, key, m, se, n])
            if name != NOMM:
                sd, sr = sharpe(mk, name)
                csv_rows.append(["summary", "", name, mk, "net_sd", sd, "", len(seeds)])
                csv_rows.append(["summary", "", name, mk, "net_mean_over_sd", sr, "", len(seeds)])
                med, p5 = tails(mk, name)
                csv_rows.append(["summary", "", name, mk, "net_median", med, "", len(seeds)])
                csv_rows.append(["summary", "", name, mk, "net_p5", p5, "", len(seeds)])
                for key in ("net", "fills"):
                    m, se, n = paired(mk, name, key)
                    csv_rows.append(["paired_vs_base", "", name, mk, key, m, se, n])

    text = [f"Market-maker experiments: {len(seeds)} seeds x {SECONDS} s per setting and market; "
            f"{len(jobs)} runs in {elapsed:.1f} s on {a.jobs} processes",
            "Mean ± standard error across seeds. Δ = paired difference from the baseline (same seed and market); "
            "the background diverges once the market maker starts trading, so pairing removes only part of the noise.",
            "Baseline: " + " ".join(f"{k}={BASE[k]}" for k in ORDER), ""]
    md = []

    def table(title, header, rows):
        text.append(title)
        text.append(render_text(header, rows))
        text.append("")
        md.append(f"**{title}**")
        md.append("")
        md.append(render_md(header, rows))
        md.append("")

    def two(label):
        return [f"{label} v6", f"{label} v8"]

    for code, title, rows in EXPERIMENTS:
        names = [(lbl + (" (baseline)" if setting_name(setting_params(ov)) == base_name else ""), setting_name(setting_params(ov))) for lbl, ov in rows]
        for lbl, name in names:
            for mk, _ in MARKETS:
                for key in [k for k, _, _ in METRICS]:
                    m, se, n = stat(mk, name, key)
                    csv_rows.append(["experiment", code, name, mk, key, m, se, n])
        prof = []
        act = []
        risk = []
        for lbl, name in names:
            p_row, a_row, r_row = [lbl], [lbl], [lbl]
            cells = {}
            for mk, _ in MARKETS:
                c = {}
                for key in ("net", "gross", "rebates", "fees", "fills", "shares", "nps", "nps_ticks", "mk1", "mk10", "mk60", "maxinv", "maxdd"):
                    m, se, _ = stat(mk, name, key)
                    c[key] = fmt(m, se, DECIMALS[key])
                for key, d in (("net", 2), ("fills", 1)):
                    m, se, _ = paired(mk, name, key)
                    c["d" + key] = "0" if name == base_name else fmt(m, se, d)
                sd, sr = sharpe(mk, name)
                c["sd"] = f"{sd:,.2f}"
                c["sr"] = "-" if sr is None else f"{sr:.2f}"
                med, p5 = tails(mk, name)
                c["med"] = f"{med:,.2f}"
                c["p5"] = f"{p5:,.2f}"
                cells[mk] = c
            for key in ("net", "dnet", "med", "p5", "gross", "rebates", "fees", "sd", "sr"):
                p_row += [cells[mk][key] for mk, _ in MARKETS]
            for key in ("fills", "dfills", "shares", "nps", "nps_ticks"):
                a_row += [cells[mk][key] for mk, _ in MARKETS]
            for key in ("mk1", "mk10", "mk60", "maxinv", "maxdd"):
                r_row += [cells[mk][key] for mk, _ in MARKETS]
            prof.append(p_row)
            act.append(a_row)
            risk.append(r_row)
        table(f"{code}. {title}: profit per hour ($)",
              ["Setting"] + two("Net") + two("Δ net") + two("Median net") + two("P5 net") + two("Gross") + two("Rebates") + two("Fees")
              + two("SD net") + two("Mean/SD"), prof)
        table(f"{code}. {title}: activity",
              ["Setting"] + two("Fills/h") + two("Δ fills") + two("Shares") + two("Net/share $") + two("Net/share ticks"), act)
        table(f"{code}. {title}: markouts (ticks, + = against the market maker) and risk",
              ["Setting"] + two("Markout 1 s") + two("Markout 10 s") + two("Markout 60 s") + two("Max |inv|") + two("Max drawdown $"), risk)

    cost = []
    for k in range(4):
        row = [f"offset {k}"]
        ref = setting_name(setting_params({"offset": str(k)}))
        for f in ("0.4", "0.8"):
            name = setting_name(setting_params({"offset": str(k), "informed": f}))
            for mk, _ in MARKETS:
                m, se, n = paired(mk, name, "net", ref)
                csv_rows.append(["informed_cost", "G", name, mk, "net_minus_same_offset_f0", m, se, n])
                row.append(fmt(m, se, 2))
        for f in ("0.4", "0.8"):
            name = setting_name(setting_params({"offset": str(k), "informed": f}))
            for mk, _ in MARKETS:
                m, se, n = paired(mk, name, "gross", ref)
                csv_rows.append(["informed_cost", "G", name, mk, "gross_minus_same_offset_f0", m, se, n])
                row.append(fmt(m, se, 2))
        cost.append(row)
    table("G. Cost of informed flow at each offset: paired change from f = 0 at the same offset ($ per hour)",
          ["Offset"] + two("Δ net f=0.4") + two("Δ net f=0.8") + two("Δ gross f=0.4") + two("Δ gross f=0.8"), cost)

    for cond_label, cond in (("baseline", base_name), ("informed f = 0.8", setting_name(setting_params({"informed": "0.8"})))):
        qrows = []
        pooled = {}
        for mk, _ in MARKETS:
            placed = [0] * len(BUCKETS)
            filled = [0] * len(BUCKETS)
            fills = [0] * len(BUCKETS)
            acc = [[[0.0, 0.0, 0.0, 0] for _ in BUCKETS] for _ in range(2)]
            for s in seeds:
                q = runs[(mk, cond, s)]["queue"]
                for b in range(len(BUCKETS)):
                    placed[b] += q["placed"][b]
                    filled[b] += q["filled"][b]
                    fills[b] += q["fills"][b]
                    for h in range(2):
                        for i in range(4):
                            acc[h][b][i] += q["mk"][h][b][i]
            pooled[mk] = (placed, filled, fills, acc)
        for b, (bl, _, _) in enumerate(BUCKETS):
            row = [bl]
            cols = {}
            for mk, _ in MARKETS:
                placed, filled, fills, acc = pooled[mk]
                c = {"placed": f"{placed[b]:,}", "fills": f"{fills[b]:,}",
                     "share": f"{100.0 * filled[b] / placed[b]:.1f}%" if placed[b] else "-"}
                csv_rows.append(["queue", cond_label, bl, mk, "placed_orders", placed[b], "", len(seeds)])
                csv_rows.append(["queue", cond_label, bl, mk, "filled_orders", filled[b], "", len(seeds)])
                csv_rows.append(["queue", cond_label, bl, mk, "fills", fills[b], "", len(seeds)])
                csv_rows.append(["queue", cond_label, bl, mk, "share_filled", filled[b] / placed[b] if placed[b] else None, "", len(seeds)])
                for h, hl in enumerate(("mk1", "mk10")):
                    w, wx, wxx, n = acc[h][b]
                    if w > 0:
                        m = wx / w
                        se = math.sqrt(max(wxx / w - m * m, 0.0)) / math.sqrt(n)
                        c[hl] = fmt(m, se, 3)
                        csv_rows.append(["queue", cond_label, bl, mk, hl, m, se, n])
                    else:
                        c[hl] = "-"
                cols[mk] = c
            for key in ("placed", "fills", "share", "mk1", "mk10"):
                row += [cols[mk][key] for mk, _ in MARKETS]
            qrows.append(row)
        table(f"Queue position, {cond_label}: all fills of {len(seeds)} seeds pooled, bucketed by orders ahead when placed "
              f"(markout: quantity-weighted mean ± per-fill standard error, ticks)",
              ["Orders ahead"] + two("Placed") + two("Fills") + two("Filled share") + two("Markout 1 s") + two("Markout 10 s"), qrows)

    erows = []
    econ_settings = [("eager (baseline)", {})] + [(f"patient tol {t}", {"policy": "patient", "tol": str(t)}) for t in (1, 2, 3)] + \
                    [(f"latency {l} ms", {"latency": str(l)}) for l in (1, 5, 20, 50)]
    for lbl, ov in econ_settings:
        name = setting_name(setting_params(ov))
        row = [lbl]
        cols = {}
        for mk, _ in MARKETS:
            tot = [[0, 0.0, 0.0, 0] for _ in range(3)]
            for s in seeds:
                for k in range(3):
                    for i in range(4):
                        tot[k][i] += runs[(mk, name, s)]["econ"][k][i]
            n = sum(t[0] for t in tot)
            z, j, tk = tot
            c = {"share0": f"{100.0 * z[0] / n:.1f}%", "net0": f"{z[1] / z[0] - z[2] / z[3]:+.3f}",
                 "sp1": f"{j[1] / j[0]:.3f}", "mk1": f"{j[2] / j[3]:.3f}", "net1": f"{j[1] / j[0] - j[2] / j[3]:+.3f}",
                 "taker": f"{100.0 * tk[0] / n:.1f}%"}
            for key, val in (("share_0_ahead", z[0] / n), ("spread_minus_markout60_0_ahead", z[1] / z[0] - z[2] / z[3]),
                             ("spread_1plus_ahead", j[1] / j[0]), ("markout60_1plus_ahead", j[2] / j[3]),
                             ("spread_minus_markout60_1plus_ahead", j[1] / j[0] - j[2] / j[3]), ("share_taker", tk[0] / n)):
                csv_rows.append(["fill_economics", "", name, mk, key, val, "", n])
            for key in ("spread", "invpnl"):
                m, se, _ = stat(mk, name, key)
                c[key] = fmt(m, se, 2)
            cols[mk] = c
        for key in ("share0", "net0", "sp1", "mk1", "net1", "taker", "spread", "invpnl"):
            row += [cols[mk][key] for mk, _ in MARKETS]
        erows.append(row)
    table("Per-fill economics, policy and latency: spread earned (fill price vs mid at fill) and 60 s markout, ticks per fill, "
          "passive fills split by orders ahead when placed; gross profit split into spread earned and inventory profit ($ per hour)",
          ["Setting"] + two("0-ahead share") + two("Spread - markout, 0 ahead") + two("Spread, 1+ ahead") + two("Markout 60 s, 1+ ahead")
          + two("Spread - markout, 1+ ahead") + two("Taker share") + two("Spread earned $") + two("Inventory profit $"), erows)

    lrows = []
    lcols = {}
    for mk, _ in MARKETS:
        recs = [x for s in seeds for x in runs[(mk, base_name, s)]["levels"]]
        match = sum(1 for x in recs if x[0] == x[1])
        censored = sum(1 for x in recs if x[6])
        line = (f"Level check {mk}: {len(recs):,} baseline orders; rebuilt count at the price = simulator's orders ahead for "
                f"{match:,} ({100.0 * match / len(recs):.2f}%); level still alive at the end of the hour for {censored:,}")
        text.append(line)
        md.append(line)
        md.append("")
        csv_rows.append(["level_check", "baseline", "all", mk, "ahead_match_share", match / len(recs), "", len(recs)])
        per = []
        for b, (bl, _, _) in enumerate(BUCKETS):
            fl = [x for x in recs if bucket_of(x[0]) == b for _ in range(x[8])]
            pl = [x for x in recs if bucket_of(x[0]) == b]
            n = len(fl)
            new = [x for x in fl if x[1] == 0]
            c = {"fills": f"{n:,}",
                 "new": f"{100.0 * len(new) / n:.1f}%" if n else "-",
                 "improve": f"{100.0 * sum(1 for x in fl if x[2] == 0) / n:.1f}%" if n else "-",
                 "behind": f"{100.0 * sum(1 for x in fl if x[2] == 2) / n:.1f}%" if n else "-",
                 "vacated": f"{100.0 * sum(1 for x in new if x[4] is not None and x[4] <= VACATED) / len(new):.1f}%" if new else "-",
                 "life_f": f"{statistics.median(x[5] for x in fl):.3f}" if n else "-",
                 "life_p": f"{statistics.median(x[5] for x in pl):.3f}" if pl else "-",
                 "age": "-", "olife": f"{statistics.median(x[7] for x in pl):.3f}" if pl else "-"}
            ages = [x[3] for x in fl if x[1] > 0 and x[3] is not None]
            if ages:
                c["age"] = f"{statistics.median(ages):.3f}"
            for key, val in (("fills", n), ("first_at_new_level", len(new) / n if n else None),
                             ("improves_best", sum(1 for x in fl if x[2] == 0) / n if n else None),
                             ("behind_best", sum(1 for x in fl if x[2] == 2) / n if n else None),
                             ("median_level_life_fills_s", statistics.median(x[5] for x in fl) if n else None),
                             ("median_level_life_placed_s", statistics.median(x[5] for x in pl) if pl else None),
                             ("median_level_age_s", statistics.median(ages) if ages else None),
                             ("median_order_life_placed_s", statistics.median(x[7] for x in pl) if pl else None)):
                csv_rows.append(["level_check", "baseline", bl, mk, key, val, "", len(seeds)])
            per.append(c)
        lcols[mk] = per
    for b, (bl, _, _) in enumerate(BUCKETS):
        row = [bl]
        for key in ("fills", "new", "improve", "behind", "vacated", "age", "life_f", "life_p", "olife"):
            row += [lcols[mk][b][key] for mk, _ in MARKETS]
        lrows.append(row)
    text.append("")
    table(f"Queue-position check, baseline: fills by orders ahead when placed, with the price level rebuilt from the message file "
          f"(times in seconds, medians)",
          ["Orders ahead"] + two("Fills") + two("First at empty level") + two("Improves best") + two("Behind best")
          + two(f"Emptied ≤{VACATED:g} s before") + two("Level age") + two("Level life after (fills)")
          + two("Level life after (placed)") + two("Order life (placed)"), lrows)

    irows = []
    for key, label, d in (("bg_tps", "Background trades per second", 3), ("total_tps", "All trades per second", 3), ("moves", "Mid moves per hour", 1)):
        row = [label]
        for mk, _ in MARKETS:
            m0, se0, _ = stat(mk, NOMM, key)
            m1, se1, _ = stat(mk, base_name, key)
            dm, dse, n = paired(mk, base_name, key, NOMM)
            csv_rows.append(["impact", "", base_name, mk, key + "_minus_no_mm", dm, dse, n])
            row += [fmt(m0, se0, d), fmt(m1, se1, d), fmt(dm, dse, d), f"{100.0 * dm / m0:+.1f}%"]
        irows.append(row)
    table("Market impact: no market maker vs baseline market maker (same seeds); Δ = paired difference",
          ["Statistic", "No MM v6", "Baseline MM v6", "Δ v6", "Δ% v6", "No MM v8", "Baseline MM v8", "Δ v8", "Δ% v8"], irows)

    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["section", "experiment", "setting", "market", "metric", "mean", "se", "n"])
        for r in csv_rows:
            w.writerow([("" if x is None else (f"{x:.6g}" if isinstance(x, float) else x)) for x in r])
    keys = ["market", "setting", "seed", "net", "gross", "spread", "invpnl", "rebates", "fees", "fills", "taker_fills", "shares", "nps", "nps_ticks",
            "mk1", "mk10", "mk60", "maxinv", "maxdd", "bg_tps", "total_tps", "moves"]
    with open(OUT / "runs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(keys)
        for r in results:
            w.writerow(["" if r.get(k) is None else r.get(k) for k in keys])
    (OUT / "tables.md").write_text("\n".join(md), encoding="utf-8")
    report = "\n".join(text)
    (OUT / "report.txt").write_text(report, encoding="utf-8")
    print(report)
    print(f"Wrote {OUT / 'results.csv'}, {OUT / 'runs.csv'}, {OUT / 'tables.md'}, {OUT / 'report.txt'}")
    print(f"Total time {time.perf_counter() - t0:.1f} s")


if __name__ == "__main__":
    main()
