"""Draw the project's figures from saved results; nothing is rerun.

    py make_figures.py            # writes docs\\figures\\*.png, prints every plotted number
    py make_figures.py --check    # also looks for each plotted number in the docs and benchmarks.md

Sources (all read, none written):
  fig1  docs/design.md, Findings 1-8 (matching time / throughput on big.txt)
  fig2  benchmarks.md, "Real data: five LOBSTER stocks (Dec 5)"
  fig3  data/sim/adverse_MSFT.txt (adverse.py), section 1, all executions
  fig4  data/mm/results.csv (mm_experiments.py --seeds 60), baseline
  fig5  data/mm/results.csv, offset x informed flow
  fig6  data/mm/compete/retreat/results.csv (mm_compete.py), speed races
  fig7  data/mm/compete/{improve,retreat}/v6/two/s46_mm{,2}_pnl.csv
  fig8  docs/design.md, Finding 10 (order latency, SPY hour and big.txt in one session)
  fig9  docs/simulator.md, validation table (v1-v8 against the real hour, 20 seeds)
  fig10 data/sim/adverse_MSFT.txt (adverse.py), section 3
  fig11 data/mm/results.csv, queue position (baseline, 60 seeds pooled)
  fig12 data/mm/compete/retreat/results.csv (mm_compete.py), skew in both skew modes
  fig13 data/mm/compete/retreat/results.csv, one vs two market makers
  fig14 data/mm/ablation/results.csv (mm_ablation.py), patient minus eager

Needs matplotlib (on Windows the `py` launcher's Python has it).
"""
import csv
import os
from decimal import ROUND_HALF_UP, Decimal
import re
import sys
import textwrap

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "docs", "figures")

# One colour per market in every figure (reference palette slots 1-3, which
# stay distinguishable for colour-blind readers); neutrals for the rest.
V6 = "#257de0"
V8 = "#f47230"
V5 = "#00b894"
REAL = "#333333"
GREY_DARK = "#4d4d4d"
GREY_LIGHT = "#a6a6a6"
TEXT2 = "#666666"

plt.rcParams.update({
    "font.size": 10,
    "axes.titlesize": 10.5,
    "axes.labelsize": 10,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.edgecolor": "#888888",
    "axes.grid": True,
    "axes.grid.axis": "y",
    "grid.color": "#e6e6e6",
    "grid.linewidth": 0.8,
    "axes.axisbelow": True,
    "xtick.color": "#444444",
    "ytick.color": "#444444",
    "legend.frameon": False,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "savefig.facecolor": "white",
    "text.parse_math": False,  # dollar signs are text
})

PLOTTED = []  # (figure, label, value as shown)


def fmt(x, nd=2, sign=False):
    """Round half up from the value as stored (11.575 -> 11.58), as the docs do."""
    d = Decimal(repr(x)).quantize(Decimal(1).scaleb(-nd), rounding=ROUND_HALF_UP)
    return f"{d:+,f}" if sign else f"{d:,f}"


def money(x):
    return ("−$" if x < 0 else "$") + fmt(abs(x))


def note(fig, label, shown):
    PLOTTED.append((fig, label, shown))


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return f.read()


def find(pattern, text, what):
    m = re.search(pattern, text, re.M)
    if not m:
        sys.exit(f"make_figures: could not find {what} (pattern {pattern!r})")
    return m


def shade(hex_colour, t):
    """Mix with white (t < 0) or black (t > 0) by |t|."""
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    target = 0 if t > 0 else 255
    a = abs(t)
    return "#%02x%02x%02x" % tuple(round(c + (target - c) * a) for c in (r, g, b))


def _wrap(fig, text, pt_per_char):
    return textwrap.fill(text, int(fig.get_figwidth() * 72 * 0.98 / pt_per_char))


def title(fig, main, sub=None):
    """Title (the finding) and a grey subtitle, wrapped to the figure; records where the axes may start."""
    h = fig.get_figheight() * 72
    main = _wrap(fig, main, 7.0)
    fig.text(0.01, 1 - 6 / h, main, ha="left", va="top", fontsize=12, fontweight="bold")
    used = 6 + 15.5 * (main.count("\n") + 1)
    if sub:
        sub = _wrap(fig, sub, 5.0)
        fig.text(0.01, 1 - (used + 4) / h, sub, ha="left", va="top", fontsize=9, color=TEXT2)
        used += 4 + 11.5 * (sub.count("\n") + 1)
    fig._top = 1 - (used + 16) / h


def footer(fig, text):
    h = fig.get_figheight() * 72
    text = _wrap(fig, text, 4.5)
    fig.text(0.01, 4 / h, text, ha="left", va="bottom", fontsize=8, color=TEXT2)
    fig._foot = (4 + 10 * (text.count("\n") + 1)) / h


def frame(fig, below, **kw):
    """Fit the axes between the title block and the footer; `below` = points for tick labels, x label, legend."""
    fig.subplots_adjust(top=fig._top, bottom=fig._foot + below / (fig.get_figheight() * 72), **kw)


def save(fig, name):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    # No Software/date metadata, so the same inputs give the same bytes.
    fig.savefig(path, dpi=110, metadata={"Software": None}, pil_kwargs={"optimize": True})
    plt.close(fig)
    print(f"wrote {os.path.relpath(path, ROOT)} ({os.path.getsize(path) / 1024:.0f} KB)")


def results_csv(path):
    with open(os.path.join(ROOT, path), newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------- figure 1

def fig1():
    doc = read("docs/design.md")
    parts = re.split(r"\*\*Finding (\d+):", doc)
    finding = {int(parts[i]): parts[i + 1] for i in range(1, len(parts), 2)}
    m = find(r"([\d,]+) lines \(([\d,]+) orders, the rest cancels\)", doc, "big.txt line and order counts")
    lines, orders = (int(x.replace(",", "")) for x in m.groups())

    def matching(n):
        m = find(r"^\| Matching(?:, normal workload)? \| ([\d.]+) s \| ([\d.]+) s \|", finding[n], f"Finding {n} matching row")
        return float(m.group(1)), float(m.group(2))

    m = find(r"^\| Throughput \| ~([\d.]+)M/sec \| ~([\d.]+)M/sec \|", finding[1], "Finding 1 throughput")
    f1_before, f1_after = (float(x) * 1e6 * lines / orders for x in m.groups())  # orders/s -> ops/s
    m = find(r"dropped from ([\d.]+) s to ([\d.]+) s", finding[3], "Finding 3 matching times")
    f3 = float(m.group(1)), float(m.group(2))

    steps = [("Baseline\n(Nov 27)", f1_before, None)]
    steps.append(("Reserve\ncapacity\n(F1)", f1_after, f1_after / f1_before))
    steps.append(("Saved iterator;\nid map holds only\nresting orders\n(F2-3)", lines / f3[1], f3[0] / f3[1]))
    for n, label in [(4, "Price-indexed\narrays\n(F4)"), (5, "Print after\nmatching\n(F5)"),
                     (6, "Node pool\n(F6)"), (7, "Order-id\narray\n(F7)"),
                     (8, "IOC, FOK,\nMODIFY added;\nfield in padding\n(F8)")]:
        before, after = matching(n)
        steps.append((label, lines / after, before / after))

    fig, ax = plt.subplots(figsize=(9.6, 5.0))
    xs = range(len(steps))
    vals = [v / 1e6 for _, v, _ in steps]
    ax.bar(xs, vals, width=0.62, color=GREY_DARK)
    for x, (_, v, ratio) in zip(xs, steps):
        txt = f"{v / 1e6:.1f}M"
        note("fig1", f"step {x} ops/s", txt)
        if ratio is not None:
            txt += f"\n×{ratio:.2f}"
            note("fig1", f"step {x} speed-up", f"{ratio:.2f}")
        ax.text(x, v / 1e6 + 0.08, txt, ha="center", va="bottom", fontsize=9)
    ax.set_xticks(list(xs), [s[0] for s in steps], fontsize=8.5)
    ax.set_ylabel("Matching throughput on big.txt\n(million operations per second)")
    ax.set_ylim(0, max(vals) * 1.2)
    ax.tick_params(axis="x", length=0)
    title(fig, "Engine throughput after each optimization, operations per second on big.txt",
          "Each bar: the build after that step, median of 5 runs, matching only (1,000,000 lines, 820,416 orders). "
          "×: speed-up over the build before it, measured in the same session.")
    footer(fig, "Note: bars come from different days, so heights carry ~10% day-to-day drift; compare the × ratios. "
                "F2-3 ratio spans two days. Baseline and F1 converted from orders/s (× 1,000,000 / 820,416). "
                "Source: docs/design.md, Findings 1-8.")
    frame(fig, 80, left=0.08, right=0.99)
    save(fig, "fig1_throughput.png")


# ---------------------------------------------------------------- figure 2

def fig2():
    b = read("benchmarks.md")
    sec = b[b.index("## Real data: five LOBSTER stocks"):]
    sec = sec[:sec.index("\n## ", 5)]
    order = find(r"Per stock, ([A-Z /]+):", sec, "stock order").group(1).split(" / ")

    def row(pattern, what):
        return dict(zip(order, (float(x) for x in find(pattern, sec, what).group(1).split(" / "))))

    num = r"([\d.]+(?: / [\d.]+){4})%"
    exact_raw = row(r"^  - Exact: " + num, "exact as given")
    oldest = row(r"Oldest-order share after: " + num, "oldest-order share after correction")
    exact = row(r"Exact after: " + num, "exact after correction")

    stocks = ["AAPL", "MSFT", "SPY", "GOOG", "INTC"]
    fig, ax = plt.subplots(figsize=(9.0, 4.8))
    w = 0.36
    series = [(exact, "IOCs replayed exactly (same resting order, quantity and price)", GREY_DARK, -w / 2),
              (oldest, "Real executions that hit the oldest live order at their price", GREY_LIGHT, w / 2)]
    for data, label, colour, dx in series:
        xs = [i + dx for i in range(len(stocks))]
        ys = [data[s] for s in stocks]
        ax.bar(xs, ys, width=w - 0.03, color=colour, label=label)
        for x, y, s in zip(xs, ys, stocks):
            ax.text(x, y + 1, f"{y:.1f}%", ha="center", va="bottom", fontsize=8.5)
            note("fig2", f"{s} {'exact' if data is exact else 'oldest'}", f"{y:.1f}")
    ax.set_xticks(range(len(stocks)), stocks)
    ax.tick_params(axis="x", length=0)
    ax.set_ylabel("Share (%)")
    ax.set_ylim(0, 112)
    ax.set_yticks(range(0, 101, 20))
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=1, fontsize=9)
    title(fig, "Where the exchange fills fewer executions from the oldest order, fewer replayed IOCs match the real trade",
          "Nasdaq, 2012-06-21; AAPL, MSFT, SPY one hour with 50 levels; GOOG, INTC the full day with 10 levels, "
          "after the 10-level correction (hindsight cancels).")
    footer(fig, f"Before the correction GOOG and INTC replay {exact_raw['GOOG']:.1f}% and {exact_raw['INTC']:.1f}% exactly. "
                "Source: benchmarks.md, Real data: five LOBSTER stocks (Dec 5).")
    note("fig2", "GOOG exact as given", f"{exact_raw['GOOG']:.1f}")
    note("fig2", "INTC exact as given", f"{exact_raw['INTC']:.1f}")
    frame(fig, 70, left=0.08, right=0.99)
    save(fig, "fig2_replay.png")


# ---------------------------------------------------------------- figure 3

def fig3():
    text = read("data/sim/adverse_MSFT.txt")
    block = text[text.index("all executions:"):]
    block = block[:block.index("\n\n")]
    header = find(r"^\s+Real\s+(.*)$", block, "adverse header").group(1)
    sims = re.findall(r"(v\d+) \(mean \+- s\.e\., (\d+) seeds\)", header)
    pm = r"([\d.-]+) \+- ([\d.]+)"
    horizons, real, sim = [], [], {name: [] for name, _ in sims}
    for line in block.splitlines():
        m = re.match(r"^(\d+) s\s+" + pm + r"((?:\s+" + pm + r"\s+[\d.-]+)+)\s*$", line)
        if not m:
            continue
        horizons.append(int(m.group(1)))
        real.append((float(m.group(2)), float(m.group(3))))
        for (name, _), (mean, se) in zip(sims, re.findall(pm, m.group(4))):
            sim[name].append((float(mean), float(se)))
    if horizons != [0, 1, 5, 10, 30, 60]:
        sys.exit(f"make_figures: unexpected horizons {horizons}")

    colours = {"v5": V5, "v6": V6, "v8": V8}
    markers = {"v5": "s", "v6": "o", "v8": "^"}
    fig, ax = plt.subplots(figsize=(9.0, 4.9))
    xs = list(range(len(horizons)))
    lines = [("Real MSFT (± 2 block s.e., 300 s blocks)", real, REAL, "D", -0.12)]
    for k, (name, n) in enumerate(sims):
        lines.append((f"{name} (mean of {n} seeds ± 2 s.e.)", sim[name], colours[name], markers[name], -0.04 + 0.08 * k))
    for label, pts, colour, marker, dx in lines:
        ax.errorbar([x + dx for x in xs], [p[0] for p in pts], yerr=[2 * p[1] for p in pts],
                    color=colour, marker=marker, markersize=6, linewidth=2, capsize=3, elinewidth=1.2, label=label)
        tag = label.split(" (")[0]
        for h, p in zip(horizons, pts):
            note("fig3", f"{tag} {h}s", f"{p[0]:.3f} ± {p[1]:.3f}")
    ax.set_xticks(xs, [f"{h} s" for h in horizons])
    ax.set_xlabel("Time after the execution (uneven spacing)")
    ax.set_ylabel("Mid move against the resting order\n(ticks of $0.01, quantity-weighted)")
    ax.set_ylim(0, None)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.17), ncol=2, fontsize=9)
    r1, s1 = real[1][0], {name: sim[name][1][0] for name, _ in sims}
    title(fig, f"Within 1 s of a trade the real MSFT mid moves {r1:.2f} ticks against the resting order; "
               f"v6 reaches {s1['v6']:.2f}, v8 {s1['v8']:.2f}, v5 {s1['v5']:.2f}",
          "All visible executions from 60 s after the start to 60 s before the end; + = against the resting order.")
    footer(fig, "Real s.e.: jackknife over 300 s blocks of the one real hour. Source: data/sim/adverse_MSFT.txt (adverse.py).")
    frame(fig, 84, left=0.1, right=0.99)
    save(fig, "fig3_adverse.png")


# ---------------------------------------------------------------- figures 4 and 5

def mm_summary():
    out = {}
    for r in results_csv("data/mm/results.csv"):
        if r["section"] == "summary" and r["se"]:  # rows without a s.e. (SD, median, P5) are not plotted
            out[(r["setting"], r["market"], r["metric"])] = (float(r["mean"]), float(r["se"]), int(r["n"]))
    return out


def fig4():
    s = mm_summary()
    parts = [("Spread earned", "spread", 1), ("Inventory profit", "invpnl", 1), ("Rebates earned", "rebates", 1),
             ("Fees paid (subtracted)", "fees", -1), ("Net profit", "net", 1)]
    fig, ax = plt.subplots(figsize=(9.0, 4.9))
    w = 0.36
    n = s[("base", "v6", "net")][2]
    for market, colour, dx in [("v6", V6, -w / 2), ("v8", V8, w / 2)]:
        xs = [i + dx for i in range(len(parts))]
        means = [sign * s[("base", market, key)][0] for _, key, sign in parts]
        ses = [s[("base", market, key)][1] for _, key, _ in parts]
        ax.bar(xs, means, width=w - 0.03, color=colour, label=market,
               yerr=[2 * e for e in ses], capsize=3, error_kw={"elinewidth": 1.2, "ecolor": "#333333"})
        for x, m, e, (name, _, _) in zip(xs, means, ses, parts):
            y = m + 2 * e + 6 if m >= 0 else m - 2 * e - 6
            ax.text(x, y, (fmt(m, sign=True).replace("-", "−")) if m else "0", ha="center", va="bottom" if m >= 0 else "top", fontsize=8.5)
            note("fig4", f"{market} {name}", f"{fmt(abs(m))} ± {fmt(e)}")
    ax.axhline(0, color="#888888", linewidth=0.8)
    ax.set_xticks(range(len(parts)), [p[0] for p in parts])
    ax.tick_params(axis="x", length=0)
    ax.set_ylabel("Dollars per simulated hour")
    ax.set_ylim(-365, 290)
    ax.legend(loc="lower right", fontsize=9, title="Market", title_fontsize=9)
    v6, v8 = (s[("base", m, "net")][0] for m in ("v6", "v8"))
    r6, r8 = (s[("base", m, "rebates")][0] for m in ("v6", "v8"))
    title(fig, f"The inventory loss eats most of the spread earned; the rebate is ${fmt(r6)} of v6's ${fmt(v6)} "
               f"and more than all of v8's ${fmt(v8)}",
          f"Baseline market maker (offset 0, eager, skew 0.5, base rebate $0.0020, take fee $0.0030); "
          f"mean of {n} one-hour seeds ± 2 s.e.")
    footer(fig, "Net = spread earned + inventory profit + rebates − fees. The eager market maker never takes liquidity, "
                "so it pays no fees. Source: data/mm/results.csv (mm_experiments.py --seeds 60).")
    frame(fig, 26, left=0.09, right=0.99)
    save(fig, "fig4_profit_decomposition.png")


def fig5():
    s = mm_summary()

    def setting(offset, f):
        if offset == 0:
            return "base" if f == 0 else f"informed-{f}"
        return f"offset-{offset}" + ("" if f == 0 else f"_informed-{f}")

    fs = [0, 0.4, 0.8]
    offsets = [0, 1, 2, 3]
    styles = {0: (-0.45, "o"), 0.4: (0.0, "s"), 0.8: (0.45, "^")}
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 4.9), sharey=True)
    n = s[("base", "v6", "net")][2]
    best = {}
    for ax, (market, colour) in zip(axes, [("v6", V6), ("v8", V8)]):
        for k, f in enumerate(fs):
            t, marker = styles[f]
            c = shade(colour, t)
            pts = [s[(setting(o, f), market, "net")] for o in offsets]
            xs = [o + (k - 1) * 0.07 for o in offsets]
            ax.errorbar(xs, [p[0] for p in pts], yerr=[2 * p[1] for p in pts], color=c, marker=marker,
                        markersize=6.5, linewidth=2, capsize=3, elinewidth=1.2, label=f"f = {f}")
            b = max(range(len(offsets)), key=lambda i: pts[i][0])
            best[(market, f)] = offsets[b]
            ax.plot([xs[b]], [pts[b][0]], marker=marker, markersize=12, markerfacecolor="none",
                    markeredgecolor="#222222", markeredgewidth=1.3, linestyle="none")
            ax.text(xs[0] - 0.12, pts[0][0], f"f = {f}", ha="right", va="center", fontsize=9)
            for o, p in zip(offsets, pts):
                note("fig5", f"{market} offset {o} f {f}", f"{fmt(p[0])} ± {fmt(p[1])}")
        ax.axhline(0, color="#888888", linewidth=0.8)
        ax.set_xticks(offsets)
        ax.set_xlim(-0.75, 3.3)
        ax.set_xlabel("Quote offset from the best price (ticks)")
        ax.set_title(f"{market}", loc="left", fontweight="bold", color=colour)
        ax.legend(loc="upper right", fontsize=9, title="Informed flow", title_fontsize=9)
    axes[0].set_ylabel("Net profit (dollars per simulated hour)")
    b = {f: sorted({best[(m, f)] for m in ("v6", "v8")}) for f in fs}
    span = lambda v: "-".join(str(x) for x in v) if len(v) > 1 else str(v[0])  # noqa: E731
    title(fig, f"The best quote offset widens with informed flow: {span(b[0])} ticks at f = 0, "
               f"{span(b[0.8])} ticks at f = 0.8",
          f"Mean of {n} one-hour seeds ± 2 s.e.; ringed marker = best offset by mean for that f. "
          "f = share of aggressive orders that are informed (stress test).")
    footer(fig, "Differences within 2 s.e.: v8 at f = 0.8, offset 2 vs 3. Source: data/mm/results.csv (mm_experiments.py --seeds 60), experiment G.")
    frame(fig, 44, left=0.08, right=0.99, wspace=0.08)
    save(fig, "fig5_offset_informed.png")


# ---------------------------------------------------------------- figure 6

def fig6():
    rows = results_csv("data/mm/compete/retreat/results.csv")
    d = {(r["setting"], r["market"]): (float(r["mean"]), float(r["se"]), int(r["n"]))
         for r in rows if r["who"] == "mm-mm2" and r["metric"] == "net"}
    pairs = [("two", "0 vs 0 ms\n(equal)"), ("lat_0_1", "0 vs 1 ms"), ("lat_0_5", "0 vs 5 ms"), ("lat_1_5", "1 vs 5 ms")]
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 4.9), sharey=True)
    w = 0.36
    n = d[("two", "v6")][2]
    for ax, (suffix, name) in zip(axes, [("", "No informed flow"), ("_f", "Informed flow f = 0.4")]):
        for market, colour, dx in [("v6", V6, -w / 2), ("v8", V8, w / 2)]:
            xs = [i + dx for i in range(len(pairs))]
            pts = [d[(p + suffix, market)] for p, _ in pairs]
            ax.bar(xs, [p[0] for p in pts], width=w - 0.03, color=colour, label=market,
                   yerr=[2 * p[1] for p in pts], capsize=3, error_kw={"elinewidth": 1.2, "ecolor": "#333333"})
            for x, p, (key, _) in zip(xs, pts, pairs):
                top = p[0] + 2 * p[1] if p[0] >= 0 else p[0] - 2 * p[1]
                ax.text(x, top + (0.4 if p[0] >= 0 else -0.4), fmt(p[0], sign=True).replace("-", "−"), ha="center",
                        va="bottom" if p[0] >= 0 else "top", fontsize=8.5)
                note("fig6", f"{market} {key}{suffix}", f"{fmt(p[0])} ± {fmt(p[1])}")
        ax.axhline(0, color="#888888", linewidth=0.8)
        ax.set_xticks(range(len(pairs)), [p[1] for p in pairs])
        ax.tick_params(axis="x", length=0)
        ax.set_xlabel("Latencies of the two market makers (faster vs slower)")
        ax.set_title(name, loc="left", fontweight="bold")
    axes[0].set_ylabel("Net profit, faster minus slower\n(dollars per simulated hour)")
    axes[0].set_ylim(-6.5, 24)
    axes[1].legend(loc="upper left", fontsize=9, title="Market", title_fontsize=9)
    title(fig, "The faster market maker wins every speed race, by about twice as much on v8; with equal latency neither wins",
          f"Two identical eager market makers, retreat skew mode; paired difference on the same seed, "
          f"mean of {n} one-hour seeds ± 2 s.e. For 0 vs 0 ms: first minus second.")
    footer(fig, "Source: data/mm/compete/retreat/results.csv (mm_compete.py).")
    frame(fig, 52, left=0.09, right=0.99, wspace=0.06)
    save(fig, "fig6_speed_race.png")


# ---------------------------------------------------------------- figure 7

def pnl(mode, who):
    path = f"data/mm/compete/{mode}/v6/two/s46_{who}_pnl.csv"
    rows = results_csv(path)
    t = [(float(r["time"]) - 34200) / 60 for r in rows]
    return t, [float(r["mid"]) for r in rows], [int(r["inventory"]) for r in rows], float(rows[-1]["profit"])


def fig7():
    fig, axes = plt.subplots(2, 2, figsize=(9.6, 5.6), sharex=True, sharey="row",
                             gridspec_kw={"height_ratios": [1.25, 1]})
    MM1, MM2 = GREY_DARK, V5
    ranges = {}
    t, mid, _, _ = pnl("improve", "mm")
    # The runaway: from the last second before the first one-second rise of more than 25 ticks
    # to the first second after which the mid stays unchanged for 10 s.
    # Walk back over the seconds of uninterrupted rise just before it.
    start = next(i for i in range(1, len(mid)) if mid[i] - mid[i - 1] > 0.25)
    while start > 1 and mid[start - 2] < mid[start - 1]:
        start -= 1
    end = next(i for i in range(start, len(mid) - 10) if len(set(mid[i:i + 11])) == 1)
    pre, post = mid[start - 1], mid[end]
    jump_s = round((t[end] - t[start - 1]) * 60)
    note("fig7", "improve runaway from/to $", f"{fmt(pre)}-{fmt(post)}")
    note("fig7", "improve runaway duration s", f"{jump_s}")
    note("fig7", "improve runaway minute", f"{t[start]:.1f}")
    for col, mode in enumerate(["improve", "retreat"]):
        t, mid, inv1, p1 = pnl(mode, "mm")
        _, _, inv2, p2 = pnl(mode, "mm2")
        top, bot = axes[0][col], axes[1][col]
        top.plot(t, mid, color=V6, linewidth=1.6)
        bot.plot(t, inv1, color=MM1, linewidth=1.2, label=f"market maker 1 (net {money(p1)} for the hour)")
        bot.plot(t, inv2, color=MM2, linewidth=1.2, label=f"market maker 2 (net {money(p2)} for the hour)")
        bot.axhline(0, color="#888888", linewidth=0.8)
        top.set_title(f"{mode} mode", loc="left", fontweight="bold")
        bot.legend(loc="lower left", fontsize=8.5)
        bot.set_xlabel("Minutes after 9:30 (simulated)")
        bot.set_xlim(0, 60)
        bot.set_xticks(range(0, 61, 10))
        ranges[mode] = (min(mid), max(mid))
        note("fig7", f"{mode} net mm/mm2", f"{fmt(p1)} / {fmt(p2)}")
    axes[0][0].set_ylabel("Mid price ($)")
    axes[1][0].set_ylabel("Inventory (shares)")
    axes[1][0].set_ylim(-1100, 1100)
    rlo, rhi = ranges["retreat"]
    rticks = round((rhi - rlo) * 100)
    note("fig7", "retreat mid range ticks", f"{rticks}")
    title(fig, f"Improve mode: two identical market makers, both short, chase each other's bids and the price jumps "
               f"from ${fmt(pre)} to ${fmt(post)} in about {jump_s} s; in retreat mode it stays within {rticks} ticks",
          "v6, seed 46, the same hour in both modes; two baseline eager market makers at 0 ms. "
          "Mid = market maker 1's reference mid, sampled once per simulated second.")
    footer(fig, "Source: data/mm/compete/{improve,retreat}/v6/two/s46_mm_pnl.csv and s46_mm2_pnl.csv (mm_compete.py).")
    frame(fig, 34, left=0.09, right=0.99, hspace=0.12, wspace=0.06)
    save(fig, "fig7_runaway.png")


# ---------------------------------------------------------------- figure 8

def md_table(text, first_header, what):
    """Rows of the Markdown table whose header starts with `first_header`: {first cell: [other cells]}."""
    start = find(r"^\| " + re.escape(first_header) + r" \|.*$", text, what).start()
    rows = {}
    for line in text[start:].splitlines()[2:]:
        if not line.startswith("|"):
            break
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        rows[cells[0]] = cells[1:]
    header = [c.strip() for c in text[start:].splitlines()[0].strip().strip("|").split("|")][1:]
    return header, rows


def fig8():
    doc = read("docs/design.md")
    sec = doc[doc.index("**Finding 10:"):]
    header, rows = md_table(sec, "Measure", "Finding 10 table")
    cols = {"SPY hour": header.index("SPY hour"), "big.txt": header.index("Synthetic (`big.txt`)")}
    pct = ["P50", "P99", "P99.9"]

    def lat(name):
        m = find(r"^([\d.]+) / ([\d.]+) / ([\d.]+) µs$", rows["Order P50 / P99 / P99.9"][cols[name]], f"{name} order latency")
        return [float(x) for x in m.groups()]

    data = {name: lat(name) for name in cols}
    fig, ax = plt.subplots(figsize=(8.4, 4.4))
    w = 0.36
    series = [("big.txt (synthetic, 1,000,000 lines, 18% cancels)", "big.txt", GREY_DARK, -w / 2),
              ("Real SPY hour (1,153,282 lines, 47% cancels)", "SPY hour", GREY_LIGHT, w / 2)]
    for label, key, colour, dx in series:
        xs = [i + dx for i in range(len(pct))]
        ax.bar(xs, data[key], width=w - 0.03, color=colour, label=label)
        for x, y, p in zip(xs, data[key], pct):
            ax.text(x, y + 0.012, f"{y:.1f} µs", ha="center", va="bottom", fontsize=9)
            note("fig8", f"{key} order {p}", f"{y:.1f}")
    ax.set_xticks(range(len(pct)), [f"{p}\n(percentile)" for p in pct])
    ax.tick_params(axis="x", length=0)
    ax.set_ylabel("Latency per order (microseconds)")
    ax.set_ylim(0, 0.75)
    ax.legend(loc="upper left", fontsize=9)
    title(fig, f"Order latency stays under 1 µs at P99.9: {data['big.txt'][2]:.1f} µs on big.txt, "
               f"{data['SPY hour'][2]:.1f} µs on the real SPY hour",
          "Each order timed on its own (std::chrono::steady_clock), matching only; median of 5 runs, both files "
          "run interleaved in one session. Single-threaded, AMD Ryzen 7 7435HS, g++ -O2.")
    footer(fig, "The Windows clock ticks about every 100 ns, so values are rounded to 0.1 µs; with 5 runs no standard "
                "error is given. SPY's book is small (at most 705 resting orders), so it stays in cache. "
                "Source: docs/design.md, Finding 10.")
    frame(fig, 40, left=0.09, right=0.99)
    save(fig, "fig8_latency.png")


# ---------------------------------------------------------------- figure 9

def fig9():
    doc = read("docs/simulator.md")
    header, rows = md_table(doc, "Statistic", "validation table")
    versions = header[1:]
    if versions != [f"v{i}" for i in range(1, 9)]:
        sys.exit(f"make_figures: unexpected versions {versions}")

    def cell(s):
        if s == "-":
            return None
        m = find(r"^([\d,.]+)%?(?: ± ([\d,.]+)%?)?$", s, f"cell {s!r}")
        return float(m.group(1).replace(",", "")), float((m.group(2) or "0").replace(",", ""))

    # (row in the table, panel title, unit for the real value, acceptance band in the row's units or None, rule part)
    stats = [("Spread at 1 tick (share of time)", "Spread at 1 tick", "%", (90, None), "≥ 90% (part 1)"),
             ("Mid-price std over 10 s (ticks)", "Mid-price std over 10 s", " ticks", "x2", "½ to 2 × real (part 2)"),
             ("Mid move against a resting order 1 s after it trades (ticks)", "Move against a resting order, 1 s",
              " ticks", (0.59, 1.34), "0.59-1.34 (part 3)"),
             ("Price moves per hour (at a 1-tick spread)", "Price moves per hour", "", (236, 944), "236-944 (part 4)"),
             ("Price moves that reverse the previous move", "Moves that reverse the previous move", "%", None, None),
             ("Orders at the best bid, median", "Orders at the best bid (median)", "", None, None)]
    fig, axes = plt.subplots(2, 3, figsize=(10.2, 7.0), sharex=True)
    xs = list(range(1, 9))
    colours = {"v5": V5, "v6": V6, "v8": V8}
    for ax, (row, name, unit, band, rule) in zip(axes.flat, stats):
        cells = rows[row]
        real = cell(cells[0])[0]
        vals = [cell(c) for c in cells[1:]]
        ratio = [v[0] / real if v else float("nan") for v in vals]
        ax.axhline(1, color=REAL, linewidth=1, linestyle=(0, (4, 3)))
        if band == "x2":
            lo, hi = 0.5, 2.0
        elif band:
            lo = band[0] / real
            hi = band[1] / real if band[1] else 1e9
        if band:
            ax.axhspan(lo, hi, color="#e8f0e8", zorder=0, label="acceptance band")
        ax.plot(xs, ratio, color=GREY_LIGHT, linewidth=1.4, zorder=2)
        for x, v, ver in zip(xs, vals, versions):
            if not v:
                continue
            r, e = v[0] / real, v[1] / real
            low = min(2 * e, r * 0.95)  # keep the bar above zero on the log axis
            ax.errorbar([x], [r], yerr=[[low], [2 * e]], color=colours.get(ver, GREY_DARK), marker="o",
                        markersize=6.5 if ver in colours else 5, capsize=2.5, elinewidth=1.1, zorder=3)
            note("fig9", f"{name} {ver}", cells[1 + versions.index(ver)])
        ax.set_yscale("log")
        finite = [r for r in ratio if r == r]
        ymin, ymax = min(finite + [1]), max(finite + [1])
        if band and hi < 1e9:
            ymax = max(ymax, hi)
        if band:
            ymin = min(ymin, lo)
        ax.set_ylim(ymin / 1.6, ymax * 1.6)
        lo_y, hi_y = ax.get_ylim()
        ticks = [t * 10 ** k for k in range(-3, 2) for t in (1, 2, 5) if lo_y <= t * 10 ** k <= hi_y]
        ax.yaxis.set_major_locator(matplotlib.ticker.FixedLocator(ticks))
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda y, _: f"{y:g}"))
        ax.yaxis.set_minor_locator(matplotlib.ticker.NullLocator())
        ax.set_title(name, loc="left", fontsize=9.5, fontweight="bold", pad=17)
        ax.text(0, 1.02, f"real {real:g}{unit}; " + (f"band: {rule}" if rule else "no acceptance limit"),
                transform=ax.transAxes, fontsize=8.5, color=TEXT2, ha="left", va="bottom")
        ax.set_xticks(xs, [f"v{x}" for x in xs])
        ax.set_xlim(0.5, 8.5)
    for ax in axes[:, 0]:
        ax.set_ylabel("Simulated ÷ real (log scale)")
    for ax in axes[1]:
        ax.set_xlabel("Simulator version")
    title(fig, "Only v6 is inside all four acceptance bands; every version reverses too many price moves, "
               "and v7's double counting froze the price",
          "Each statistic as simulated ÷ real (dashed line = real), mean of 20 one-hour seeds ± 2 s.e. (s.e. ÷ real). "
          "Green band: the acceptance rule, fixed before the runs it judged. Missing points were not measured for that version. "
          "v5 green, v6 blue, v8 orange.")
    footer(fig, "Parts 1-2 were fixed before v3 (v1-v2 scored in hindsight), part 3 before v6, part 4 before v7; v8 was judged "
                "with part 4 as 240-960 moves per hour and fails part 3 (0.566). Source: docs/simulator.md, validation table.")
    fig._top -= 30 / (fig.get_figheight() * 72)  # room for the two-line panel titles
    frame(fig, 34, left=0.07, right=0.99, hspace=0.42, wspace=0.22)
    save(fig, "fig9_versions.png")


# ---------------------------------------------------------------- figure 10

def fig10():
    text = read("data/sim/adverse_MSFT.txt")
    block = text[text.index("3. Next aggressive order on the same side"):]
    block = block[:block.index("\n4. ")]
    header = find(r"^\s+Real\s+real pairs\s+(.*)$", block, "clustering header").group(1)
    sims = re.findall(r"(v\d+) \(mean \+- s\.e\., (\d+) seeds\)", header)
    gaps = ["0-1 ms", "1-10 ms", "10-100 ms", "100 ms-1 s", "> 1 s"]
    pm = r"([\d.]+)% \+- ([\d.]+)% \(n (\d+)\)"
    real, pairs, sim = [], [], {name: [] for name, _ in sims}
    for gap in gaps:
        line = find(r"^" + re.escape(gap) + r"\s+([\d.]+)%\s+(\d+)\s+(.*)$", block, f"clustering row {gap}")
        real.append(float(line.group(1)))
        pairs.append(int(line.group(2)))
        for (name, _), (mean, se, n) in zip(sims, re.findall(pm, line.group(3))):
            sim[name].append((float(mean), float(se), int(n)))
    nseeds = dict(sims)["v6"]
    fig, ax = plt.subplots(figsize=(9.0, 4.9))
    xs = list(range(len(gaps)))
    ax.plot(xs, real, color=REAL, marker="D", markersize=6.5, linewidth=2.2, label="Real MSFT (one hour; pairs per gap below)")
    for x, r, n in zip(xs, real, pairs):
        # placed where neither line passes: below the point while v6 is above it, above it once v6 is below
        above, left = x >= 3, x == 1
        ax.text(x + (-0.08 if left else 0.08), r + (1.5 if above else -2.0), f"{r:.1f}%", ha="right" if left else "left",
                va="bottom" if above else "top", fontsize=8.5, color=REAL)
        note("fig10", f"real {gaps[x]}", f"{r:.1f}")
    for name, colour, marker, dx in [("v5", V5, "s", -0.05), ("v6", V6, "o", 0.05)]:
        pts = sim[name]
        ax.errorbar([x + dx for x in xs], [p[0] for p in pts], yerr=[2 * p[1] for p in pts], color=colour, marker=marker,
                    markersize=6, linewidth=2, capsize=3, elinewidth=1.2,
                    label=f"{name} (mean of {nseeds} seeds ± 2 s.e.)")
        for x, p in zip(xs, pts):
            note("fig10", f"{name} {gaps[x]}", f"{p[0]:.1f} ± {p[1]:.1f}")
    ax.axhline(50, color="#888888", linewidth=0.8, linestyle=(0, (4, 3)))
    ax.text(1.5, 49.2, "50% = no clustering", ha="center", va="top", fontsize=8.5, color=TEXT2)
    ax.set_xticks(xs, [f"{g}\n({n} real pairs)" for g, n in zip(gaps, pairs)])
    ax.set_xlabel("Time since the previous aggressive order")
    ax.set_ylabel("Next aggressive order on the same side (%)")
    ax.set_ylim(40, 105)
    ax.set_xlim(-0.3, 4.45)
    ax.legend(loc="upper right", fontsize=9)
    v6 = sim["v6"]
    title(fig, f"Real aggressive orders cluster on one side for up to a second; v6's sliced parent orders cluster "
               f"below 100 ms (too strongly) but not beyond, v5 hardly at all",
          "Probability that the next aggressive order is on the same side as the previous one, by the gap between them. "
          "An aggressive order = consecutive executions with one timestamp and side.")
    footer(fig, f"v5 has few short gaps (on average {sim['v5'][0][2]} pairs per seed under 1 ms, against {v6[0][2]} for v6), "
                "hence its wide bar there. Real has no standard error in the saved report. "
                "Source: data/sim/adverse_MSFT.txt (adverse.py), section 3.")
    frame(fig, 58, left=0.08, right=0.99)
    save(fig, "fig10_clustering.png")


# ---------------------------------------------------------------- figure 11

def fig11():
    q = {}
    for r in results_csv("data/mm/results.csv"):
        if r["section"] == "queue" and r["experiment"] == "baseline":
            q[(r["setting"], r["market"], r["metric"])] = (float(r["mean"]), float(r["se"]) if r["se"] else None, int(r["n"]))
    buckets = ["0", "1-2", "3-5", "6-10", ">10"]
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 4.9))
    w = 0.36
    for market, colour, dx in [("v6", V6, -w / 2), ("v8", V8, w / 2)]:
        xs = [i + dx for i in range(len(buckets))]
        share = [100 * q[(b, market, "share_filled")][0] for b in buckets]
        axes[0].bar(xs, share, width=w - 0.03, color=colour, label=market)
        for x, s, b in zip(xs, share, buckets):
            axes[0].text(x, s + 0.8, f"{s:.1f}%", ha="center", va="bottom", fontsize=8)
            note("fig11", f"{market} filled share {b}", f"{s:.1f}")
        mk = [q[(b, market, "mk10")] for b in buckets]
        axes[1].bar(xs, [m[0] for m in mk], width=w - 0.03, color=colour, label=market,
                    yerr=[2 * m[1] for m in mk], capsize=3, error_kw={"elinewidth": 1.2, "ecolor": "#333333"})
        for x, m, b in zip(xs, mk, buckets):
            axes[1].text(x, m[0] + 2 * m[1] + 0.015, f"{m[0]:.2f}", ha="center", va="bottom", fontsize=8)
            note("fig11", f"{market} markout 10 s {b}", f"{m[0]:.3f} ± {m[1]:.3f}")
    for ax in axes:
        ax.set_xticks(range(len(buckets)), buckets)
        ax.tick_params(axis="x", length=0)
        ax.set_xlabel("Orders ahead at its price when the quote was placed")
    axes[0].set_ylabel("Placed orders that were filled (%)")
    axes[0].set_ylim(0, 54)
    axes[0].set_title("Share of placed orders filled", loc="left", fontweight="bold")
    axes[1].set_ylabel("Mid move against the market maker\n10 s after its fill (ticks)")
    axes[1].set_ylim(0, 0.92)
    axes[1].set_title("10 s markout of the fills", loc="left", fontweight="bold")
    axes[0].legend(loc="upper left", fontsize=9, title="Market", title_fontsize=9)
    m6, m8 = q[(">10", "v6", "mk10")][0], q[(">10", "v8", "mk10")][0]
    title(fig, f"Fills from long queues are the least adversely selected on both markets ({m6:.2f} and {m8:.2f} ticks at 10 s "
               f"with more than 10 ahead); on v6 a quote with nobody ahead rarely fills",
          "Baseline eager market maker, every placed order bucketed by the orders ahead of it, all 60 one-hour seeds pooled. "
          "Markout: quantity-weighted mean ± 2 s.e.")
    footer(fig, "The markout s.e. treats fills as independent, so it understates the uncertainty; the filled share is a pooled count "
                "with no s.e. Source: data/mm/results.csv (mm_experiments.py --seeds 60), queue position.")
    frame(fig, 44, left=0.08, right=0.99, wspace=0.28)
    save(fig, "fig11_queue_position.png")


# ---------------------------------------------------------------- figure 12

def fig12():
    d = {}
    for r in results_csv("data/mm/compete/retreat/results.csv"):
        if r["section"] == "skew_modes" and r["setting"] in ("improve", "retreat") and r["metric"] in ("net", "maxdd"):
            d[(r["setting"], r["who"], r["market"], r["metric"])] = (float(r["mean"]), float(r["se"]))
    skews = ["0", "0.25", "0.5", "1", "2"]
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 5.2), sharey=True)
    for ax, (market, colour) in zip(axes, [("v6", V6), ("v8", V8)]):
        for mode, style, face in [("improve", "-", colour), ("retreat", (0, (4, 2.5)), "white")]:
            pts = [(d[(mode, s, market, "maxdd")], d[(mode, s, market, "net")]) for s in skews]
            ax.plot([p[0][0] for p in pts], [p[1][0] for p in pts], color=colour, linestyle=style, linewidth=1.4, zorder=2)
            for s, (dd, net) in zip(skews, pts):
                if mode == "retreat" and s == "0":
                    continue  # skew 0 is the same run in both modes
                ax.errorbar([dd[0]], [net[0]], xerr=[2 * dd[1]], yerr=[2 * net[1]], color=colour, marker="o",
                            markersize=7, markerfacecolor=face, markeredgewidth=1.6, capsize=2.5, elinewidth=1, zorder=3)
                note("fig12", f"{market} {mode} skew {s} net", f"{fmt(net[0])} ± {fmt(net[1])}")
                note("fig12", f"{market} {mode} skew {s} max drawdown", f"{fmt(dd[0])} ± {fmt(dd[1])}")
                label = "skew 0 (both modes)" if s == "0" else f"{s}"
                # label placement (points), chosen to keep clear of the lines and error bars
                place = {("improve", "0"): (-8, 12, "right"), ("retreat", "0.25"): (7, 5, "left"),
                         ("retreat", "0.5"): ((-15, 2, "right") if market == "v6" else (0, 9, "center")),
                         ("retreat", "1"): (-16, 0, "right"), ("retreat", "2"): (-16, 0, "right"),
                         ("improve", "1"): (7, 7, "left"), ("improve", "2"): (7, 7, "left")}
                dx, dy, ha = place.get((mode, s), (7, -11, "left"))
                ax.annotate(label, (dd[0], net[0]), xytext=(dx, dy), textcoords="offset points", fontsize=8.5,
                            color=GREY_DARK, ha=ha, va="center")
        ax.plot([], [], color=colour, linestyle="-", marker="o", markerfacecolor=colour, label="improve mode")
        ax.plot([], [], color=colour, linestyle=(0, (4, 2.5)), marker="o", markerfacecolor="white", label="retreat mode")
        ax.axhline(0, color="#888888", linewidth=0.8)
        ax.set_xlim(0, 105)
        ax.set_xlabel("Maximum drawdown of net profit within the hour ($)")
        ax.set_title(market, loc="left", fontweight="bold", color=colour)
        ax.legend(loc="lower right", fontsize=9)
        ax.grid(axis="x", color="#e6e6e6", linewidth=0.8)
    axes[0].set_ylabel("Net profit (dollars per simulated hour)")
    axes[0].set_ylim(-45, 125)
    title(fig, "Skew 0 has the largest drawdowns; above it, retreat mode keeps profit up and drawdown small as skew grows, "
               "while improve mode's profit falls, most on v8",
          "One baseline eager market maker, skew 0, 0.25, 0.5, 1 and 2 (labels); mean of 60 one-hour seeds ± 2 s.e. on both axes. "
          "Improve: inventory may make a quote more aggressive; retreat: it never does.")
    footer(fig, "Best single setting on v6: improve at skew 0.25 ($101.10). Source: data/mm/compete/retreat/results.csv "
                "(mm_compete.py; the improve-mode runs reproduce data/mm/results.csv).")
    frame(fig, 44, left=0.08, right=0.99, wspace=0.06)
    save(fig, "fig12_skew_modes.png")


# ---------------------------------------------------------------- figure 13

def fig13():
    d = {}
    for r in results_csv("data/mm/compete/retreat/results.csv"):
        if r["section"] in ("1", "5a") and r["metric"] == "net":
            d[(r["setting"], r["who"], r["market"])] = (float(r["mean"]), float(r["se"]), int(r["n"]))
    groups = [("One alone", "{one}", "mm"), ("Each of two\n(mean of the two)", "{two}", "mean"),
              ("Both together", "{two}", "total")]
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 4.9), sharey=True)
    w = 0.36
    n = d[("one", "mm", "v6")][2]
    for ax, (one, two, name) in zip(axes, [("one", "two", "No informed flow"), ("one_f", "two_f", "Informed flow f = 0.4")]):
        for market, colour, dx in [("v6", V6, -w / 2), ("v8", V8, w / 2)]:
            xs = [i + dx for i in range(len(groups))]
            pts = [d[(key.format(one=one, two=two), who, market)] for _, key, who in groups]
            ax.bar(xs, [p[0] for p in pts], width=w - 0.03, color=colour, label=market,
                   yerr=[2 * p[1] for p in pts], capsize=3, error_kw={"elinewidth": 1.2, "ecolor": "#333333"})
            for x, p, (_, _, who) in zip(xs, pts, groups):
                ax.text(x, p[0] + 2 * p[1] + 1.5, fmt(p[0]), ha="center", va="bottom", fontsize=8.5)
                note("fig13", f"{market} {name} {who}", f"{fmt(p[0])} ± {fmt(p[1])}")
        ax.axhline(0, color="#888888", linewidth=0.8)
        ax.set_xticks(range(len(groups)), [g[0] for g in groups])
        ax.tick_params(axis="x", length=0)
        ax.set_title(name, loc="left", fontweight="bold")
    axes[0].set_ylabel("Net profit (dollars per simulated hour)")
    axes[0].set_ylim(0, 112)
    axes[1].legend(loc="upper right", fontsize=9, title="Market", title_fontsize=9)
    title(fig, "Without informed flow a second market maker splits the profit rather than destroying it: "
               "the two together make about what one makes alone",
          f"Identical baseline eager market makers at 0 ms, retreat skew mode; mean of {n} one-hour seeds ± 2 s.e. "
          "With f = 0.4 the markets disagree: on v6 two make more together than one, on v8 less.")
    footer(fig, "Total minus alone: +$3.38 ± 14.02 (v6) and +$15.57 ± 7.95 (v8) without informed flow; +$22.15 ± 6.66 and "
                "−$20.77 ± 8.76 at f = 0.4. Source: data/mm/compete/retreat/results.csv (mm_compete.py), sections 1 and 5a.")
    for label, shown in [("total-alone v6", "3.38 ± 14.02"), ("total-alone v8", "15.57 ± 7.95"),
                         ("total-alone f v6", "22.15 ± 6.66"), ("total-alone f v8", "20.77 ± 8.76")]:
        note("fig13", label, shown)
    frame(fig, 44, left=0.08, right=0.99, wspace=0.06)
    save(fig, "fig13_one_vs_two.png")


# ---------------------------------------------------------------- figure 14

def fig14():
    d = {}
    for r in results_csv("data/mm/ablation/results.csv"):
        if r["section"] == "patient_minus_eager":
            d[(r["variant"], r["setting"])] = (float(r["mean"]), float(r["se"]), int(r["n"]))
    variants = [("v8", "v8 (all four parts)", V8),
                ("v8_react_off", "v8, no pulls after price moves\n(move_react=off)", V8),
                ("v8_split", "v8, a replace as cancel + new order\n(move_mode=split)", V8),
                ("v8_first_v6", "v8, first piece not sized by queue\n(first_piece=v6)", V8),
                ("v8_keep", "v8, same-price move keeps priority\n(same_price=keep)", V8),
                ("v6", "v6 (reference)", V6),
                ("v6_first_queue", "v6 with queue-sized first piece\n(first_piece=queue)", V6)]
    tols = [("policy-patient_tol-1", "patient tol 1", "o", -0.17, -0.45),
            ("policy-patient_tol-2", "patient tol 2", "s", 0.17, 0.0)]
    fig, ax = plt.subplots(figsize=(9.6, 5.8))
    ys = list(range(len(variants)))[::-1]
    n = d[("v8", tols[0][0])][2]
    for (key, _, colour), y in zip(variants, ys):
        for setting, _, marker, dy, t in tols:
            m, se, _ = d[(key, setting)]
            ax.errorbar([m], [y + dy], xerr=[2 * se], color=shade(colour, t), marker=marker, markersize=7,
                        linestyle="none", capsize=3, elinewidth=1.3)
            ax.text(m + 2 * se + 1.5, y + dy, fmt(m, sign=True).replace("-", "−"), ha="left", va="center", fontsize=8)
            note("fig14", f"{key} {setting}", f"{fmt(m)} ± {fmt(se)}")
    for _, label, marker, _, t in tols:
        ax.plot([], [], marker=marker, color=shade(GREY_DARK, t), linestyle="none", markersize=7, label=label)
    ax.axhline(ys[4] - 0.5, color="#bbbbbb", linewidth=0.8)
    ax.axvline(0, color="#888888", linewidth=0.9)
    ax.set_yticks(ys, [v[1] for v in variants], fontsize=8.5)
    for tick, (_, _, colour) in zip(ax.get_yticklabels(), variants):
        tick.set_color(colour)
    ax.set_xlabel("Net profit, patient minus eager (dollars per simulated hour; > 0: patient wins)")
    ax.set_xlim(-72, 40)
    ax.grid(axis="x", color="#e6e6e6", linewidth=0.8)
    ax.grid(axis="y", visible=False)
    ax.tick_params(axis="y", length=0)
    ax.legend(loc="lower right", fontsize=9)
    off = d[("v8_react_off", tols[1][0])][0]
    title(fig, f"Patient tol 2's lead on v8 disappears when any one part of v8 is switched off; without the pulls after "
               f"price moves eager wins by ${fmt(-off)}, about as much as on v6",
          f"Paired difference on the same seed, mean of {n} one-hour seeds ± 2 s.e. Switches are diagnostics: "
          "a market with one switched off is neither calibrated nor validated.")
    footer(fig, "Baseline eager vs patient tol 1 and 2, improve skew mode. Source: data/mm/ablation/results.csv (mm_ablation.py).")
    frame(fig, 40, left=0.27, right=0.99)
    save(fig, "fig14_ablation.png")


# ---------------------------------------------------------------- check

DOCS = {
    "fig1": ["docs/design.md", "benchmarks.md", "README.md"],
    "fig2": ["docs/real-data.md", "benchmarks.md", "README.md"],
    "fig3": ["docs/simulator.md", "benchmarks.md", "data/sim/adverse_MSFT.txt"],
    "fig4": ["docs/market-maker.md", "benchmarks.md"],
    "fig5": ["docs/market-maker.md", "benchmarks.md"],
    "fig6": ["docs/market-maker.md", "benchmarks.md"],
    "fig7": ["docs/market-maker.md", "benchmarks.md"],
    "fig8": ["docs/design.md", "benchmarks.md", "README.md"],
    "fig9": ["docs/simulator.md", "benchmarks.md"],
    "fig10": ["docs/simulator.md", "benchmarks.md", "data/sim/adverse_MSFT.txt"],
    "fig11": ["docs/market-maker.md", "benchmarks.md"],
    "fig12": ["docs/market-maker.md", "benchmarks.md"],
    "fig13": ["docs/market-maker.md", "benchmarks.md"],
    "fig14": ["docs/market-maker.md", "benchmarks.md"],
}


def check():
    texts = {p: read(p) for ps in DOCS.values() for p in ps}
    missing = []
    for fig, label, shown in PLOTTED:
        docs = " ".join(texts[p] for p in DOCS[fig] if not p.startswith("data/"))
        tokens = re.findall(r"[\d,]+\.?\d*", shown)
        if not all(tok in docs for tok in tokens):
            missing.append((fig, label, shown, [tok for tok in tokens if tok not in docs]))
    print(f"\n{len(PLOTTED)} plotted numbers; {len(PLOTTED) - len(missing)} found verbatim in the docs/benchmarks.md")
    for fig, label, shown, toks in missing:
        print(f"  not verbatim: {fig} {label}: {shown} (missing {', '.join(toks)})")


def main():
    for f in (fig1, fig2, fig3, fig4, fig5, fig6, fig7, fig8, fig9, fig10, fig11, fig12, fig13, fig14):
        f()
    print()
    for fig, label, shown in PLOTTED:
        print(f"{fig}  {label:32s} {shown}")
    if "--check" in sys.argv:
        check()


if __name__ == "__main__":
    main()
