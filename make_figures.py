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


# ---------------------------------------------------------------- check

DOCS = {
    "fig1": ["docs/design.md", "benchmarks.md", "README.md"],
    "fig2": ["docs/real-data.md", "benchmarks.md", "README.md"],
    "fig3": ["docs/simulator.md", "benchmarks.md", "data/sim/adverse_MSFT.txt"],
    "fig4": ["docs/market-maker.md", "benchmarks.md"],
    "fig5": ["docs/market-maker.md", "benchmarks.md"],
    "fig6": ["docs/market-maker.md", "benchmarks.md"],
    "fig7": ["docs/market-maker.md", "benchmarks.md"],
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
    for f in (fig1, fig2, fig3, fig4, fig5, fig6, fig7):
        f()
    print()
    for fig, label, shown in PLOTTED:
        print(f"{fig}  {label:32s} {shown}")
    if "--check" in sys.argv:
        check()


if __name__ == "__main__":
    main()
