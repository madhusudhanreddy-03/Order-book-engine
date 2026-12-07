# Market maker

The market maker is an optional agent inside `sim.cpp`, turned on with `mm=1` and `key=value` settings: `offset`, `size`, `skew`, `limit`, `policy` (`eager` or `patient`), `tol` and `latency`. It writes `<prefix>_mm_orders.csv`, `<prefix>_mm_fills.csv` (with the mid 1, 10 and 60 s after each fill, and whether the fill was as taker) and `<prefix>_mm_pnl.csv` (one row per simulated second), and prints a summary on stderr. `sim_check.py` checks that its fills are exactly the engine's trades with its orders, and that its accounting is exact (see [Market simulator](simulator.md#market-simulator)). A second, competing market maker is turned on with `mm2=1` and the same settings prefixed `mm2_` (see [Competing market makers](#competing-market-makers)). Four diagnostic switches that turn single parts of v8 off (diagnostics, not simulator versions) are described in [Eager vs patient: what drives the difference](#eager-vs-patient-what-drives-the-difference).

## Fees and rebates

**Options.** `rebate=<dollars per share>` is earned on the market maker's passive fills, when an incoming order trades with its resting quote. `take_fee=<dollars per share>` is paid on its aggressive fills, when a quote it sends crosses the book on arrival, which can happen with `latency` because the quote was computed from a book that has since changed. Both default to 0, take at most 4 decimals and at most $1. Example: `rebate=0.0029 take_fee=0.0030`. Fees only change the accounting, not what the market maker does. With both 0 or both left out, every output is byte-identical to the binary from before fees were added (checked for v4-v8, seeds 1 and 2, 3,600 s, without the market maker and with two market-maker settings).

**Exact accounting.** Money is counted in integer units of $0.0001: a tick ($0.01) is 100 units, so a half-tick mid is 50 units and a fee of $0.0029 is 29 units. Nothing is rounded.

- Gross trading profit = cash from trades + inventory × mid.
- Rebates earned = rebate × passive shares; fees paid = take_fee × shares taken.
- Net profit = gross trading profit + rebates earned - fees paid.

With fees on, `cash` in the pnl file and the summary includes rebates and fees, so the identity cash + inventory × mid = profit (the net profit) still holds exactly. The pnl file gains three columns, `gross_profit`, `rebates` and `fees` (4 decimals), and stderr reports the gross trading profit (= spread earned + inventory profit), the rebates and fees with the shares they were paid on, the net profit, and the maximum drawdown of the per-second net profit. `sim_check.py` recomputes rebates and fees from the fills file's `taker` column. In every pnl row it checks cash + inventory × mid = profit and gross profit + rebates - fees = profit, and it checks the last row and the summary against the fills. It runs this for a v6 run with `rebate=0.0029 take_fee=0.0030` (patient policy with `latency=50`, so some of its quotes cross the book on arrival and take liquidity; with latency 0 the patient policy never crossed the book in the experiments in [Results](#results)), and for a v6 run that adds the informed-flow stress test.

**Fee levels (Nasdaq, 2012).** The simulator is calibrated to MSFT on Nasdaq on 2012-06-21, so the fees are Nasdaq's 2012 levels for securities priced at $1 or more (Rule 7018, executions in the Nasdaq Market Center). Sources: three of Nasdaq's 2012 fee filings with the SEC (Exhibit 5, the rule text):

- [SR-NASDAQ-2012-103](https://www.sec.gov/file/exhibit-5-4075): a charge of $0.0030 per share executed to enter orders that execute in the Nasdaq Market Center, the fee for taking liquidity. The same charge is in the two filings below.
- [SR-NASDAQ-2012-047](https://www.sec.gov/file/exhibit-5-4051): a credit of $0.0029 per share executed for displayed quotes/orders that provide liquidity, for a member whose provided liquidity is more than 0.45% of consolidated volume during the month (another tier, with further conditions, pays the same).
- [SR-NASDAQ-2012-053](https://www.sec.gov/file/exhibit-5-4058): a credit of $0.0027 per share executed for displayed quotes/orders, for a member that provides an average of more than 25 million shares a day.

Rebates were tiered by monthly volume. In these filings the credit for displayed liquidity runs from $0.0020 per share for members without a qualifying tier, through $0.0025, $0.0027 and $0.0029, up to $0.00295 for members above 0.90% of consolidated volume. A small firm would therefore get less than the top tiers: `rebate=0.0029` is close to the best case, and `rebate=0.0020` is the base rate.

**Illustration** (v6, seed 1, 3,600 s, `mm=1 offset=0 size=100 skew=0.5 limit=1000 policy=eager`, without and with `rebate=0.0029 take_fee=0.0030`, and the informed-flow [stress test](simulator.md#stress-test-layer-informed-flow) at its three levels, f = 0, f_max / 2 = 0.4 and f_max = 0.8, with `sigma=0.4004`). Markouts are the quantity-weighted mid move against the market maker after its fills, in ticks:

| Informed flow | Fees | Net profit | Gross trading profit | Rebates | Fees paid | Fills | Markout 1 s | Markout 10 s |
|---|---|---|---|---|---|---|---|---|
| f = 0 | none | $3.04 | $3.04 | $0 | $0 | 317 | 0.545 | 0.558 |
| f = 0 | 2012 Nasdaq | $89.69 | $3.04 | $86.65 | $0 | 317 | 0.545 | 0.558 |
| f = 0.4 | none | $16.77 | $16.77 | $0 | $0 | 277 | 0.457 | 0.506 |
| f = 0.4 | 2012 Nasdaq | $93.20 | $16.77 | $76.44 | $0 | 277 | 0.457 | 0.506 |
| f = 0.8 | none | -$8.05 | -$8.05 | $0 | $0 | 148 | 0.395 | 0.371 |
| f = 0.8 | 2012 Nasdaq | $31.85 | -$8.05 | $39.90 | $0 | 148 | 0.395 | 0.371 |

This is one seed, so it shows how the accounting works and does not measure an effect. For example, on this seed the markouts fall as f rises. Across seeds they rise: from f = 0 to f = 0.8, the 1 s markout went from 0.465 to 0.633 ticks on v6 with 20 seeds, and from 0.506 to 0.645 on v6 and 0.594 to 0.732 on v8 with 60 seeds (see [Results, E](#e-informed-flow-stress-test)). Two things hold by construction and do not depend on the seed:

- Fees change only the accounting: with and without them, the fills, gross trading profit and markouts are identical.
- This eager market maker never takes liquidity, so it pays no take fee, and the rebate is $0.0029 × its traded shares (29,880 at f = 0).

On this seed the rebate is most of the net profit at every level: $86.65 of $89.69 at f = 0. At f = 0.8, the rebate turns a $8.05 trading loss into a $31.85 net profit. The informed flow is a stress test, not part of the validated simulator.

## Results

**What was run.** `python mm_experiments.py --seeds 60` (standard library only) runs every distinct setting of the seven experiments below on v6 (`data\calib\MSFT.params`, the main market) and v8 (`data\calib\MSFT_v8.params`, the robustness market), seeds 1-60, one simulated hour each, plus the same seeds without the market maker. That is 26 market-maker settings (duplicates between experiments run once) and 1 without, × 2 markets × 60 seeds = 3,240 runs. On a 16-process pool they took 262.1 s (4 min 24 s end to end). The first round used seeds 1-20; the number of seeds for the second round, 60, was fixed before any new result was seen. Seeds 1-20 of the 60-seed run reproduce the 20-seed run exactly. Outputs are in `data\mm\` (git-ignored): `results.csv` (every statistic below with its mean, standard error and n), `runs.csv` (one row per run), `tables.md` and `report.txt`. Each run's `_message.csv` and `_orders.txt` are deleted after use; the baseline runs' message files are read first, for the queue-position check.

**Baseline:** `offset=0 size=100 skew=0.5 limit=1000 policy=eager tol=0 latency=0 rebate=0.0020 take_fee=0.0030 informed=0`, that is, the base 2012 Nasdaq rebate and the take fee. Each experiment changes one factor from the baseline; G changes two.

**How to read the tables.**

- Profit is in dollars per simulated hour; 1 tick = $0.01. Cells are mean ± standard error across the 60 seeds. "Median net" is the median hourly net profit. "P5 net" is its 5th percentile, the level that the worst 5% of hours fall below (linear interpolation between the 3rd and 4th worst of 60 hours). "SD net" is the standard deviation of hourly net profit across seeds, and "Mean/SD" is the mean divided by it.
- Δ is the paired difference from the baseline: same seed, same market. The background is identical until the market maker's first order and then diverges, because its orders change what the background sees. Pairing therefore removes only part of the noise.
- Markouts are the quantity-weighted mid move against the market maker after its fills, mid to mid, in ticks (positive is bad). They leave out the half-spread earned and the fees.
- "Significant" means more than 2 standard errors. About 50 paired comparisons are made, so one or two are expected to pass by chance.
- Informed flow (E and G) is the [stress test](simulator.md#stress-test-layer-informed-flow), not part of the validated simulator.

### Main findings

These hold on both markets; every difference named is significant on both unless the text says otherwise.

1. **Quote at the touch.** Offset 0 beats offsets 1-3: wider quotes make $63-86 an hour less on v6 and $15-40 less on v8.
2. **Most of the profit is the rebate.** At the baseline, the rebate is $65.98 of v6's $91.29. On v8 the trading itself loses $50.12 an hour, and the $89.22 rebate turns that into a $39.09 profit. Without a rebate, v6 makes $25.30 and v8 loses $50.12.
3. **A little inventory skew is best.** Skew 0.25 beats the baseline's 0.5 on both markets (+$9.81 ± 4.62 on v6, +$30.06 ± 7.61 on v8) and has the better worst-5% hour on both. Skew 1 and 2 lose money on both. Skew 0 has a high mean on v8 but sits at the 1,000-share inventory limit, and its worst 5% of hours lose $36 (v6) and $79 (v8).
4. **Large latency hurts.** At 50 ms and 200 ms both markets lose money compared with 0 ms: $67 and $98 an hour on v6, $18 and $60 on v8. The late quotes cross the book and pay the take fee ($24-31 an hour at 200 ms).
5. **Informed flow costs money, and wider quotes protect against it.** At offset 0, f = 0.4 costs about $40-45 an hour and f = 0.8 about $120, and at f = 0.8 the hour loses money on both markets. The cost of f = 0.8 shrinks with the offset ($34 and $26 at offset 1), and at offset 3 informed flow even raises profit on both markets (+$9.42 ± 3.47, +$5.66 ± 2.51). The best offset therefore widens as f grows: 0 at f = 0 on both markets, and 2-3 at f = 0.8.
6. **Being first at a price means stepping inside a wide spread.** An order with no orders ahead almost always improves the best price inside a spread of 2 ticks or more. Such levels last milliseconds, so those orders rarely fill on v6. Fills from long queues (more than 10 ahead) have the smallest markouts on both markets.
7. **The market maker adds trades.** All trades rise by 5.8% on v6 and 4.0% on v8. Its effect on background trades and mid moves differs between the markets (see Market impact).

**Where v6 and v8 disagree.**

- **Eager vs patient (answered).** On v6, eager beats patient tol 1-3 by $47-50 an hour (more than 10 standard errors). On v8, patient tol 1 and 2 beat eager by $15.89 ± 6.66 and $18.10 ± 7.29 (2.4-2.5 standard errors), and tol 3 is level with it. An ablation that switches v8's parts off one at a time traces this mainly to v8's re-measured pulls after price moves. They make the price keep moving after a level is swept, and an eager quote at the touch is filled just before those moves. Modelling a replace as a move matters too, and the queue-sized first piece and the same-price priority loss each contribute a little. See [Eager vs patient: what drives the difference](#eager-vs-patient-what-drives-the-difference).

**Open question.**

1. **Small latency (1-20 ms).** On v6 it costs $15-45 an hour (3.4-9.4 standard errors). On v8 it has no detectable effect: the means are $5-13 higher than at 0 ms, all within 2 standard errors.

**Why they differ: the per-fill view.** The per-fill table below splits each fill's result into the spread earned (fill price against the mid at the fill) and the 60 s markout.

- **The eager market maker's fills that joined an existing queue** earn more spread than they lose to the markout on v6 (0.64 - 0.51 = +0.13 ticks per fill), but less on v8 (0.57 - 0.67 = -0.10). So on v8, eager quoting at the touch is adversely selected, and its inventory loss is larger: -$295 against -$177 an hour.
- **Patient quoting** keeps older quotes, which fill less often but earn more spread per fill (on v8, 0.75 ticks at tol 1 and 0.89 at tol 2, against 0.57). On v8 that raises the gross trading profit by $51-71 an hour, more than the $35-53 of rebate lost with the fills. On v6 the gross profit falls or barely changes, and the lost rebate decides.
- **Latency** on v8 cuts the inventory loss (-$295 → -$232 an hour at 20 ms) about as much as it cuts the spread earned ($245 → $200), so net profit is flat. On v6 it cuts the spread earned ($202 → $156) without a matching cut in the inventory loss (-$177 → -$166), so it is a plain cost.

In short, the less eagerly the market maker joins the queue at the touch, the more it gains on v8 and the more it loses on v6. Which part of v8's order flow makes joining the queue more adversely selected is answered in [Eager vs patient: what drives the difference](#eager-vs-patient-what-drives-the-difference): mainly the pulls after price moves, which make the price keep going after a level is swept. The latency disagreement was not part of that ablation.

**Per-fill economics, policy and latency: spread earned (fill price vs mid at fill) and 60 s markout, ticks per fill, passive fills split by orders ahead when placed; gross profit split into spread earned and inventory profit ($ per hour)**

| Setting | 0-ahead share v6 | 0-ahead share v8 | Spread - markout, 0 ahead v6 | Spread - markout, 0 ahead v8 | Spread, 1+ ahead v6 | Spread, 1+ ahead v8 | Markout 60 s, 1+ ahead v6 | Markout 60 s, 1+ ahead v8 | Spread - markout, 1+ ahead v6 | Spread - markout, 1+ ahead v8 | Taker share v6 | Taker share v8 | Spread earned $ v6 | Spread earned $ v8 | Inventory profit $ v6 | Inventory profit $ v8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| eager (baseline) | 22.8% | 25.4% | -0.102 | -0.079 | 0.640 | 0.570 | 0.511 | 0.668 | +0.129 | -0.098 | 0.0% | 0.0% | 202.39 ± 7.60 | 245.14 ± 5.62 | -177.08 ± 8.54 | -295.26 ± 11.03 |
| patient tol 1 | 26.1% | 24.1% | -0.071 | +0.032 | 0.904 | 0.752 | 0.846 | 0.740 | +0.058 | +0.012 | 0.0% | 0.0% | 161.28 ± 7.38 | 198.43 ± 5.26 | -157.88 ± 8.77 | -197.70 ± 6.97 |
| patient tol 2 | 26.5% | 23.4% | +0.000 | +0.028 | 1.119 | 0.887 | 0.919 | 0.715 | +0.200 | +0.172 | 0.0% | 0.0% | 141.73 ± 6.51 | 154.67 ± 4.93 | -125.05 ± 7.44 | -133.87 ± 5.94 |
| patient tol 3 | 25.8% | 23.3% | +0.252 | +0.001 | 1.272 | 1.019 | 1.017 | 0.850 | +0.255 | +0.169 | 0.0% | 0.0% | 134.22 ± 6.15 | 121.08 ± 3.80 | -111.74 ± 6.74 | -104.31 ± 4.55 |
| latency 1 ms | 23.7% | 25.9% | -0.061 | -0.105 | 0.623 | 0.566 | 0.521 | 0.613 | +0.102 | -0.048 | 0.2% | 0.2% | 187.47 ± 5.99 | 241.94 ± 4.24 | -174.66 ± 7.63 | -278.67 ± 7.30 |
| latency 5 ms | 22.8% | 24.8% | -0.196 | -0.174 | 0.605 | 0.553 | 0.473 | 0.606 | +0.132 | -0.053 | 1.2% | 0.9% | 171.36 ± 5.04 | 216.95 ± 4.13 | -159.97 ± 6.37 | -252.92 ± 14.74 |
| latency 20 ms | 20.8% | 22.8% | +0.005 | -0.085 | 0.584 | 0.543 | 0.564 | 0.598 | +0.020 | -0.055 | 4.3% | 3.2% | 156.45 ± 5.15 | 199.82 ± 3.82 | -165.56 ± 9.02 | -231.50 ± 7.24 |
| latency 50 ms | 19.2% | 19.7% | -0.168 | -0.142 | 0.572 | 0.537 | 0.573 | 0.576 | -0.002 | -0.040 | 8.6% | 7.6% | 142.50 ± 4.31 | 181.58 ± 3.57 | -170.04 ± 8.12 | -229.43 ± 6.98 |

**What changed from 20 to 60 seeds.** The verdicts were recomputed on seeds 1-20 and on seeds 1-60 with the same rules: the best setting by mean, more than 2 standard errors, and v6/v8 agreement.

- A: on v8, offsets 1-3 are now significantly worse than offset 0 (they were within noise), so the markets now agree. The same holds for offsets 1-3 at every f in G.
- B: patient tol 2 is now significantly better than eager on v8. It is v8's best by mean, within noise of tol 1.
- C: skew 0.25 is now significantly better than 0.5 on v6, so the markets agree. Skew 1 is now significantly worse on v8 (agree). On v8, skew 0's lead over 0.25 is now within noise.
- D: on v8, 5 ms is no longer significantly better than 0 ms (+$6.60 ± 14.44), so the small-latency disagreement weakens from "v8 gains" to "v8 shows no effect". 50 ms is now significantly worse on v8, so the markets agree that 50 ms and up hurts. v8's best by mean is now 1 ms, within noise of 0 ms.
- G: the cost of f = 0.4 is now significant on v8 at offsets 1 and 2. The cost of f = 0.8 at offset 2 is now significant on v6 (-$11.14 ± 4.00). The gain from f = 0.8 at offset 3 is now significant on both markets (it was v6 only). On v8 the best offset at f = 0 (offset 0) and at f = 0.4 (offset 1) now leads the runner-up by more than 2 standard errors.
- Fills: informed flow now significantly reduces fills on both markets (f = 0.4 and 0.8). Skew 0.25 now significantly adds fills on v8, and skew 1 significantly removes them on v6. On v8, 5 ms and 20 ms latency now significantly remove fills and 200 ms adds them. On v6, the extra fills at 50 ms and at skew 0 are now within noise.
- Market impact: the rise in all trades is now significant on both markets, the fall in background trades on v8, and the rise in mid moves on v6. The 20-seed conclusion, "no background statistic moves by more than 2 standard errors", no longer holds.
- Unchanged: the best setting on v6 in every experiment, every informed-flow verdict at offset 0, the rebate verdicts, eager's lead on v6, and 200 ms latency hurting on both markets.

### A. Quote offset

**Best setting:** offset 0 on both markets. Offsets 1-3 make $63-86 less on v6 (more than 14 standard errors) and $15-40 less on v8 (2.4-6.4 standard errors).

On v8, offset 1 has the better Mean/SD (1.89 against 0.86) and the better worst-5% hour ($3.47 against -$6.06), but a median half as high ($24.80 against $50.63). Wider quotes trade far less (356 → 8 fills an hour on v6) and earn more per share (0.28 → 0.68 ticks on v6), but not enough to make up for the lost volume. Markouts rise with the offset (1 s: 0.51 → 2.61 ticks on v6), because a quote 3 ticks away fills only when the price runs through it. Rebates are 72%, 56%, 34% and 28% of net profit at offsets 0-3 on v6. On v8 they are 228%, 56% and 44% at offsets 0-2, and offset 3 loses money.

**A. Quote offset: profit per hour ($)**

| Setting | Net v6 | Net v8 | Δ net v6 | Δ net v8 | Median net v6 | Median net v8 | P5 net v6 | P5 net v8 | Gross v6 | Gross v8 | Rebates v6 | Rebates v8 | Fees v6 | Fees v8 | SD net v6 | SD net v8 | Mean/SD v6 | Mean/SD v8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| offset 0 (baseline) | 91.29 ± 3.07 | 39.09 ± 5.90 | 0 | 0 | 89.55 | 50.63 | 56.91 | -6.06 | 25.30 ± 2.75 | -50.12 ± 6.59 | 65.98 ± 1.74 | 89.22 ± 1.78 | 0.00 ± 0.00 | 0.00 ± 0.00 | 23.74 | 45.70 | 3.84 | 0.86 |
| offset 1 | 28.20 ± 2.71 | 24.58 ± 1.68 | -63.09 ± 4.32 | -14.51 ± 5.94 | 27.69 | 24.80 | -1.61 | 3.47 | 12.27 ± 2.66 | 10.82 ± 1.66 | 15.93 ± 0.57 | 13.76 ± 0.45 | 0.00 ± 0.00 | 0.00 ± 0.00 | 20.97 | 13.00 | 1.34 | 1.89 |
| offset 2 | 14.04 ± 2.70 | 5.15 ± 1.60 | -77.25 ± 3.95 | -33.95 ± 5.94 | 13.68 | 5.52 | -14.29 | -12.24 | 9.32 ± 2.62 | 2.87 ± 1.55 | 4.72 ± 0.28 | 2.28 ± 0.15 | 0.00 ± 0.00 | 0.00 ± 0.00 | 20.89 | 12.41 | 0.67 | 0.41 |
| offset 3 | 5.72 ± 1.71 | -1.22 ± 1.80 | -85.56 ± 3.41 | -40.32 ± 6.26 | 3.91 | 0.00 | -10.94 | -28.24 | 4.10 ± 1.69 | -2.05 ± 1.81 | 1.62 ± 0.15 | 0.82 ± 0.06 | 0.00 ± 0.00 | 0.00 ± 0.00 | 13.22 | 13.96 | 0.43 | -0.09 |

**A. Quote offset: activity**

| Setting | Fills/h v6 | Fills/h v8 | Δ fills v6 | Δ fills v8 | Shares v6 | Shares v8 | Net/share $ v6 | Net/share $ v8 | Net/share ticks v6 | Net/share ticks v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| offset 0 (baseline) | 356.2 ± 9.3 | 486.5 ± 9.8 | 0 | 0 | 32,992 ± 871 | 44,608 ± 892 | 0.00281 ± 0.00008 | 0.00094 ± 0.00013 | 0.281 ± 0.008 | 0.094 ± 0.013 |
| offset 1 | 82.8 ± 2.9 | 72.6 ± 2.5 | -273.4 ± 9.8 | -413.9 ± 10.0 | 7,966 ± 284 | 6,880 ± 227 | 0.00366 ± 0.00031 | 0.00374 ± 0.00023 | 0.366 ± 0.031 | 0.374 ± 0.023 |
| offset 2 | 24.2 ± 1.5 | 11.7 ± 0.7 | -332.0 ± 9.3 | -474.8 ± 9.8 | 2,360 ± 141 | 1,138 ± 73 | 0.00590 ± 0.00115 | 0.00348 ± 0.00133 | 0.590 ± 0.115 | 0.348 ± 0.133 |
| offset 3 | 8.2 ± 0.8 | 4.2 ± 0.3 | -347.9 ± 9.3 | -482.3 ± 9.7 | 812 ± 77 | 412 ± 30 | 0.00679 ± 0.00257 | -0.00567 ± 0.00526 | 0.679 ± 0.257 | -0.567 ± 0.526 |

**A. Quote offset: markouts (ticks, + = against the market maker) and risk**

| Setting | Markout 1 s v6 | Markout 1 s v8 | Markout 10 s v6 | Markout 10 s v8 | Markout 60 s v6 | Markout 60 s v8 | Max \|inv\| v6 | Max \|inv\| v8 | Max drawdown $ v6 | Max drawdown $ v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| offset 0 (baseline) | 0.506 ± 0.013 | 0.594 ± 0.010 | 0.507 ± 0.014 | 0.645 ± 0.015 | 0.535 ± 0.015 | 0.649 ± 0.014 | 359 ± 7 | 345 ± 14 | 16.53 ± 1.31 | 33.52 ± 5.93 |
| offset 1 | 1.091 ± 0.029 | 1.051 ± 0.022 | 1.100 ± 0.034 | 1.077 ± 0.028 | 1.102 ± 0.030 | 1.044 ± 0.032 | 268 ± 12 | 216 ± 5 | 12.59 ± 1.03 | 10.89 ± 0.92 |
| offset 2 | 1.877 ± 0.074 | 1.843 ± 0.062 | 1.859 ± 0.087 | 1.875 ± 0.089 | 1.824 ± 0.084 | 1.870 ± 0.111 | 199 ± 10 | 146 ± 7 | 11.87 ± 0.96 | 9.02 ± 0.91 |
| offset 3 | 2.606 ± 0.110 | 2.904 ± 0.146 | 2.524 ± 0.140 | 3.156 ± 0.205 | 2.403 ± 0.144 | 3.201 ± 0.268 | 146 ± 10 | 143 ± 10 | 11.33 ± 1.42 | 13.85 ± 1.62 |

### B. Policy

`policy=patient tol=t` keeps a quote that is up to t ticks worse than its target instead of replacing it.

**Best setting:** eager on v6, where patient tol 1-3 make $47-50 less (10-12 standard errors). On v8, patient tol 2 is best ($57.20; Δ +$18.10 ± 7.29), with tol 1 within noise of it (+$15.89 ± 6.66). **v6 and v8 disagree** (see [Eager vs patient: what drives the difference](#eager-vs-patient-what-drives-the-difference)).

The worst-5% hour shows the same split. On v8, patient's worst-5% hours are profitable ($10-17) while eager's are not (-$6.06); on v6, eager's ($56.91) beat patient's (-$19.51 to $2.48). On both markets the patient policy cuts fills by 40-70% and raises the 1 s markout (v6: 0.51 → 0.82-0.97 ticks).

With latency 0, the patient policy never crossed the book, so fees are $0 throughout B. In these experiments, taker fills come only from latency (D). Rebates are 92%, 61% and 50% of net profit for tol 1-3 on v6, and 99%, 64% and 60% on v8.

**B. Policy: profit per hour ($)**

| Setting | Net v6 | Net v8 | Δ net v6 | Δ net v8 | Median net v6 | Median net v8 | P5 net v6 | P5 net v8 | Gross v6 | Gross v8 | Rebates v6 | Rebates v8 | Fees v6 | Fees v8 | SD net v6 | SD net v8 | Mean/SD v6 | Mean/SD v8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| eager (baseline) | 91.29 ± 3.07 | 39.09 ± 5.90 | 0 | 0 | 89.55 | 50.63 | 56.91 | -6.06 | 25.30 ± 2.75 | -50.12 ± 6.59 | 65.98 ± 1.74 | 89.22 ± 1.78 | 0.00 ± 0.00 | 0.00 ± 0.00 | 23.74 | 45.70 | 3.84 | 0.86 |
| patient tol 1 | 40.93 ± 4.10 | 54.99 ± 3.27 | -50.36 ± 4.44 | 15.89 ± 6.66 | 42.70 | 54.94 | -9.42 | 10.03 | 3.40 ± 4.01 | 0.73 ± 3.33 | 37.53 ± 1.48 | 54.26 ± 1.37 | 0.00 ± 0.00 | 0.00 ± 0.00 | 31.77 | 25.32 | 1.29 | 2.17 |
| patient tol 2 | 43.31 ± 4.51 | 57.20 ± 3.39 | -47.98 ± 4.78 | 18.10 ± 7.29 | 44.31 | 59.80 | -19.51 | 17.27 | 16.68 ± 4.23 | 20.81 ± 3.24 | 26.63 ± 1.08 | 36.39 ± 1.10 | 0.00 ± 0.00 | 0.00 ± 0.00 | 34.90 | 26.28 | 1.24 | 2.18 |
| patient tol 3 | 44.58 ± 3.59 | 41.96 ± 2.91 | -46.71 ± 3.85 | 2.86 ± 6.21 | 44.13 | 40.21 | 2.48 | 9.85 | 22.48 ± 3.55 | 16.77 ± 2.79 | 22.10 ± 0.84 | 25.19 ± 0.75 | 0.00 ± 0.00 | 0.00 ± 0.00 | 27.83 | 22.56 | 1.60 | 1.86 |

**B. Policy: activity**

| Setting | Fills/h v6 | Fills/h v8 | Δ fills v6 | Δ fills v8 | Shares v6 | Shares v8 | Net/share $ v6 | Net/share $ v8 | Net/share ticks v6 | Net/share ticks v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| eager (baseline) | 356.2 ± 9.3 | 486.5 ± 9.8 | 0 | 0 | 32,992 ± 871 | 44,608 ± 892 | 0.00281 ± 0.00008 | 0.00094 ± 0.00013 | 0.281 ± 0.008 | 0.094 ± 0.013 |
| patient tol 1 | 201.8 ± 7.9 | 297.0 ± 7.5 | -154.3 ± 10.9 | -189.5 ± 12.4 | 18,766 ± 741 | 27,130 ± 685 | 0.00229 ± 0.00020 | 0.00208 ± 0.00013 | 0.229 ± 0.020 | 0.208 ± 0.013 |
| patient tol 2 | 143.2 ± 5.9 | 199.4 ± 6.0 | -213.0 ± 10.7 | -287.1 ± 11.3 | 13,314 ± 542 | 18,196 ± 548 | 0.00330 ± 0.00030 | 0.00324 ± 0.00019 | 0.330 ± 0.030 | 0.324 ± 0.019 |
| patient tol 3 | 118.8 ± 4.6 | 138.0 ± 4.1 | -237.3 ± 10.7 | -348.4 ± 10.6 | 11,048 ± 421 | 12,595 ± 377 | 0.00423 ± 0.00033 | 0.00341 ± 0.00022 | 0.423 ± 0.033 | 0.341 ± 0.022 |

**B. Policy: markouts (ticks, + = against the market maker) and risk**

| Setting | Markout 1 s v6 | Markout 1 s v8 | Markout 10 s v6 | Markout 10 s v8 | Markout 60 s v6 | Markout 60 s v8 | Max \|inv\| v6 | Max \|inv\| v8 | Max drawdown $ v6 | Max drawdown $ v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| eager (baseline) | 0.506 ± 0.013 | 0.594 ± 0.010 | 0.507 ± 0.014 | 0.645 ± 0.015 | 0.535 ± 0.015 | 0.649 ± 0.014 | 359 ± 7 | 345 ± 14 | 16.53 ± 1.31 | 33.52 ± 5.93 |
| patient tol 1 | 0.821 ± 0.022 | 0.696 ± 0.014 | 0.831 ± 0.024 | 0.704 ± 0.017 | 0.829 ± 0.022 | 0.719 ± 0.017 | 337 ± 7 | 325 ± 6 | 22.33 ± 2.28 | 18.27 ± 1.11 |
| patient tol 2 | 0.939 ± 0.026 | 0.723 ± 0.013 | 0.912 ± 0.033 | 0.727 ± 0.018 | 0.891 ± 0.038 | 0.716 ± 0.020 | 338 ± 10 | 309 ± 7 | 21.66 ± 2.48 | 17.59 ± 2.13 |
| patient tol 3 | 0.974 ± 0.030 | 0.796 ± 0.023 | 0.955 ± 0.039 | 0.818 ± 0.028 | 0.951 ± 0.039 | 0.838 ± 0.034 | 339 ± 11 | 320 ± 7 | 21.81 ± 2.08 | 18.95 ± 1.40 |

### C. Inventory skew

`skew=s` shifts both quotes by round(s × inventory / size) ticks against the inventory.

**Best setting:** skew 0.25 on v6 ($101.10; Δ +$9.81 ± 4.62). On v8, skew 0 has the highest mean ($84.61; Δ +$45.52 ± 13.12), with skew 0.25 within noise of it ($69.16; Δ +$30.06 ± 7.61). Skew 1 and 2 are significantly worse on both markets. The markets agree that 0.25 beats 0.5 and that 1 and above hurts.

Skew 0 is not free. Inventory sits at the 1,000-share limit (max |inventory| 998 and 1,000), the maximum drawdown is $79-89 against $17-34 at the baseline, and its worst 5% of hours lose $35.58 (v6) and $78.57 (v8). Skew 0.25 has the best worst-5% hour on both markets ($58.05 and $28.18). Higher skew raises markouts (v6 1 s: 0.51 → 0.84 at skew 2). Rebates are 68% (v6) and 144% (v8) of net profit at skew 0.25. From skew 1 up they are more than the whole net profit on both markets, because the trading profit turns negative.

**C. Inventory skew: profit per hour ($)**

| Setting | Net v6 | Net v8 | Δ net v6 | Δ net v8 | Median net v6 | Median net v8 | P5 net v6 | P5 net v8 | Gross v6 | Gross v8 | Rebates v6 | Rebates v8 | Fees v6 | Fees v8 | SD net v6 | SD net v8 | Mean/SD v6 | Mean/SD v8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| skew 0 | 93.34 ± 10.06 | 84.61 ± 11.87 | 2.05 ± 10.38 | 45.52 ± 13.12 | 103.81 | 93.46 | -35.58 | -78.57 | 23.85 ± 9.83 | -17.51 ± 12.25 | 69.48 ± 1.85 | 102.13 ± 1.95 | 0.00 ± 0.00 | 0.00 ± 0.00 | 77.93 | 91.92 | 1.20 | 0.92 |
| skew 0.25 | 101.10 ± 3.88 | 69.16 ± 3.77 | 9.81 ± 4.62 | 30.06 ± 7.61 | 101.32 | 65.54 | 58.05 | 28.18 | 32.64 ± 3.98 | -30.11 ± 4.23 | 68.45 ± 1.63 | 99.26 ± 1.83 | 0.00 ± 0.00 | 0.00 ± 0.00 | 30.08 | 29.24 | 3.36 | 2.37 |
| skew 0.5 (baseline) | 91.29 ± 3.07 | 39.09 ± 5.90 | 0 | 0 | 89.55 | 50.63 | 56.91 | -6.06 | 25.30 ± 2.75 | -50.12 ± 6.59 | 65.98 ± 1.74 | 89.22 ± 1.78 | 0.00 ± 0.00 | 0.00 ± 0.00 | 23.74 | 45.70 | 3.84 | 0.86 |
| skew 1 | 57.19 ± 4.24 | 7.51 ± 5.00 | -34.10 ± 4.52 | -31.59 ± 8.73 | 54.70 | 13.44 | 13.13 | -59.56 | -4.18 ± 4.39 | -78.97 ± 5.58 | 61.37 ± 1.76 | 86.48 ± 1.89 | 0.00 ± 0.00 | 0.00 ± 0.00 | 32.81 | 38.72 | 1.74 | 0.19 |
| skew 2 | -5.59 ± 8.30 | -21.13 ± 5.93 | -96.88 ± 8.95 | -60.23 ± 8.30 | 6.74 | -13.54 | -127.01 | -96.17 | -60.12 ± 8.89 | -97.28 ± 6.87 | 54.52 ± 1.85 | 76.15 ± 1.62 | 0.00 ± 0.00 | 0.00 ± 0.00 | 64.33 | 45.93 | -0.09 | -0.46 |

**C. Inventory skew: activity**

| Setting | Fills/h v6 | Fills/h v8 | Δ fills v6 | Δ fills v8 | Shares v6 | Shares v8 | Net/share $ v6 | Net/share $ v8 | Net/share ticks v6 | Net/share ticks v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| skew 0 | 380.2 ± 10.0 | 561.4 ± 10.7 | 24.0 ± 13.5 | 74.9 ± 11.1 | 34,741 ± 924 | 51,064 ± 977 | 0.00270 ± 0.00028 | 0.00173 ± 0.00024 | 0.270 ± 0.028 | 0.173 ± 0.024 |
| skew 0.25 | 371.1 ± 8.7 | 539.8 ± 10.0 | 14.9 ± 12.9 | 53.3 ± 12.9 | 34,227 ± 814 | 49,631 ± 917 | 0.00301 ± 0.00013 | 0.00143 ± 0.00008 | 0.301 ± 0.013 | 0.143 ± 0.008 |
| skew 0.5 (baseline) | 356.2 ± 9.3 | 486.5 ± 9.8 | 0 | 0 | 32,992 ± 871 | 44,608 ± 892 | 0.00281 ± 0.00008 | 0.00094 ± 0.00013 | 0.281 ± 0.008 | 0.094 ± 0.013 |
| skew 1 | 331.8 ± 9.5 | 467.6 ± 10.2 | -24.3 ± 11.5 | -18.9 ± 14.3 | 30,684 ± 882 | 43,239 ± 944 | 0.00193 ± 0.00013 | 0.00020 ± 0.00013 | 0.193 ± 0.013 | 0.020 ± 0.013 |
| skew 2 | 294.4 ± 9.8 | 414.1 ± 8.7 | -61.8 ± 13.8 | -72.4 ± 12.1 | 27,262 ± 924 | 38,075 ± 809 | -0.00008 ± 0.00031 | -0.00048 ± 0.00013 | -0.008 ± 0.031 | -0.048 ± 0.013 |

**C. Inventory skew: markouts (ticks, + = against the market maker) and risk**

| Setting | Markout 1 s v6 | Markout 1 s v8 | Markout 10 s v6 | Markout 10 s v8 | Markout 60 s v6 | Markout 60 s v8 | Max \|inv\| v6 | Max \|inv\| v8 | Max drawdown $ v6 | Max drawdown $ v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| skew 0 | 0.450 ± 0.012 | 0.481 ± 0.009 | 0.471 ± 0.016 | 0.518 ± 0.011 | 0.492 ± 0.022 | 0.547 ± 0.019 | 998 ± 2 | 1,000 ± 0 | 78.74 ± 5.81 | 88.57 ± 5.59 |
| skew 0.25 | 0.479 ± 0.013 | 0.553 ± 0.009 | 0.489 ± 0.016 | 0.591 ± 0.011 | 0.498 ± 0.017 | 0.605 ± 0.011 | 440 ± 13 | 406 ± 7 | 23.13 ± 3.44 | 25.86 ± 1.82 |
| skew 0.5 (baseline) | 0.506 ± 0.013 | 0.594 ± 0.010 | 0.507 ± 0.014 | 0.645 ± 0.015 | 0.535 ± 0.015 | 0.649 ± 0.014 | 359 ± 7 | 345 ± 14 | 16.53 ± 1.31 | 33.52 ± 5.93 |
| skew 1 | 0.597 ± 0.017 | 0.732 ± 0.019 | 0.618 ± 0.016 | 0.726 ± 0.015 | 0.623 ± 0.018 | 0.728 ± 0.015 | 302 ± 14 | 279 ± 6 | 22.95 ± 1.90 | 37.95 ± 3.47 |
| skew 2 | 0.841 ± 0.034 | 0.826 ± 0.018 | 0.837 ± 0.039 | 0.800 ± 0.020 | 0.848 ± 0.042 | 0.814 ± 0.017 | 274 ± 15 | 223 ± 6 | 48.57 ± 6.91 | 50.78 ± 5.87 |

### D. Latency

**Best setting:** on v6, latency 0. Profit falls at every step, from $91.29 at 0 ms to -$6.69 at 200 ms, and 1 ms already costs $14.92 ± 4.38. On v8, the best mean is at 1 ms ($52.44), but 1-20 ms are all within noise of 0 ms. 50 ms (-$18.37 ± 7.49) and 200 ms (-$60.45 ± 6.96) are significantly worse. **The markets agree that 50 ms and above hurts, and disagree below that** (see [Open question](#main-findings)).

Latency makes the market maker cross the book: fees rise from $0 to $24-31 an hour at 200 ms. Markouts fall with latency (1 s: v6 0.51 → 0.29, v8 0.59 → 0.34 ticks at 200 ms) while profit falls too. A late quote that crosses pays the spread and the take fee, which a mid-to-mid markout does not measure. At 5 ms on v8, one hour (seed 59) lost $684.65 with inventory at the 1,000-share limit. That one hour raises the SD to $99, against $26-36 for the other latencies, and pulls the mean ($45.70) well below the median ($60.85). Rebates are more than the whole net profit from 20 ms up on v6, and at every latency on v8.

**D. Latency: profit per hour ($)**

| Setting | Net v6 | Net v8 | Δ net v6 | Δ net v8 | Median net v6 | Median net v8 | P5 net v6 | P5 net v8 | Gross v6 | Gross v8 | Rebates v6 | Rebates v8 | Fees v6 | Fees v8 | SD net v6 | SD net v8 | Mean/SD v6 | Mean/SD v8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| latency 0 ms (baseline) | 91.29 ± 3.07 | 39.09 ± 5.90 | 0 | 0 | 89.55 | 50.63 | 56.91 | -6.06 | 25.30 ± 2.75 | -50.12 ± 6.59 | 65.98 ± 1.74 | 89.22 ± 1.78 | 0.00 ± 0.00 | 0.00 ± 0.00 | 23.74 | 45.70 | 3.84 | 0.86 |
| latency 1 ms | 76.37 ± 3.69 | 52.44 ± 3.72 | -14.92 ± 4.38 | 13.35 ± 7.36 | 80.75 | 54.11 | 33.41 | 7.16 | 12.81 ± 3.66 | -36.73 ± 4.15 | 63.78 ± 1.69 | 89.40 ± 1.42 | 0.22 ± 0.03 | 0.23 ± 0.03 | 28.59 | 28.78 | 2.67 | 1.82 |
| latency 5 ms | 70.87 ± 3.43 | 45.70 ± 12.84 | -20.41 ± 4.72 | 6.60 ± 14.44 | 74.22 | 60.85 | 26.48 | 11.20 | 11.39 ± 3.43 | -35.98 ± 12.99 | 60.69 ± 1.36 | 82.82 ± 1.46 | 1.20 ± 0.09 | 1.15 ± 0.08 | 26.53 | 99.47 | 2.67 | 0.46 |
| latency 20 ms | 46.65 ± 3.90 | 44.49 ± 3.93 | -44.64 ± 4.75 | 5.40 ± 7.51 | 51.64 | 47.03 | -16.41 | -2.69 | -9.11 ± 4.75 | -31.68 ± 4.36 | 60.19 ± 1.74 | 80.38 ± 1.46 | 4.43 ± 0.25 | 4.21 ± 0.24 | 30.24 | 30.43 | 1.54 | 1.46 |
| latency 50 ms | 24.51 ± 5.61 | 20.73 ± 4.12 | -66.77 ± 6.61 | -18.37 ± 7.49 | 33.80 | 18.38 | -28.64 | -26.63 | -27.55 ± 5.93 | -47.85 ± 4.52 | 61.35 ± 1.62 | 78.92 ± 1.55 | 9.29 ± 0.45 | 10.35 ± 0.41 | 43.46 | 31.93 | 0.56 | 0.65 |
| latency 200 ms | -6.69 ± 5.69 | -21.36 ± 4.58 | -97.97 ± 6.54 | -60.45 ± 6.96 | 1.02 | -20.58 | -88.07 | -91.23 | -36.90 ± 5.88 | -65.33 ± 4.86 | 54.42 ± 1.61 | 75.01 ± 1.51 | 24.21 ± 1.25 | 31.05 ± 0.99 | 44.09 | 35.44 | -0.15 | -0.60 |

**D. Latency: activity**

| Setting | Fills/h v6 | Fills/h v8 | Δ fills v6 | Δ fills v8 | Shares v6 | Shares v8 | Net/share $ v6 | Net/share $ v8 | Net/share ticks v6 | Net/share ticks v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| latency 0 ms (baseline) | 356.2 ± 9.3 | 486.5 ± 9.8 | 0 | 0 | 32,992 ± 871 | 44,608 ± 892 | 0.00281 ± 0.00008 | 0.00094 ± 0.00013 | 0.281 ± 0.008 | 0.094 ± 0.013 |
| latency 1 ms | 347.6 ± 9.3 | 489.3 ± 7.8 | -8.6 ± 13.2 | 2.9 ± 10.8 | 31,966 ± 847 | 44,774 ± 711 | 0.00245 ± 0.00012 | 0.00120 ± 0.00009 | 0.245 ± 0.012 | 0.120 ± 0.009 |
| latency 5 ms | 334.5 ± 7.5 | 457.8 ± 8.2 | -21.6 ± 11.8 | -28.7 ± 11.9 | 30,747 ± 693 | 41,793 ± 743 | 0.00235 ± 0.00012 | 0.00114 ± 0.00029 | 0.235 ± 0.012 | 0.114 ± 0.029 |
| latency 20 ms | 344.1 ± 10.1 | 453.2 ± 8.5 | -12.0 ± 13.2 | -33.3 ± 13.8 | 31,569 ± 929 | 41,592 ± 775 | 0.00165 ± 0.00015 | 0.00112 ± 0.00010 | 0.165 ± 0.015 | 0.112 ± 0.010 |
| latency 50 ms | 364.8 ± 10.0 | 466.4 ± 9.6 | 8.6 ± 13.0 | -20.1 ± 11.9 | 33,771 ± 938 | 42,911 ± 881 | 0.00082 ± 0.00020 | 0.00052 ± 0.00010 | 0.082 ± 0.020 | 0.052 ± 0.010 |
| latency 200 ms | 378.1 ± 12.6 | 515.2 ± 11.3 | 21.9 ± 14.6 | 28.7 ± 14.3 | 35,281 ± 1,192 | 47,856 ± 1,047 | 0.00006 ± 0.00016 | -0.00039 ± 0.00009 | 0.006 ± 0.016 | -0.039 ± 0.009 |

**D. Latency: markouts (ticks, + = against the market maker) and risk**

| Setting | Markout 1 s v6 | Markout 1 s v8 | Markout 10 s v6 | Markout 10 s v8 | Markout 60 s v6 | Markout 60 s v8 | Max \|inv\| v6 | Max \|inv\| v8 | Max drawdown $ v6 | Max drawdown $ v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| latency 0 ms (baseline) | 0.506 ± 0.013 | 0.594 ± 0.010 | 0.507 ± 0.014 | 0.645 ± 0.015 | 0.535 ± 0.015 | 0.649 ± 0.014 | 359 ± 7 | 345 ± 14 | 16.53 ± 1.31 | 33.52 ± 5.93 |
| latency 1 ms | 0.510 ± 0.013 | 0.570 ± 0.010 | 0.519 ± 0.015 | 0.612 ± 0.011 | 0.525 ± 0.016 | 0.618 ± 0.012 | 362 ± 9 | 361 ± 7 | 19.27 ± 2.10 | 24.65 ± 1.83 |
| latency 5 ms | 0.502 ± 0.014 | 0.534 ± 0.012 | 0.499 ± 0.016 | 0.593 ± 0.024 | 0.504 ± 0.014 | 0.597 ± 0.033 | 380 ± 9 | 363 ± 13 | 19.98 ± 1.93 | 31.91 ± 11.96 |
| latency 20 ms | 0.475 ± 0.015 | 0.495 ± 0.009 | 0.497 ± 0.018 | 0.541 ± 0.012 | 0.490 ± 0.016 | 0.553 ± 0.012 | 389 ± 12 | 373 ± 10 | 24.61 ± 2.36 | 22.46 ± 2.09 |
| latency 50 ms | 0.468 ± 0.016 | 0.467 ± 0.008 | 0.481 ± 0.020 | 0.516 ± 0.011 | 0.498 ± 0.021 | 0.521 ± 0.011 | 399 ± 15 | 395 ± 12 | 32.38 ± 4.65 | 31.68 ± 2.95 |
| latency 200 ms | 0.289 ± 0.011 | 0.342 ± 0.006 | 0.324 ± 0.012 | 0.386 ± 0.009 | 0.344 ± 0.013 | 0.400 ± 0.010 | 430 ± 11 | 465 ± 16 | 42.58 ± 4.40 | 48.49 ± 3.42 |

### E. Informed flow (stress test)

**Best setting:** f = 0 on both markets. f = 0.4 costs $39.79 ± 4.81 (v6) and $44.96 ± 8.15 (v8) an hour; f = 0.8 costs $120.00 ± 5.34 and $121.90 ± 8.20. The markets agree. At f = 0.8, net profit is negative on both markets: the mean is -$28.71 and -$82.80, the median -$27.20 and -$78.04, and the worst 5% of hours lose $89 and $165.

Markouts rise with f (60 s: v6 0.54 → 0.57 → 0.85, v8 0.65 → 0.69 → 0.91 ticks), and fills fall (v6 356 → 318 → 289 an hour). The rebate falls only with the fills ($65.98 → $53.66 on v6), so most of the loss is in trading: gross profit falls from $25.30 to -$82.37. At f = 0.4 on v6, the $59.00 rebate is more than the whole $51.50 net profit.

**E. Informed flow (stress test): profit per hour ($)**

| Setting | Net v6 | Net v8 | Δ net v6 | Δ net v8 | Median net v6 | Median net v8 | P5 net v6 | P5 net v8 | Gross v6 | Gross v8 | Rebates v6 | Rebates v8 | Fees v6 | Fees v8 | SD net v6 | SD net v8 | Mean/SD v6 | Mean/SD v8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| f = 0 (baseline) | 91.29 ± 3.07 | 39.09 ± 5.90 | 0 | 0 | 89.55 | 50.63 | 56.91 | -6.06 | 25.30 ± 2.75 | -50.12 ± 6.59 | 65.98 ± 1.74 | 89.22 ± 1.78 | 0.00 ± 0.00 | 0.00 ± 0.00 | 23.74 | 45.70 | 3.84 | 0.86 |
| f = 0.4 | 51.50 ± 3.66 | -5.87 ± 6.67 | -39.79 ± 4.81 | -44.96 ± 8.15 | 51.74 | 6.76 | 1.25 | -98.43 | -7.50 ± 3.85 | -89.70 ± 7.50 | 59.00 ± 1.70 | 83.83 ± 1.78 | 0.00 ± 0.00 | 0.00 ± 0.00 | 28.31 | 51.66 | 1.82 | -0.11 |
| f = 0.8 | -28.71 ± 4.81 | -82.80 ± 5.21 | -120.00 ± 5.34 | -121.90 ± 8.20 | -27.20 | -78.04 | -89.15 | -165.44 | -82.37 ± 5.06 | -152.31 ± 6.27 | 53.66 ± 1.92 | 69.50 ± 1.97 | 0.00 ± 0.00 | 0.00 ± 0.00 | 37.22 | 40.38 | -0.77 | -2.05 |

**E. Informed flow (stress test): activity**

| Setting | Fills/h v6 | Fills/h v8 | Δ fills v6 | Δ fills v8 | Shares v6 | Shares v8 | Net/share $ v6 | Net/share $ v8 | Net/share ticks v6 | Net/share ticks v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| f = 0 (baseline) | 356.2 ± 9.3 | 486.5 ± 9.8 | 0 | 0 | 32,992 ± 871 | 44,608 ± 892 | 0.00281 ± 0.00008 | 0.00094 ± 0.00013 | 0.281 ± 0.008 | 0.094 ± 0.013 |
| f = 0.4 | 318.3 ± 9.1 | 455.3 ± 9.6 | -37.8 ± 13.0 | -31.2 ± 13.2 | 29,500 ± 849 | 41,916 ± 891 | 0.00180 ± 0.00012 | -0.00007 ± 0.00015 | 0.180 ± 0.012 | -0.007 ± 0.015 |
| f = 0.8 | 288.7 ± 10.2 | 377.5 ± 10.8 | -67.5 ± 13.8 | -108.9 ± 14.1 | 26,832 ± 958 | 34,752 ± 984 | -0.00117 ± 0.00024 | -0.00238 ± 0.00014 | -0.117 ± 0.024 | -0.238 ± 0.014 |

**E. Informed flow (stress test): markouts (ticks, + = against the market maker) and risk**

| Setting | Markout 1 s v6 | Markout 1 s v8 | Markout 10 s v6 | Markout 10 s v8 | Markout 60 s v6 | Markout 60 s v8 | Max \|inv\| v6 | Max \|inv\| v8 | Max drawdown $ v6 | Max drawdown $ v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| f = 0 (baseline) | 0.506 ± 0.013 | 0.594 ± 0.010 | 0.507 ± 0.014 | 0.645 ± 0.015 | 0.535 ± 0.015 | 0.649 ± 0.014 | 359 ± 7 | 345 ± 14 | 16.53 ± 1.31 | 33.52 ± 5.93 |
| f = 0.4 | 0.529 ± 0.012 | 0.643 ± 0.014 | 0.547 ± 0.016 | 0.687 ± 0.015 | 0.570 ± 0.014 | 0.691 ± 0.019 | 376 ± 8 | 350 ± 9 | 24.30 ± 2.35 | 44.39 ± 5.81 |
| f = 0.8 | 0.645 ± 0.018 | 0.732 ± 0.017 | 0.740 ± 0.020 | 0.791 ± 0.017 | 0.850 ± 0.022 | 0.910 ± 0.018 | 433 ± 12 | 352 ± 7 | 55.86 ± 3.80 | 92.45 ± 5.17 |

### F. Rebate tier

Fees only change the accounting. Fills, gross profit, markouts and inventory are therefore identical in all three rows (Δ fills is exactly 0), and net profit moves by the rebate difference × shares: +$29.69 on v6 ($0.0009 × 32,992 shares) and +$40.15 on v8. The high tier is best, trivially. What matters is the level. Without a rebate, v6 still makes $25.30 ± 2.75 an hour (median $27.23), while v8 loses $50.12 ± 6.59, with its worst 5% of hours losing $113. Rebates are 72% (v6) and 228% (v8) of net profit at the base tier, and 79% and 163% at the high tier. Max drawdown differs between the rows only because it is measured on net profit.

**F. Rebate tier: profit per hour ($)**

| Setting | Net v6 | Net v8 | Δ net v6 | Δ net v8 | Median net v6 | Median net v8 | P5 net v6 | P5 net v8 | Gross v6 | Gross v8 | Rebates v6 | Rebates v8 | Fees v6 | Fees v8 | SD net v6 | SD net v8 | Mean/SD v6 | Mean/SD v8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| rebate $0 | 25.30 ± 2.75 | -50.12 ± 6.59 | -65.98 ± 1.74 | -89.22 ± 1.78 | 27.23 | -39.69 | -8.29 | -113.36 | 25.30 ± 2.75 | -50.12 ± 6.59 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 21.29 | 51.08 | 1.19 | -0.98 |
| rebate $0.0020 (base) (baseline) | 91.29 ± 3.07 | 39.09 ± 5.90 | 0 | 0 | 89.55 | 50.63 | 56.91 | -6.06 | 25.30 ± 2.75 | -50.12 ± 6.59 | 65.98 ± 1.74 | 89.22 ± 1.78 | 0.00 ± 0.00 | 0.00 ± 0.00 | 23.74 | 45.70 | 3.84 | 0.86 |
| rebate $0.0029 (high tier) | 120.98 ± 3.49 | 79.24 ± 5.74 | 29.69 ± 0.78 | 40.15 ± 0.80 | 117.72 | 91.44 | 89.29 | 38.96 | 25.30 ± 2.75 | -50.12 ± 6.59 | 95.68 ± 2.53 | 129.36 ± 2.59 | 0.00 ± 0.00 | 0.00 ± 0.00 | 27.06 | 44.48 | 4.47 | 1.78 |

**F. Rebate tier: activity**

| Setting | Fills/h v6 | Fills/h v8 | Δ fills v6 | Δ fills v8 | Shares v6 | Shares v8 | Net/share $ v6 | Net/share $ v8 | Net/share ticks v6 | Net/share ticks v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| rebate $0 | 356.2 ± 9.3 | 486.5 ± 9.8 | 0.0 ± 0.0 | 0.0 ± 0.0 | 32,992 ± 871 | 44,608 ± 892 | 0.00081 ± 0.00008 | -0.00106 ± 0.00013 | 0.081 ± 0.008 | -0.106 ± 0.013 |
| rebate $0.0020 (base) (baseline) | 356.2 ± 9.3 | 486.5 ± 9.8 | 0 | 0 | 32,992 ± 871 | 44,608 ± 892 | 0.00281 ± 0.00008 | 0.00094 ± 0.00013 | 0.281 ± 0.008 | 0.094 ± 0.013 |
| rebate $0.0029 (high tier) | 356.2 ± 9.3 | 486.5 ± 9.8 | 0.0 ± 0.0 | 0.0 ± 0.0 | 32,992 ± 871 | 44,608 ± 892 | 0.00371 ± 0.00008 | 0.00184 ± 0.00013 | 0.371 ± 0.008 | 0.184 ± 0.013 |

**F. Rebate tier: markouts (ticks, + = against the market maker) and risk**

| Setting | Markout 1 s v6 | Markout 1 s v8 | Markout 10 s v6 | Markout 10 s v8 | Markout 60 s v6 | Markout 60 s v8 | Max \|inv\| v6 | Max \|inv\| v8 | Max drawdown $ v6 | Max drawdown $ v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| rebate $0 | 0.506 ± 0.013 | 0.594 ± 0.010 | 0.507 ± 0.014 | 0.645 ± 0.015 | 0.535 ± 0.015 | 0.649 ± 0.014 | 359 ± 7 | 345 ± 14 | 23.48 ± 2.22 | 64.65 ± 6.65 |
| rebate $0.0020 (base) (baseline) | 0.506 ± 0.013 | 0.594 ± 0.010 | 0.507 ± 0.014 | 0.645 ± 0.015 | 0.535 ± 0.015 | 0.649 ± 0.014 | 359 ± 7 | 345 ± 14 | 16.53 ± 1.31 | 33.52 ± 5.93 |
| rebate $0.0029 (high tier) | 0.506 ± 0.013 | 0.594 ± 0.010 | 0.507 ± 0.014 | 0.645 ± 0.015 | 0.535 ± 0.015 | 0.649 ± 0.014 | 359 ± 7 | 345 ± 14 | 15.17 ± 1.17 | 29.79 ± 5.91 |

### G. Offset × informed flow

**Does quoting wider protect against informed flow? Yes.** The last table gives the paired cost of informed flow at each offset: the same offset and seed, compared with f = 0. At f = 0.8 the cost is:

| Offset | v6 | v8 |
|---|---|---|
| 0 | $120.00 ± 5.34 | $121.90 ± 8.20 |
| 1 | $34.28 ± 4.81 | $26.37 ± 3.06 |
| 2 | $11.14 ± 4.00 | -$2.38 ± 2.27 (within noise) |
| 3 | -$9.42 ± 3.47 (a gain) | -$5.66 ± 2.51 (a gain) |

At offset 3, informed flow raises profit significantly on both markets. A likely reason, not checked: a quote 3 ticks away fills only on large moves, and informed flow makes large moves that partly come back more common. At f = 0.4 the cost is significant at offsets 0-2 on v8 and only at offset 0 on v6.

Protection is not the same as profit. The best offset by net profit:

- f = 0: offset 0 on both markets, by more than 2 standard errors.
- f = 0.4: offset 0 on v6 ($51.50 against $19.10 at offset 1). Offset 1 on v8 ($17.75), ahead of offset 3 ($3.63) and offset 0 (-$5.87).
- f = 0.8: offset 3 on v6 ($15.14 ± 3.01, ahead of offset 2 by more than 2 standard errors). Offset 2 on v8 ($7.53 ± 1.77), with offset 3's $4.43 within noise of it.

The best offset widens as informed flow grows, and the markets agree on that pattern. At wide offsets the rebate is a small part of net profit: 12% (v6) and 19% (v8) at offset 3, f = 0.8.

**G. Offset x informed flow: profit per hour ($)**

| Setting | Net v6 | Net v8 | Δ net v6 | Δ net v8 | Median net v6 | Median net v8 | P5 net v6 | P5 net v8 | Gross v6 | Gross v8 | Rebates v6 | Rebates v8 | Fees v6 | Fees v8 | SD net v6 | SD net v8 | Mean/SD v6 | Mean/SD v8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| offset 0, f = 0 (baseline) | 91.29 ± 3.07 | 39.09 ± 5.90 | 0 | 0 | 89.55 | 50.63 | 56.91 | -6.06 | 25.30 ± 2.75 | -50.12 ± 6.59 | 65.98 ± 1.74 | 89.22 ± 1.78 | 0.00 ± 0.00 | 0.00 ± 0.00 | 23.74 | 45.70 | 3.84 | 0.86 |
| offset 0, f = 0.4 | 51.50 ± 3.66 | -5.87 ± 6.67 | -39.79 ± 4.81 | -44.96 ± 8.15 | 51.74 | 6.76 | 1.25 | -98.43 | -7.50 ± 3.85 | -89.70 ± 7.50 | 59.00 ± 1.70 | 83.83 ± 1.78 | 0.00 ± 0.00 | 0.00 ± 0.00 | 28.31 | 51.66 | 1.82 | -0.11 |
| offset 0, f = 0.8 | -28.71 ± 4.81 | -82.80 ± 5.21 | -120.00 ± 5.34 | -121.90 ± 8.20 | -27.20 | -78.04 | -89.15 | -165.44 | -82.37 ± 5.06 | -152.31 ± 6.27 | 53.66 ± 1.92 | 69.50 ± 1.97 | 0.00 ± 0.00 | 0.00 ± 0.00 | 37.22 | 40.38 | -0.77 | -2.05 |
| offset 1, f = 0 | 28.20 ± 2.71 | 24.58 ± 1.68 | -63.09 ± 4.32 | -14.51 ± 5.94 | 27.69 | 24.80 | -1.61 | 3.47 | 12.27 ± 2.66 | 10.82 ± 1.66 | 15.93 ± 0.57 | 13.76 ± 0.45 | 0.00 ± 0.00 | 0.00 ± 0.00 | 20.97 | 13.00 | 1.34 | 1.89 |
| offset 1, f = 0.4 | 19.10 ± 3.19 | 17.75 ± 2.84 | -72.19 ± 4.40 | -21.35 ± 6.42 | 18.38 | 16.19 | -23.49 | -10.44 | 3.55 ± 3.12 | 3.87 ± 2.76 | 15.54 ± 0.54 | 13.87 ± 0.44 | 0.00 ± 0.00 | 0.00 ± 0.00 | 24.73 | 22.01 | 0.77 | 0.81 |
| offset 1, f = 0.8 | -6.08 ± 4.04 | -1.79 ± 2.53 | -97.37 ± 4.64 | -40.89 ± 6.35 | -5.72 | -0.10 | -52.45 | -38.24 | -22.02 ± 4.02 | -15.53 ± 2.44 | 15.94 ± 0.57 | 13.74 ± 0.42 | 0.00 ± 0.00 | 0.00 ± 0.00 | 31.31 | 19.61 | -0.19 | -0.09 |
| offset 2, f = 0 | 14.04 ± 2.70 | 5.15 ± 1.60 | -77.25 ± 3.95 | -33.95 ± 5.94 | 13.68 | 5.52 | -14.29 | -12.24 | 9.32 ± 2.62 | 2.87 ± 1.55 | 4.72 ± 0.28 | 2.28 ± 0.15 | 0.00 ± 0.00 | 0.00 ± 0.00 | 20.89 | 12.41 | 0.67 | 0.41 |
| offset 2, f = 0.4 | 11.58 ± 2.56 | -1.11 ± 1.59 | -79.71 ± 4.13 | -40.20 ± 6.11 | 12.37 | 0.34 | -19.95 | -20.13 | 7.18 ± 2.48 | -3.66 ± 1.60 | 4.39 ± 0.26 | 2.55 ± 0.16 | 0.00 ± 0.00 | 0.00 ± 0.00 | 19.81 | 12.29 | 0.58 | -0.09 |
| offset 2, f = 0.8 | 2.89 ± 3.50 | 7.53 ± 1.77 | -88.39 ± 4.76 | -31.57 ± 5.97 | 7.79 | 6.08 | -50.07 | -13.67 | -2.19 ± 3.47 | 4.99 ± 1.73 | 5.09 ± 0.26 | 2.54 ± 0.13 | 0.00 ± 0.00 | 0.00 ± 0.00 | 27.14 | 13.69 | 0.11 | 0.55 |
| offset 3, f = 0 | 5.72 ± 1.71 | -1.22 ± 1.80 | -85.56 ± 3.41 | -40.32 ± 6.26 | 3.91 | 0.00 | -10.94 | -28.24 | 4.10 ± 1.69 | -2.05 ± 1.81 | 1.62 ± 0.15 | 0.82 ± 0.06 | 0.00 ± 0.00 | 0.00 ± 0.00 | 13.22 | 13.96 | 0.43 | -0.09 |
| offset 3, f = 0.4 | 8.34 ± 1.90 | 3.63 ± 1.87 | -82.95 ± 3.37 | -35.46 ± 6.72 | 9.25 | 4.80 | -19.40 | -18.37 | 6.61 ± 1.84 | 2.83 ± 1.85 | 1.73 ± 0.12 | 0.80 ± 0.06 | 0.00 ± 0.00 | 0.00 ± 0.00 | 14.73 | 14.47 | 0.57 | 0.25 |
| offset 3, f = 0.8 | 15.14 ± 3.01 | 4.43 ± 1.98 | -76.14 ± 4.34 | -34.66 ± 6.48 | 11.25 | 2.95 | -14.99 | -18.61 | 13.33 ± 2.95 | 3.62 ± 1.96 | 1.82 ± 0.12 | 0.82 ± 0.06 | 0.00 ± 0.00 | 0.00 ± 0.00 | 23.28 | 15.31 | 0.65 | 0.29 |

**G. Offset x informed flow: activity**

| Setting | Fills/h v6 | Fills/h v8 | Δ fills v6 | Δ fills v8 | Shares v6 | Shares v8 | Net/share $ v6 | Net/share $ v8 | Net/share ticks v6 | Net/share ticks v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| offset 0, f = 0 (baseline) | 356.2 ± 9.3 | 486.5 ± 9.8 | 0 | 0 | 32,992 ± 871 | 44,608 ± 892 | 0.00281 ± 0.00008 | 0.00094 ± 0.00013 | 0.281 ± 0.008 | 0.094 ± 0.013 |
| offset 0, f = 0.4 | 318.3 ± 9.1 | 455.3 ± 9.6 | -37.8 ± 13.0 | -31.2 ± 13.2 | 29,500 ± 849 | 41,916 ± 891 | 0.00180 ± 0.00012 | -0.00007 ± 0.00015 | 0.180 ± 0.012 | -0.007 ± 0.015 |
| offset 0, f = 0.8 | 288.7 ± 10.2 | 377.5 ± 10.8 | -67.5 ± 13.8 | -108.9 ± 14.1 | 26,832 ± 958 | 34,752 ± 984 | -0.00117 ± 0.00024 | -0.00238 ± 0.00014 | -0.117 ± 0.024 | -0.238 ± 0.014 |
| offset 1, f = 0 | 82.8 ± 2.9 | 72.6 ± 2.5 | -273.4 ± 9.8 | -413.9 ± 10.0 | 7,966 ± 284 | 6,880 ± 227 | 0.00366 ± 0.00031 | 0.00374 ± 0.00023 | 0.366 ± 0.031 | 0.374 ± 0.023 |
| offset 1, f = 0.4 | 81.0 ± 2.9 | 73.2 ± 2.3 | -275.1 ± 9.1 | -413.3 ± 9.7 | 7,772 ± 270 | 6,937 ± 222 | 0.00246 ± 0.00039 | 0.00260 ± 0.00040 | 0.246 ± 0.039 | 0.260 ± 0.040 |
| offset 1, f = 0.8 | 82.5 ± 2.9 | 72.8 ± 2.2 | -273.7 ± 9.9 | -413.6 ± 9.9 | 7,968 ± 283 | 6,869 ± 211 | -0.00090 ± 0.00048 | -0.00045 ± 0.00039 | -0.090 ± 0.048 | -0.045 ± 0.039 |
| offset 2, f = 0 | 24.2 ± 1.5 | 11.7 ± 0.7 | -332.0 ± 9.3 | -474.8 ± 9.8 | 2,360 ± 141 | 1,138 ± 73 | 0.00590 ± 0.00115 | 0.00348 ± 0.00133 | 0.590 ± 0.115 | 0.348 ± 0.133 |
| offset 2, f = 0.4 | 22.4 ± 1.4 | 13.2 ± 0.8 | -333.8 ± 9.5 | -473.3 ± 9.7 | 2,197 ± 131 | 1,276 ± 81 | 0.00527 ± 0.00122 | -0.00075 ± 0.00139 | 0.527 ± 0.122 | -0.075 ± 0.139 |
| offset 2, f = 0.8 | 26.0 ± 1.3 | 13.2 ± 0.6 | -330.1 ± 9.0 | -473.3 ± 9.8 | 2,543 ± 131 | 1,271 ± 64 | 0.00023 ± 0.00132 | 0.00536 ± 0.00145 | 0.023 ± 0.132 | 0.536 ± 0.145 |
| offset 3, f = 0 | 8.2 ± 0.8 | 4.2 ± 0.3 | -347.9 ± 9.3 | -482.3 ± 9.7 | 812 ± 77 | 412 ± 30 | 0.00679 ± 0.00257 | -0.00567 ± 0.00526 | 0.679 ± 0.257 | -0.567 ± 0.526 |
| offset 3, f = 0.4 | 8.8 ± 0.6 | 4.1 ± 0.3 | -347.4 ± 9.3 | -482.4 ± 9.8 | 863 ± 60 | 399 ± 28 | 0.00771 ± 0.00280 | 0.00486 ± 0.00579 | 0.771 ± 0.280 | 0.486 ± 0.579 |
| offset 3, f = 0.8 | 9.2 ± 0.6 | 4.2 ± 0.3 | -347.0 ± 9.4 | -482.3 ± 9.8 | 908 ± 61 | 409 ± 31 | 0.01439 ± 0.00362 | 0.00431 ± 0.00871 | 1.439 ± 0.362 | 0.431 ± 0.871 |

**G. Offset x informed flow: markouts (ticks, + = against the market maker) and risk**

| Setting | Markout 1 s v6 | Markout 1 s v8 | Markout 10 s v6 | Markout 10 s v8 | Markout 60 s v6 | Markout 60 s v8 | Max \|inv\| v6 | Max \|inv\| v8 | Max drawdown $ v6 | Max drawdown $ v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| offset 0, f = 0 (baseline) | 0.506 ± 0.013 | 0.594 ± 0.010 | 0.507 ± 0.014 | 0.645 ± 0.015 | 0.535 ± 0.015 | 0.649 ± 0.014 | 359 ± 7 | 345 ± 14 | 16.53 ± 1.31 | 33.52 ± 5.93 |
| offset 0, f = 0.4 | 0.529 ± 0.012 | 0.643 ± 0.014 | 0.547 ± 0.016 | 0.687 ± 0.015 | 0.570 ± 0.014 | 0.691 ± 0.019 | 376 ± 8 | 350 ± 9 | 24.30 ± 2.35 | 44.39 ± 5.81 |
| offset 0, f = 0.8 | 0.645 ± 0.018 | 0.732 ± 0.017 | 0.740 ± 0.020 | 0.791 ± 0.017 | 0.850 ± 0.022 | 0.910 ± 0.018 | 433 ± 12 | 352 ± 7 | 55.86 ± 3.80 | 92.45 ± 5.17 |
| offset 1, f = 0 | 1.091 ± 0.029 | 1.051 ± 0.022 | 1.100 ± 0.034 | 1.077 ± 0.028 | 1.102 ± 0.030 | 1.044 ± 0.032 | 268 ± 12 | 216 ± 5 | 12.59 ± 1.03 | 10.89 ± 0.92 |
| offset 1, f = 0.4 | 1.108 ± 0.032 | 1.048 ± 0.024 | 1.140 ± 0.038 | 1.093 ± 0.024 | 1.207 ± 0.037 | 1.125 ± 0.028 | 282 ± 12 | 220 ± 7 | 16.73 ± 1.79 | 13.70 ± 1.12 |
| offset 1, f = 0.8 | 1.106 ± 0.026 | 1.094 ± 0.025 | 1.202 ± 0.032 | 1.201 ± 0.030 | 1.384 ± 0.038 | 1.352 ± 0.036 | 325 ± 11 | 231 ± 7 | 29.74 ± 2.69 | 20.69 ± 1.83 |
| offset 2, f = 0 | 1.877 ± 0.074 | 1.843 ± 0.062 | 1.859 ± 0.087 | 1.875 ± 0.089 | 1.824 ± 0.084 | 1.870 ± 0.111 | 199 ± 10 | 146 ± 7 | 11.87 ± 0.96 | 9.02 ± 0.91 |
| offset 2, f = 0.4 | 1.923 ± 0.067 | 2.093 ± 0.084 | 1.832 ± 0.086 | 2.129 ± 0.111 | 1.819 ± 0.089 | 2.167 ± 0.138 | 202 ± 11 | 162 ± 9 | 12.56 ± 1.50 | 16.43 ± 1.73 |
| offset 2, f = 0.8 | 1.993 ± 0.059 | 1.905 ± 0.069 | 1.917 ± 0.067 | 1.944 ± 0.088 | 1.974 ± 0.076 | 2.081 ± 0.115 | 211 ± 9 | 161 ± 9 | 23.16 ± 2.86 | 12.84 ± 1.10 |
| offset 3, f = 0 | 2.606 ± 0.110 | 2.904 ± 0.146 | 2.524 ± 0.140 | 3.156 ± 0.205 | 2.403 ± 0.144 | 3.201 ± 0.268 | 146 ± 10 | 143 ± 10 | 11.33 ± 1.42 | 13.85 ± 1.62 |
| offset 3, f = 0.4 | 2.717 ± 0.090 | 3.155 ± 0.175 | 2.553 ± 0.106 | 3.108 ± 0.191 | 2.542 ± 0.168 | 2.590 ± 0.217 | 151 ± 8 | 127 ± 7 | 12.57 ± 1.18 | 11.64 ± 1.25 |
| offset 3, f = 0.8 | 2.908 ± 0.109 | 3.290 ± 0.194 | 2.546 ± 0.125 | 3.143 ± 0.227 | 2.364 ± 0.154 | 2.759 ± 0.224 | 174 ± 11 | 125 ± 7 | 12.71 ± 1.15 | 15.79 ± 1.58 |

**G. Cost of informed flow at each offset: paired change from f = 0 at the same offset ($ per hour)**

| Offset | Δ net f=0.4 v6 | Δ net f=0.4 v8 | Δ net f=0.8 v6 | Δ net f=0.8 v8 | Δ gross f=0.4 v6 | Δ gross f=0.4 v8 | Δ gross f=0.8 v6 | Δ gross f=0.8 v8 |
|---|---|---|---|---|---|---|---|---|
| offset 0 | -39.79 ± 4.81 | -44.96 ± 8.15 | -120.00 ± 5.34 | -121.90 ± 8.20 | -32.81 ± 4.96 | -39.58 ± 9.13 | -107.68 ± 5.71 | -102.19 ± 9.38 |
| offset 1 | -9.10 ± 4.59 | -6.84 ± 3.24 | -34.28 ± 4.81 | -26.37 ± 3.06 | -8.72 ± 4.36 | -6.95 ± 3.23 | -34.28 ± 4.75 | -26.35 ± 3.04 |
| offset 2 | -2.46 ± 3.75 | -6.26 ± 2.01 | -11.14 ± 4.00 | 2.38 ± 2.27 | -2.14 ± 3.65 | -6.53 ± 1.99 | -11.51 ± 3.94 | 2.11 ± 2.21 |
| offset 3 | 2.61 ± 2.62 | 4.86 ± 2.67 | 9.42 ± 3.47 | 5.66 ± 2.51 | 2.51 ± 2.56 | 4.88 ± 2.66 | 9.23 ± 3.43 | 5.66 ± 2.50 |

### Queue position

Every placed order is bucketed by the number of orders ahead of it at its price when it was placed (`ahead` in `_mm_orders.csv` and `_mm_fills.csv`), pooling all 60 seeds. Filled share = placed orders with at least one fill / placed orders; most of the others were cancelled when the quote moved. The markout standard errors treat fills as independent, so they understate the uncertainty.

Fills with more than 10 ahead have the smallest markouts on both markets (1 s: 0.18 on v6, 0.37 on v8), and fills with 1-5 ahead the largest (0.70-0.75). On v6, orders with 0 ahead fill least often (12.6%) and orders with more than 10 ahead most often (36.1%). On v8, orders with 1-2 ahead fill most often (46.6%), and orders with 0 ahead fill far more often than on v6 (37.2%). Under informed flow (f = 0.8), fills with 1-10 ahead become much more adverse (10 s: v6 0.51-0.69 → 0.95-1.09 ticks), while fills with 0 ahead do not (v6 0.53 → 0.40).

**Check of the 20-seed guess.** The guess was that an order with 0 ahead sits at an empty level, either one a price move has just created or one behind the best because of skew; that such levels are short-lived; and that a long queue is a level the market is holding. To test it, the book's order count at each price is rebuilt from the baseline runs' message files. The rebuilt count equals the simulator's own `ahead` for every one of the 94,442 (v6) and 76,048 (v8) baseline orders, so the rebuild is exact. The result:

- **Empty level: yes, by definition.** Every 0-ahead order was the first order at its price.
- **Behind the best because of skew: no.** 99.1% (v6) and 99.4% (v8) of 0-ahead fills were at a price that improved the best bid or ask, inside a spread of 2 ticks or more; under 1% were behind the best. The price had been occupied within the previous second for 47% (v6) and 19% (v8) of them; the rest were prices inside a widened spread that nobody had quoted in the last second.
- **Short-lived: yes, strongly.** After a 0-ahead order is placed, its level lasts a median of 0.010 s on v6 and 0.139 s on v8, and the order itself is repriced or cancelled after a median of 9 ms and 71 ms. That is why so few of them fill, especially on v6. For comparison, the level lasts a median of 0.7-2.1 s after an order with 1-2 ahead, 13-16 s with 3-5 ahead, 40-45 s with 6-10 ahead, and 91-109 s with more than 10 ahead. The 0-ahead orders that did fill were on levels that lasted longer (1.4 s and 4.2 s).
- **A long queue is a level the market holds: yes.** When an order joined more than 10 others, the level had already existed for a median of 140 s (v6) and 96 s (v8), and it lasted another 55-122 s after the fills.

In plain words, the guess holds except for one part. A 0-ahead quote is a new best price inside a briefly wide spread, not a level behind the best. It is gone within milliseconds, while long queues sit at levels that last minutes, and fills there are the least adversely selected.

**Queue position, baseline: all fills of 60 seeds pooled, bucketed by orders ahead when placed (markout: quantity-weighted mean ± per-fill standard error, ticks)**

| Orders ahead | Placed v6 | Placed v8 | Fills v6 | Fills v8 | Filled share v6 | Filled share v8 | Markout 1 s v6 | Markout 1 s v8 | Markout 10 s v6 | Markout 10 s v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 35,769 | 18,110 | 4,875 | 7,410 | 12.6% | 37.2% | 0.553 ± 0.019 | 0.480 ± 0.013 | 0.534 ± 0.032 | 0.583 ± 0.025 |
| 1-2 | 22,677 | 18,537 | 6,215 | 9,169 | 26.1% | 46.6% | 0.712 ± 0.017 | 0.716 ± 0.012 | 0.688 ± 0.029 | 0.742 ± 0.021 |
| 3-5 | 10,585 | 10,900 | 2,602 | 4,484 | 23.5% | 39.1% | 0.699 ± 0.027 | 0.753 ± 0.018 | 0.660 ± 0.044 | 0.754 ± 0.029 |
| 6-10 | 12,315 | 15,016 | 2,602 | 4,052 | 20.0% | 25.6% | 0.483 ± 0.021 | 0.626 ± 0.020 | 0.507 ± 0.037 | 0.686 ± 0.033 |
| >10 | 13,096 | 13,485 | 5,076 | 4,073 | 36.1% | 28.6% | 0.184 ± 0.009 | 0.373 ± 0.015 | 0.234 ± 0.017 | 0.442 ± 0.025 |

**Queue position, informed f = 0.8: all fills of 60 seeds pooled, bucketed by orders ahead when placed (markout: quantity-weighted mean ± per-fill standard error, ticks)**

| Orders ahead | Placed v6 | Placed v8 | Fills v6 | Fills v8 | Filled share v6 | Filled share v8 | Markout 1 s v6 | Markout 1 s v8 | Markout 10 s v6 | Markout 10 s v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 46,926 | 22,226 | 4,978 | 6,742 | 9.8% | 27.8% | 0.536 ± 0.018 | 0.547 ± 0.014 | 0.400 ± 0.029 | 0.523 ± 0.022 |
| 1-2 | 20,166 | 16,428 | 5,111 | 7,022 | 24.3% | 40.4% | 0.821 ± 0.019 | 0.898 ± 0.016 | 0.974 ± 0.030 | 0.995 ± 0.022 |
| 3-5 | 10,693 | 10,165 | 2,231 | 3,394 | 20.2% | 32.0% | 0.947 ± 0.032 | 0.969 ± 0.026 | 1.086 ± 0.048 | 0.989 ± 0.034 |
| 6-10 | 12,013 | 12,891 | 2,048 | 2,807 | 16.4% | 20.8% | 0.736 ± 0.029 | 0.789 ± 0.025 | 0.948 ± 0.044 | 0.878 ± 0.033 |
| >10 | 10,369 | 10,455 | 2,954 | 2,687 | 26.9% | 24.4% | 0.340 ± 0.015 | 0.491 ± 0.019 | 0.560 ± 0.026 | 0.701 ± 0.027 |

**Queue-position check, baseline: fills by orders ahead when placed, with the price level rebuilt from the message file (times in seconds, medians)**

| Orders ahead | Fills v6 | Fills v8 | First at empty level v6 | First at empty level v8 | Improves best v6 | Improves best v8 | Behind best v6 | Behind best v8 | Emptied ≤1 s before v6 | Emptied ≤1 s before v8 | Level age v6 | Level age v8 | Level life after (fills) v6 | Level life after (fills) v8 | Level life after (placed) v6 | Level life after (placed) v8 | Order life (placed) v6 | Order life (placed) v8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 4,875 | 7,410 | 100.0% | 100.0% | 99.1% | 99.4% | 0.9% | 0.6% | 47.3% | 19.1% | - | - | 1.352 | 4.208 | 0.010 | 0.139 | 0.009 | 0.071 |
| 1-2 | 6,215 | 9,169 | 0.0% | 0.0% | 0.0% | 0.0% | 3.9% | 1.9% | - | - | 0.000 | 0.000 | 2.207 | 3.201 | 0.675 | 2.087 | 0.106 | 0.342 |
| 3-5 | 2,602 | 4,484 | 0.0% | 0.0% | 0.0% | 0.0% | 11.6% | 4.7% | - | - | 6.088 | 7.265 | 3.777 | 4.388 | 13.422 | 16.023 | 0.217 | 0.937 |
| 6-10 | 2,602 | 4,052 | 0.0% | 0.0% | 0.0% | 0.0% | 8.7% | 5.2% | - | - | 24.531 | 26.181 | 19.131 | 14.046 | 39.705 | 45.153 | 0.313 | 1.285 |
| >10 | 5,076 | 4,073 | 0.0% | 0.0% | 0.0% | 0.0% | 2.0% | 2.2% | - | - | 140.178 | 95.839 | 122.022 | 54.726 | 109.389 | 91.353 | 6.511 | 4.308 |

### Market impact

These runs use the same seeds with and without the baseline market maker. All trades rise by 5.8% on v6 (+0.082 ± 0.027 per second) and 4.0% on v8 (+0.067 ± 0.030), both significant. Background trades (trades not involving the market maker) fall by 4.1% on v8 (-0.068 ± 0.028, significant) and by 1.2% on v6 (within noise). Mid moves rise by 16.3% on v6 (+45.7 ± 11.9 an hour, 3.8 standard errors) and fall by 4.1% on v8 (within noise). The market maker takes part in about 6.7% (v6) and 7.9% (v8) of all trades. On v8, its fills partly replace trades the background would have made with other resting orders. On v6 they come mostly on top, and the mid moves more often, consistent with the market maker's quotes changing the best price inside wide spreads (see Queue position).

**Market impact: no market maker vs baseline market maker (same seeds); Δ = paired difference**

| Statistic | No MM v6 | Baseline MM v6 | Δ v6 | Δ% v6 | No MM v8 | Baseline MM v8 | Δ v8 | Δ% v8 |
|---|---|---|---|---|---|---|---|---|
| Background trades per second | 1.401 ± 0.026 | 1.384 ± 0.022 | -0.017 ± 0.026 | -1.2% | 1.651 ± 0.021 | 1.582 ± 0.021 | -0.068 ± 0.028 | -4.1% |
| All trades per second | 1.401 ± 0.026 | 1.483 ± 0.024 | 0.082 ± 0.027 | +5.8% | 1.651 ± 0.021 | 1.718 ± 0.023 | 0.067 ± 0.030 | +4.0% |
| Mid moves per hour | 281.2 ± 10.7 | 326.9 ± 11.6 | 45.7 ± 11.9 | +16.3% | 333.5 ± 8.5 | 319.8 ± 8.1 | -13.7 ± 10.9 | -4.1% |

## Eager vs patient: what drives the difference

**The question.** On v6 the eager market maker beats patient tol 1 and 2 by $48-50 an hour; on v8 patient tol 1 and 2 beat eager by $16-18 (see [B. Policy](#b-policy)). v8 differs from v6 in four parts: (1) a Nasdaq replace is modelled as one order moving, with a move and a final cancel as competing risks; (2) a move to the same price loses queue priority; (3) the first piece of a burst is sized by the queue at the opposite best; (4) the pulls after price moves are re-measured on the cleaned stream, as extra moves and extra final cancels. To find which part decides, each was switched off alone on v8.

**Diagnostic switches (not simulator versions).** `sim.cpp` takes four more `key=value` arguments. They exist only to take v8 apart for this question. v6 and v8 stay frozen, and a market with a switch flipped is neither calibrated nor validated, so its profits measure the effect of one part, not a market. Each switch defaults to the current behaviour. Without the switches, or with their default values, every output for v4-v8 is byte-identical to the binary from before they were added. This was checked for v4-v8, seeds 1 and 2, 3,600 s, without the market maker, with the baseline eager market maker, and with patient tol 1 at 50 ms latency with fees, plus the switches given at their defaults on v6-v8: 211 output files including stderr. The only difference is the stderr notice below when `first_piece=v6` is given on v6, where it changes nothing.

- `move_mode=modify|split` (default `modify`). `split` turns every move, whether scheduled or after a mid move, into a final cancel plus an independent new order at the same moment. The new order's side, size and price are drawn as for a genuine new order (the placement histograms by spread state, with the gap-refill rule during a wide spread), and it starts its own segments. The number and timing of events are unchanged; nothing links the cancel and the new order.
- `same_price=lose|keep` (default `lose`). `keep` lets a move to the same price keep its place in the queue, as v8 did before the priority fix. The message file still writes the move as a delete and an add.
- `first_piece=queue|v6` (default `queue`). `v6` sizes every first piece from v6's single first-piece histogram (`burst_size_first`, identical in the two files) instead of the histogram of the queue bucket it hits. Burst rates by queue are unchanged, since v6 has them too. `first_piece=queue` needs `burst_size_first_queue` lines; for the v6 cross-check, `mm_ablation.py` writes v6 plus v8's five `burst_size_first_queue` lines (identical to v7's) to `data\mm\ablation\MSFT_v6_first_piece_queue.params`.
- `move_react=on|off` (default `on`). `off` drops the `react` lines: no extra moves or extra final cancels after mid moves.

`move_mode=split`, `same_price=keep` and `move_react=off` need a parameter file with segment lines (v8) and stop with an error otherwise. With any switch away from its default, stderr prints `sim: DIAGNOSTIC SWITCHES, not a simulator version: ...`.

**What was run.** `python mm_ablation.py` (standard library only) runs the baseline eager market maker and patient tol 1 and tol 2 (the settings of [Results](#results)) with seeds 1-60 on seven variants: v8, v8 with each switch flipped alone, v6, and v6 with `first_piece=queue`. It also runs each variant without the market maker for seeds 1-20 and measures its market statistics with `calibrate.py`'s code, and it reruns eager for seeds 1-20 with the message file kept, to rebuild the queues. That is 1,260 + 140 + 140 simulated hours, 306 s (5 min 6 s) on a 16-process pool. Outputs are in `data\mm\ablation\` (git-ignored): `report.txt` and `tables.md` (all the tables below, plus the per-fill tables for tol 1 and tol 2) and `results.csv`. The v8 and v6 rows reproduce the 60-seed results above exactly.

**The answer in plain words.**

1. **No single part decides, but the pulls after price moves matter most.** Patient tol 2's lead on v8 (+$18.10 ± 7.29) is lost when any one of the four parts is switched off. Two switches turn it into an eager lead ($38-54 an hour, against $48 on v6). With `move_react=off`, eager is ahead by $53.57 ± 2.46, a change of -$71.67 ± 7.38 (9.7 standard errors). With `move_mode=split`, eager is ahead by $37.77 ± 6.02, a change of -$55.87 ± 10.36 (5.4 standard errors). The other two only remove the lead: `first_piece=v6` gives -$6.46 ± 4.83 (change -$24.56 ± 9.33, 2.6 standard errors) and `same_price=keep` gives -$2.59 ± 6.06 (change -$20.69 ± 9.39, 2.2 standard errors). Tol 1 shows the same order, except that with `same_price=keep` it stays ahead (+$8.37 ± 6.83, within noise). The cross-check runs the other way. Adding the queue-sized first piece to v6 moves the result toward patient: eager's lead falls from $47.98 to $36.30 (change +$11.68 ± 6.49, 1.8 standard errors, not significant), and what eager earns on fills that join a queue nearly vanishes (+0.129 → +0.018 ticks per fill). But eager still wins clearly.
2. **The mechanism: on v8 the price keeps going after a level is swept.** The queue rebuild looks at every eager fill that joined an existing queue. In about a third of them (30-39% in every variant), the aggressive order that filled the market maker also emptied the level, so the price moved through the quote. That share, and the share of the queue ahead that left by a cancel or move rather than an execution (45-51%), are much the same in every variant. So v8 does not sweep the eager quote more often, and it does not empty the queue in front of it faster. What differs is what follows a sweep. Within 60 s of a swept fill, the mid has moved 1.26 ticks against the market maker on v8, against 0.83 on v6. A swept fill therefore loses 0.58 ticks on v8 and breaks even on v6 (+0.02). On seeds 1-20, swept fills account for two-thirds of the per-fill gap between the markets (-0.21 of -0.32 ticks); fills that were not swept also do worse on v8 (+0.12 against +0.28).
3. **Where the continuation comes from.** v8's re-measured pulls are large and fast. Right after the mid moves, the orders at the best on the side the price moved toward are pulled at 7.9 moves and 16.7 final cancels per second during the first 10 ms. That takes about 22% of them within 10 ms and 37% within 1 s. The new best on that side is thinner, so the next aggressive order is more likely to take it out and move the price again in the same direction. Switching the pulls off cuts the 60 s markout after a swept fill from 1.26 to 0.74 ticks (v6 0.83) and raises the share of price moves that reverse from 68.7% to 85.0%. It also makes eager's queue-joining fills profitable: +0.082 ± 0.009 ticks per fill (v6 +0.129). An eager quote is re-placed at the touch after every move, so it sits in exactly those thinning queues and is filled by the order that sweeps the level just before the next move. A patient quote one or two ticks back fills only after the price has gone further. On v8, tol 2's queue-joining fills earn 0.887 ticks of spread against eager's 0.570, for a similar 60 s markout (0.715 against 0.668).
4. **The other three parts.**
   - *First piece by queue.* Queue-sized first pieces make long queues less safe. An aggressive order grows with the queue it hits (mean 347 shares below 1,000 up to 1,844 above 8,000), so a long queue is no protection for the order at its back. The 1 s markout of fills with more than 10 orders ahead is 0.37 ticks on v8 against 0.18 on v6 ([Queue position](#queue-position)). Switching the rule off on v8 lowers the swept share from 35.7% to 29.6% and lifts eager's queue-joining fills to break-even (-0.098 → -0.004).
   - *Same-price priority.* Its loss has the smallest effect (eager's queue-joining fills -0.098 → -0.071), and its channel was not isolated.
   - *Moves vs split.* `move_mode=split` changes the market most: depth at the best rises by about 40%, the price moves 196 times an hour against 303, and the spread is at 1 tick 99.6% of the time. It also costs patient the most ($57.20 → $33.85, fills 199 → 147 an hour). Its effect cannot be separated from the quieter market it makes. It also turns the extra moves after mid moves into independent orders, so it overlaps with `move_react`.

**How sure we can be.**

- **The two large changes are solid.** `move_react=off` (9.7 standard errors) and `move_mode=split` (5.4) would survive any reasonable correction for the four comparisons made.
- **The two small ones are borderline.** `first_piece=v6` (2.6 standard errors) and `same_price=keep` (2.2) are each near the cut-off. Both point the same way, and so does the v6 cross-check (1.8), so the first-piece rule and the priority loss probably each contribute a little.
- **More than one part matters.** v8's patient lead needs all four parts, and the lead itself is only 2.5 standard errors.
- **The switched markets show which part matters, not what a market maker would earn.** They are not sensible markets in every respect (last table). Without the pulls, 85% of price moves reverse (real 46%) and the 1 s move against resting orders falls to 0.35 ticks (real 0.89). With `first_piece=v6`, the price moves 152 times an hour (real 480).

**What it means for the market-maker results.** Whether eager or patient quoting wins depends on how often the price keeps moving after a level is taken out. Both markets get this wrong in the same direction: real MSFT reverses 46% of its price moves, v6 73.5% and v8 68.7%. v8 differs from v6 toward the real market. That suggests, but does not show, that the real market would favour patient quoting at least as much as v8 does.

**Net profit ($ per hour) and paired difference patient - eager (* = more than 2 standard errors); last two columns: change of that difference from the same market's default (paired by seed)**

| Variant | Net eager | Net tol 1 | Net tol 2 | Tol 1 - eager | Tol 2 - eager | Change of tol 1 - eager | Change of tol 2 - eager |
|---|---|---|---|---|---|---|---|
| v8 (default) | 39.09 ± 5.90 | 54.99 ± 3.27 | 57.20 ± 3.39 | 15.89 ± 6.66 * | 18.10 ± 7.29 * | 0 | 0 |
| v8, move_mode=split | 71.62 ± 4.40 | 35.29 ± 4.32 | 33.85 ± 3.90 | -36.33 ± 6.55 * | -37.77 ± 6.02 * | -52.22 ± 9.33 | -55.87 ± 10.36 |
| v8, same_price=keep | 47.13 ± 4.34 | 55.50 ± 4.54 | 44.54 ± 3.32 | 8.37 ± 6.83 | -2.59 ± 6.06 | -7.52 ± 9.65 | -20.69 ± 9.39 |
| v8, first_piece=v6 | 40.84 ± 3.59 | 43.05 ± 2.70 | 34.38 ± 3.85 | 2.21 ± 4.55 | -6.46 ± 4.83 | -13.68 ± 7.22 | -24.56 ± 9.33 |
| v8, move_react=off | 87.17 ± 1.59 | 56.27 ± 1.71 | 33.61 ± 1.72 | -30.90 ± 2.40 * | -53.57 ± 2.46 * | -46.79 ± 7.05 | -71.67 ± 7.38 |
| v6 (default) | 91.29 ± 3.07 | 40.93 ± 4.10 | 43.31 ± 4.51 | -50.36 ± 4.44 * | -47.98 ± 4.78 * | - | - |
| v6, first_piece=queue | 102.04 ± 4.07 | 68.73 ± 4.30 | 65.74 ± 3.85 | -33.30 ± 5.35 * | -36.30 ± 5.76 * | 17.05 ± 7.72 | 11.68 ± 6.49 |

**Per-fill economics, eager: fills per hour, spread earned and inventory profit ($ per hour), quantity-weighted markouts (ticks); fills that joined an existing queue (1+ ahead): share of fills, spread earned and 60 s markout (ticks per fill)**

| Variant | Fills/h | Spread earned $ | Inventory profit $ | Markout 1 s | Markout 60 s | Join share | Join: spread | Join: markout 60 s | Join: spread - markout | 0 ahead: spread - markout |
|---|---|---|---|---|---|---|---|---|---|---|
| v8 (default) | 486.5 ± 9.8 | 245.14 ± 5.62 | -295.26 ± 11.03 | 0.594 ± 0.010 | 0.649 ± 0.014 | 74.6% | 0.570 ± 0.003 | 0.668 ± 0.019 | -0.098 ± 0.018 | -0.079 ± 0.051 |
| v8, move_mode=split | 400.9 ± 10.0 | 211.15 ± 6.65 | -213.49 ± 9.33 | 0.514 ± 0.013 | 0.570 ± 0.016 | 76.1% | 0.590 ± 0.006 | 0.615 ± 0.026 | -0.025 ± 0.023 | +0.097 ± 0.071 |
| v8, same_price=keep | 486.6 ± 9.1 | 248.03 ± 5.50 | -290.60 ± 9.34 | 0.607 ± 0.012 | 0.636 ± 0.012 | 74.6% | 0.571 ± 0.003 | 0.642 ± 0.020 | -0.071 ± 0.019 | -0.134 ± 0.045 |
| v8, first_piece=v6 | 305.3 ± 8.8 | 158.06 ± 5.27 | -173.26 ± 8.79 | 0.577 ± 0.018 | 0.579 ± 0.018 | 77.0% | 0.585 ± 0.005 | 0.589 ± 0.036 | -0.004 ± 0.034 | -0.069 ± 0.086 |
| v8, move_react=off | 364.5 ± 6.7 | 166.28 ± 3.25 | -146.06 ± 4.33 | 0.392 ± 0.009 | 0.432 ± 0.007 | 74.3% | 0.531 ± 0.002 | 0.449 ± 0.010 | +0.082 ± 0.009 | +0.017 ± 0.022 |
| v6 (default) | 356.2 ± 9.3 | 202.39 ± 7.60 | -177.08 ± 8.54 | 0.506 ± 0.013 | 0.535 ± 0.015 | 77.2% | 0.640 ± 0.007 | 0.511 ± 0.033 | +0.129 ± 0.029 | -0.102 ± 0.066 |
| v6, first_piece=queue | 538.3 ± 10.2 | 286.15 ± 6.38 | -283.36 ± 8.75 | 0.513 ± 0.009 | 0.564 ± 0.011 | 74.6% | 0.618 ± 0.004 | 0.601 ± 0.017 | +0.018 ± 0.016 | +0.045 ± 0.039 |

**Queue rebuild, eager, seeds 1-20: passive fills that joined an existing queue. FIFO exact = nothing rebuilt as still ahead at the fill; pulled = share of the orders ahead at placement that left by a cancel or move (not an execution) before the fill; swept = the level was empty after the fill's timestamp (ticks per fill; not rebuilt for same_price=keep, whose message file writes a same-price move as a delete and an add although the order keeps its place)**

| Variant | Join fills | FIFO exact | Ahead pulled | Swept | Swept: markout 60 s | Swept: spread - markout | Not swept: markout 60 s | Not swept: spread - markout |
|---|---|---|---|---|---|---|---|---|
| v8 (default) | 7,382 | 100.0% | 45.8% ± 0.7% | 35.7% ± 0.7% | 1.257 ± 0.067 | -0.581 ± 0.062 | 0.398 ± 0.040 | +0.118 ± 0.039 |
| v8, move_mode=split | 6,274 | 100.0% | 48.7% ± 0.6% | 33.3% ± 1.0% | 1.178 ± 0.119 | -0.433 ± 0.094 | 0.304 ± 0.043 | +0.214 ± 0.042 |
| v8, same_price=keep | 7,176 | - | - | 35.9% ± 1.0% | 1.095 ± 0.073 | -0.399 ± 0.075 | 0.383 ± 0.040 | +0.133 ± 0.039 |
| v8, first_piece=v6 | 4,690 | 100.0% | 50.8% ± 0.8% | 29.6% ± 1.3% | 1.131 ± 0.097 | -0.369 ± 0.087 | 0.352 ± 0.049 | +0.161 ± 0.049 |
| v8, move_react=off | 5,197 | 100.0% | 45.9% ± 0.7% | 30.9% ± 0.8% | 0.735 ± 0.040 | -0.156 ± 0.039 | 0.304 ± 0.024 | +0.205 ± 0.024 |
| v6 (default) | 5,174 | 100.0% | 50.9% ± 0.6% | 33.7% ± 1.3% | 0.827 ± 0.071 | +0.020 ± 0.074 | 0.243 ± 0.034 | +0.277 ± 0.034 |
| v6, first_piece=queue | 7,881 | 100.0% | 45.3% ± 0.5% | 39.1% ± 1.0% | 0.938 ± 0.043 | -0.159 ± 0.048 | 0.354 ± 0.029 | +0.173 ± 0.029 |

**Market statistics without the market maker (20 seeds, calibrate.py's measures; depth = median orders and shares at the best bid; 1 s move = mid move against the resting order 1 s after an execution, ticks)**

| Variant | Spread 1 tick | Price moves/h | Reversals | Best bid orders (median) | Best bid qty (median) | Trades/s | 1 s move vs resting |
|---|---|---|---|---|---|---|---|
| Real (MSFT 2012-06-21) | 98.02% | 480 | 46.28% | 17.000 | 7,300 | 1.822 | 0.888 |
| v8 (default) | 98.56% ± 0.07% | 303 ± 13 | 68.72% ± 0.69% | 14.350 ± 0.372 | 7,716 ± 191 | 1.524 ± 0.032 | 0.566 ± 0.026 |
| v8, move_mode=split | 99.58% ± 0.03% | 196 ± 13 | 70.75% ± 0.87% | 20.350 ± 0.599 | 10,830 ± 291 | 1.241 ± 0.032 | 0.561 ± 0.046 |
| v8, same_price=keep | 98.69% ± 0.07% | 275 ± 13 | 68.09% ± 0.53% | 15.300 ± 0.448 | 8,090 ± 269 | 1.456 ± 0.043 | 0.523 ± 0.027 |
| v8, first_piece=v6 | 99.20% ± 0.07% | 152 ± 12 | 67.93% ± 0.85% | 19.100 ± 0.470 | 10,021 ± 264 | 1.117 ± 0.038 | 0.521 ± 0.047 |
| v8, move_react=off | 99.11% ± 0.03% | 208 ± 8 | 84.95% ± 0.82% | 19.800 ± 0.247 | 10,380 ± 124 | 1.243 ± 0.020 | 0.350 ± 0.028 |
| v6 (default) | 98.47% ± 0.14% | 245 ± 21 | 73.51% ± 0.57% | 20.200 ± 0.516 | 9,876 ± 302 | 1.283 ± 0.052 | 0.651 ± 0.057 |
| v6, first_piece=queue | 97.78% ± 0.10% | 411 ± 17 | 73.77% ± 0.40% | 15.600 ± 0.380 | 7,732 ± 201 | 1.578 ± 0.037 | 0.606 ± 0.040 |

## Competing market makers

**Options.** `mm2=1` adds a second market maker with its own full set of settings: the same keys as the first, prefixed `mm2_` (`mm2_offset`, `mm2_size`, `mm2_skew`, `mm2_limit`, `mm2_policy`, `mm2_tol`, `mm2_latency`, `mm2_rebate`, `mm2_take_fee`), with the same defaults. It needs `mm=1`. Each market maker has its own quotes, inventory, cash, fees and files: the first writes `<prefix>_mm_orders.csv`, `_mm_fills.csv` and `_mm_pnl.csv` and the `mm:` lines on stderr, the second `<prefix>_mm2_orders.csv`, `_mm2_fills.csv` and `_mm2_pnl.csv` and the same lines starting with `mm2:`. With two, stderr also gets one `sim:` line (trades between them, and how often one event triggered both with the same latency and which went first) and one line per market maker (its fills with the other, and how many as taker). Example: `mm=1 offset=0 policy=eager mm2=1 mm2_offset=1 mm2_policy=patient mm2_tol=2 mm2_latency=5`.

**One market maker is unchanged.** With one market maker, or none, every output is byte-identical to the binary from before this change. This was checked for v4-v8, seeds 1 and 2, 3,600 s: without the market maker, the baseline eager one without and with fees, patient tol 1 at 50 ms with the high-tier fees, eager offset 1 at 5 ms, eager with informed flow f = 0.4, and `mm2=0` with other `mm2_` settings given: 80 run pairs, 500 output files including stderr, all identical. The single-market-maker rows below also reproduce the 60-seed [Results](#results) exactly.

**How the two interact.**

- **Reference price.** Each market maker leaves out only its own orders when it computes its reference bid, ask and mid. The other's orders are part of the book, like any background order. This holds for its quotes, the mid recorded at its fills, its markouts and its profit.
- **What they react to.** Each reacts, as one market maker does, to every background event (a new order, a cancel or a move) and to its own fills as taker. A trade between the two triggers both. They do not react to each other's quote changes as such: one sees the other's new quotes the next time it reacts. The first version also triggered each on every quote change of the other. With reactions delayed by latency, or computed from the book as it was at the event, the two then chased each other's old quotes without end: on v6 seed 1 at latency 0 the two placed 285,602 orders at one timestamp before the run hit the order capacity.
- **Latency.** A market maker with latency L > 0 acts L after the event, on the book as it was at the event, as before. With latency 0 it acts at once, on the book as it is when it acts. So when both have latency 0, the second to act sees the first one's new quotes.
- **Who goes first.** When one event triggers both with the same latency, their order is drawn at random for that event, from a separate random stream seeded from the seed. The background's random draws are therefore unchanged, and neither market maker is favoured: in the experiments below, `mm2` went first after 49.9-50.0% of millions of such events. With different latencies the one with the shorter latency acts first. Reactions due at the same moment from different events go in the order of the events.
- **Trades between them.** A quote can cross the other market maker's resting quote, usually because it was computed from a delayed book. The trade is in the trades file once and in both fills files: as taker (paying the take fee) for the incoming order, and passive (earning the rebate) for the resting one.

**Checks.** `sim_check.py` adds four runs with two market makers (seed 1, 600 s): two identical eager ones on v6 at latency 0; two identical eager ones on v8 at 1 ms with fees; and on v6 and v8 an eager one at 5 ms with the base rebate against a patient tol 1 one at 50 ms with the high-tier rebate. For each market maker it runs the same accounting checks as for one, on its own files and its own stderr lines. It also checks that their order ids are disjoint, that every trade between them is in both fills files, that every fill's taker flag marks the incoming (later) order, and that the counts on stderr match. The eager-patient runs have 21 (v6) and 20 (v8) trades between the two. All trades are identical in `ob` and `brute`.

### What was run

`python mm_compete.py` (standard library only; `--seeds 60` is the default) runs 18 settings on v6 (`data\calib\MSFT.params`, the main market) and v8 (`data\calib\MSFT_v8.params`, the robustness market), seeds 1-60, one simulated hour each: 2,160 runs, 998.0 s (16 min 38 s) on a 16-process pool. Every market maker starts from the baseline of [Results](#results): `offset=0 size=100 skew=0.5 limit=1000 policy=eager latency=0 rebate=0.0020 take_fee=0.0030`. The settings are: no market maker, one, two identical ones; speed races with latencies (0, 0), (0, 1 ms), (0, 5 ms) and (1 ms, 5 ms); eager against patient tol 2; offset 0 against offset 1; the same with informed flow f = 0.4 (`sigma=0.4004`) for no, one and two market makers and the four races; and, as references, one market maker alone at 1 ms, at 5 ms, patient tol 2 and offset 1. For no, one and two market makers it measures the market with `calibrate.py`'s code from the message file (market makers' orders included). For every run with a market maker it rebuilds the book from the message file and marks each passive fill whose price had no background order when the aggressive order arrived (an "MM-only level"). Outputs are in `data\mm\compete\` (git-ignored): `report.txt` and `tables.md` (all tables, including the ones left out here), `results.csv` and `runs.csv`. `--reuse` rebuilds the tables from the saved runs in a few seconds. The one-market-maker runs reproduce the 60-seed [Results](#results) exactly (for example $91.29 ± 3.07 and $39.09 ± 5.90 at the baseline, and the same market-impact numbers).

**How to read.** As in [Results](#results): dollars per simulated hour, mean ± standard error over seeds, with median and 5th percentile (P5) where shown; Δ is a paired difference (same seed and market), and * marks more than 2 standard errors. "mm" and "mm2" are the two slots; in a head-to-head the first-named setting is `mm`. "Δ vs alone" compares a market maker with the same settings running alone on the same seed.

**Runaway hours.** In 14 of the 1,440 runs with two market makers, the price ran away: its range within the hour exceeded 150 ticks, up to 1,177 ticks (v6 seed 46, two identical market makers: $30.92 to $42.59 in about two minutes). The largest range in any of the 480 runs with one market maker is 123 ticks, and all but one are at most 80. A runaway hour loses hundreds to thousands of dollars for each market maker and decides the mean of the setting: on v6, two identical market makers make -$144 ± $147 each on average, but +$12.28 at the median. Each experiment is therefore reported twice: on all 60 seeds, and leaving out every seed on which any run in that comparison ran away (all such seeds are listed below). Where the two disagree the text says so. The mechanism is explained under the surprises.

### Results in plain words

**1. One market maker vs two identical ones.** Competition does not split the profit, it destroys most of it.

- **Per market maker.** Without runaways each of the two makes $2.89 ± 6.10 an hour on v6 and -$5.07 ± 7.47 on v8, against $91.51 and $39.09 alone: $89 (12 standard errors) and $44 (6 standard errors) less. With the runaway seed v6 is -$144 ± $147, within noise of anything, but the median (+$12.28) tells the same story.
- **Both together.** The two together make less than one alone: $5.78 ± 12.20 against $91.51 on v6 (Δ -$85.73 ± 12.92) and -$10.14 ± 14.94 against $39.09 on v8 (Δ -$49.23 ± 13.95), both significant. v6 and v8 agree.
- **Where it goes.** Fills and rebates are not the problem: each gets 307 (v6) and 455 (v8) fills an hour against 356 and 487 alone, so together they trade more, and their rebates add up to more than one alone earns. The loss is in the trading: gross profit per market maker falls from $25.42 to -$53.75 on v6 (without seed 46) and from -$50.12 to -$88.92 on v8, and the 1 s markout rises from 0.51 to 0.79-0.81 ticks (v6) and from 0.59 to 0.75 (v8). Neither slot is favoured: first minus second is -$0.52 ± 2.03 (v6) and $0.79 ± 1.59 (v8), and in 5.8 million (v6) and 4.5 million (v8) same-latency events `mm2` went first 49.99% of the time.
- **Why: the two prop each other up.** Each counts the other's quote as book. When the background leaves a price, two market makers at that price each see the other there and stay; one alone would have moved to the next background level. Such a level is thin (two 100-share quotes), and in both markets an aggressive parent order hits a best quote of under 1,000 shares at 0.54 per second per side, against 0.06 at 8,000 or more. So these levels are swept, and the price goes through to the background behind them. On v8, 6.7% of passive fills are at such MM-only levels (3.4% alone), with a 1 s markout of 1.58 ticks against 0.71 for the other fills, and a loss of 0.82 ticks per share after 60 s (spread earned minus markout), against 0.18 for the others.
- **Market statistics.** With two market makers the spread is at 1 tick 99.76% (v6) and 99.75% (v8) of the time, against 98.50% and 98.56% without and 98.90% and 99.37% with one, and the best bid holds about 2 more orders. The price moves less often (v6 242 → 287 → 143 moves an hour for 0, 1, 2 market makers; v8 296 → 283 → 225), but it reverses less (v6 73.6% → 70.5% → 55.3%; v8 68.5% → 59.4% → 50.8%; real MSFT 46.3%), and the 10 s mid change grows (v6 0.80 → 0.84 → 1.05 ticks without seed 46; v8 0.86 → 1.05 → 1.19). Background trades fall by 0.13-0.14 a second (8-9%) on both markets. All of these differences between 0 and 2 market makers are significant on both markets, except all trades on v6, and the 10 s mid change on v6 only without seed 46. So two market makers make the quote tighter and the price stickier, and when it moves, it keeps going.

**2. Speed race.** The faster market maker wins every race, on both markets, by more than 2 standard errors, except 0 vs 1 ms on v6 over all seeds (+$10.66 ± 8.36, because of the runaway on seed 26; +$15.55 ± 2.96 without it). With equal latency (0, 0) neither wins.

- **Size.** Faster minus slower, per hour: 0 vs 1 ms +$15.55 ± 2.96 (v6) and +$24.51 ± 2.07 (v8); 0 vs 5 ms +$21.37 ± 2.47 and +$45.69 ± 3.63; 1 vs 5 ms +$14.94 ± 2.85 and +$36.03 ± 4.14 (without runaway seeds; over all seeds the 5 ms races give the same numbers within $0.5). v6 and v8 agree on the direction; the gap on v8 is about twice v6's.
- **How the faster one wins.** Mostly by being first in the queue: it gets 22-28 more fills an hour on v6 and 40-58 on v8, so more rebate ($4.5-6 an hour on v6, $8.5-14 on v8) and more spread. The slower one's quotes, computed from an older book, cross the book: it takes liquidity 4-10 times an hour on v6 and 9-22 on v8, mostly from the faster market maker (4-7 and 8-18 trades between them an hour), and pays the take fee. The markouts of the two are nearly equal (within 0.05 ticks), so the slower one is not picked off much more; it is simply behind in the queue.
- **Speed matters more with a competitor, especially on v8.** Alone, 1 ms and 5 ms cost $14.92 ± 4.38 and $20.41 ± 4.72 an hour on v6, and on v8 they cost nothing detectable (+$13.35 ± 7.36 and +$6.60 ± 14.44, the open question in [Results](#results)). Against a competitor at 0 ms, being 1 ms behind costs $15.55 on v6 and $24.51 on v8, and 5 ms behind costs $21 and $46. So on v6 the race adds little to what latency costs alone, and on v8 it turns "latency does not matter" into a clear cost.
- **But winning the race is small next to sharing the market.** Even the faster market maker earns $63-89 an hour less than alone on v6 and $28-44 less on v8.

**3. Eager vs patient tol 2, head to head.** The head-to-head nearly erases each market's preference. Alone, eager beats patient by $47.98 on v6 and patient beats eager by $18.10 on v8. Head to head, eager leads by $8.52 ± 3.94 on v6 (2.2 standard errors, without the two runaway seeds; $0.64 ± 19.03 over all seeds) and the two are level on v8 (-$4.28 ± 4.63; all seeds -$1.30 ± 5.44). So v6 still leans to eager and v8 shows no difference; the markets no longer disagree significantly. Both lose against being alone: eager $82 (v6) and $28 (v8), patient $41 and $42. The patient market maker keeps its fills (149 and 211 an hour against 143 and 199 alone) but its fills get much worse: 1 s markout 1.42 and 1.07 ticks against 0.94 and 0.72 alone, and 13.7% (v6) and 7.8% (v8) of its passive fills are at MM-only levels (7.9% and 4.0% alone). Its older quote now counts as book for the eager one, which joins it there, and the pair holds the level after the background has left.

**4. Offset 0 vs offset 1, head to head.** Offset 0 wins: +$23.36 ± 3.51 (v6) and +$18.46 ± 4.47 (v8) an hour without runaway seeds, both significant; over all seeds both are within noise (+$29.37 ± 20.80 and -$8.25 ± 27.06), because this setting had the most runaways (4 of 120 runs). v6 and v8 agree. Alone, offset 0 beats offset 1 by $63.09 (v6) and $14.51 (v8). Head to head the offset-1 market maker loses money (-$11.53 ± 4.47 and -$6.69 ± 2.77, against +$27.87 and +$24.58 alone), and offset 0 makes only $11.83 and $11.76. The offset-1 quote sits one tick behind the best including the offset-0 quote; it is filled mostly after the level in front of it has been swept, so its 1 s markout is 2.49 (v6) and 1.79 (v8) ticks over all seeds, against 1.09 and 1.05 alone.

**5. Informed flow f = 0.4.** The results of 1 and 2 hold with informed flow, and the costs roughly add up.

- **One vs two.** Each of two identical market makers makes -$41.38 ± 12.46 (v6) and -$47.22 ± 10.54 (v8) without runaway seeds, against $51.54 and -$6.73 alone: $93 and $40 less, as without informed flow. Together they lose $83 and $94 an hour. Informed flow costs the single market maker about $40-46 an hour and each of the two about $42-44. Over all seeds the numbers are $14-18 worse per market maker (two runaway seeds), with the same conclusions.
- **Speed race.** Faster minus slower: 0 vs 1 ms +$13.36 ± 2.29 (v6) and +$17.67 ± 3.45 (v8); 0 vs 5 ms +$16.66 ± 4.98 and +$38.22 ± 3.55; 1 vs 5 ms +$20.17 ± 3.30 and +$34.88 ± 2.91 (all seeds; without runaway seeds within $4). Equal latency: -$2.30 ± 4.80 and $2.17 ± 4.93. So informed flow does not change the value of speed, and every market maker in every race loses money on average.
- **Market statistics** move as without informed flow: two market makers keep the spread at 1 tick 99.8% of the time and cut reversals from 71.2% to 47.6% (v6) and from 65.6% to 45.6% (v8).

### What it says about competition and speed

- **Competition.** In this simulator the market supports one baseline market maker profitably, not two: the second one does not take half the profit, it takes away almost all of it, on both markets, with and without informed flow. The cause is not the split of fills but the two market makers referencing each other's quotes, which keeps them at levels the background has left and makes those levels targets for aggressive orders.
- **Speed.** Among equals, the faster one wins, by $15-21 an hour on v6 and $25-46 on v8, mainly through queue priority. The advantage is large compared with the gap between them and small compared with what both lose by competing.

### Surprises

1. **The two together make less than one alone** ($5.78 against $91.51 on v6, -$10.14 against $39.09 on v8, without runaway seeds).
2. **The price can run away.** In 14 of 1,440 two-market-maker hours (about 1%) the price moved more than 150 ticks, never with one market maker. Inspection of two of them (v6 seed 46, two identical; v8 seed 1, offset 0 vs offset 1) shows the same mechanism: both market makers are short at once (the same buying sweeps hit both), so the skew moves each bid |shift| ticks above the best bid excluding its own order, which is the other's bid. Each background event lets each outbid the other again, a few ticks at a time, and each ask is likewise set |shift| ticks above the other's ask. Once no background order is left near the price on the ask side, nothing anchors them: on v6 seed 46 the bids went from $30.93 to $31.38 in 0.6 s, and the price settled near $42.6. The background, which places its orders relative to the best quotes, follows. This needs the rule asked for here (each market maker counts the other's orders as normal book), inventory skew, and a background without a fundamental value. A real market maker would see the price leave every other reference. These hours are a failure mode of the model, not an estimate of real risk.
3. **The two market makers make the price more persistent:** reversals fall from 73.6% to 55.3% (v6) and from 68.5% to 50.8% (v8), toward the real 46.3%. This comes from the market makers' behaviour, not from a better background, so it is not evidence that either market is more realistic.
4. **On v8, latency did not matter alone but matters in a race** (being 1 ms behind a competitor costs $24.51 ± 2.07).
5. **Head to head, eager and patient end up close on both markets,** although alone they differ by $48 (v6) and $18 (v8) in opposite directions.

**Limits.** The two market makers react to each other only through the book at their next reaction (see How the two interact); runaway hours are left in the main tables and taken out only in the robustness tables; the MM-only level split depends on the timestamp grouping of executions (an aggressive order's executions share one timestamp). Each market maker sees the other only as book, with no notion of who the other is.

**One market maker vs two identical ones: profit per market maker ($ per hour); v6 without seed 46 = leaving out the runaway seed**

| | v6, all 60 seeds | v6 without seed 46 | v8, all 60 seeds (no runaway) |
|---|---|---|---|
| Alone (median, P5) | 91.29 ± 3.07 (89.55, 56.91) | 91.51 ± 3.11 (90.14, 56.54) | 39.09 ± 5.90 (50.63, -6.06) |
| Each of two, mean of the two (median, P5) | -144.25 ± 147.27 (12.28, -105.16) | 2.89 ± 6.10 (12.66, -84.44) | -5.07 ± 7.47 (5.79, -87.10) |
| Each of two - alone | -235.54 ± 147.09 | -88.62 ± 7.15 * | -44.16 ± 7.68 * |
| Total of both | -288.51 ± 294.53 | 5.78 ± 12.20 | -10.14 ± 14.94 |
| Total of both - alone | -379.79 ± 294.34 | -85.73 ± 12.92 * | -49.23 ± 13.95 * |
| First - second | -14.02 ± 13.65 | -0.52 ± 2.03 | 0.79 ± 1.59 |
| Gross trading profit, each of two (alone) | -200.85 ± 147.25 (25.30) | -53.75 ± 6.88 (25.42) | -88.92 ± 8.47 (-50.12) |
| Rebates, each of two (alone) | 56.60 ± 1.31 (65.98) | - | 83.85 ± 1.90 (89.22) |
| Fills per hour, each of two (alone) | 306.5 ± 7.0 (356.2) | - | 455.2 ± 10.2 (486.5) |

**Speed race and head-to-heads: paired difference, first-named minus second ($ per hour), all seeds and without runaway seeds; activity over all seeds**

| Pair | v6 all | v6 without runaways | v8 all | v8 without runaways | Extra fills/h of first, v6 / v8 | Taker fills/h of second, v6 / v8 | Trades between them/h, v6 / v8 |
|---|---|---|---|---|---|---|---|
| 0 ms vs 0 ms | -14.02 ± 13.65 | -0.69 ± 2.10 | 0.79 ± 1.59 | 0.91 ± 1.61 | 4.0 ± 1.9 / -1.3 ± 2.3 | 0 / 0 | 0 / 0 |
| 0 ms vs 1 ms | 10.66 ± 8.36 | 15.55 ± 2.96 * | 28.38 ± 4.37 * | 24.51 ± 2.07 * | 28.1 / 47.7 | 3.9 / 8.8 | 3.6 / 8.4 |
| 0 ms vs 5 ms | 20.90 ± 2.44 * | 21.37 ± 2.47 * | 45.60 ± 3.57 * | 45.69 ± 3.63 * | 24.3 / 57.8 | 9.6 / 21.6 | 7.4 / 17.8 |
| 1 ms vs 5 ms | 14.94 ± 2.75 * | 14.94 ± 2.85 * | 35.98 ± 4.07 * | 36.03 ± 4.14 * | 22.2 / 40.1 | 6.4 / 12.6 | 6.5 / 12.5 |
| 0 vs 1 ms, f = 0.4 | 13.36 ± 2.29 * | 13.28 ± 2.37 * | 17.67 ± 3.45 * | 19.93 ± 2.64 * | | | |
| 0 vs 5 ms, f = 0.4 | 16.66 ± 4.98 * | 20.50 ± 2.79 * | 38.22 ± 3.55 * | 38.56 ± 3.59 * | | | |
| 1 vs 5 ms, f = 0.4 | 20.17 ± 3.30 * | 20.11 ± 3.41 * | 34.88 ± 2.91 * | 35.12 ± 2.95 * | | | |
| Eager vs patient tol 2 | 0.64 ± 19.03 | 8.52 ± 3.94 * | -1.30 ± 5.44 | -4.28 ± 4.63 | 173.7 / 270.5 | 0 / 0 | 0 / 0 |
| Offset 0 vs offset 1 | 29.37 ± 20.80 | 23.36 ± 3.51 * | -8.25 ± 27.06 | 18.46 ± 4.47 * | 230.7 / 388.1 | 0 / 0 | 0 / 0 |

**Each market maker against being alone with the same settings ($ per hour, paired; without runaway seeds)**

| Setting | First (mm) v6 | Second (mm2) v6 | First (mm) v8 | Second (mm2) v8 |
|---|---|---|---|---|
| Two identical | -89.44 ± 7.73 * | -88.75 ± 7.16 * | -43.76 ± 7.92 * | -44.67 ± 7.79 * |
| 0 ms vs 1 ms | -87.13 ± 8.88 * | -86.30 ± 10.70 * | -35.99 ± 12.23 * | -73.14 ± 11.90 * |
| 0 ms vs 5 ms | -67.71 ± 6.26 * | -69.04 ± 5.85 * | -30.88 ± 12.02 * | -83.28 ± 15.73 * |
| 1 ms vs 5 ms | -62.59 ± 9.39 * | -73.87 ± 8.99 * | -27.90 ± 8.87 * | -58.02 ± 16.29 * |
| Eager vs patient tol 2 | -81.63 ± 8.49 * | -41.37 ± 8.96 * | -28.25 ± 9.00 * | -41.51 ± 6.68 * |
| Offset 0 vs offset 1 | -79.00 ± 9.13 * | -39.40 ± 5.41 * | -27.12 ± 8.24 * | -31.27 ± 2.99 * |
| Two identical, f = 0.4 | -92.41 ± 12.81 * | -93.43 ± 13.80 * | -41.26 ± 13.47 * | -39.72 ± 12.69 * |

**1. Market statistics with 0, 1 and 2 market makers (calibrate.py's measures from the message file, market makers' orders included; background trades from the trades file)**

| Statistic | 0 MM v6 | 1 MM v6 | 2 MM v6 | Δ 1-0 v6 | Δ 2-0 v6 | Δ 2-1 v6 | 0 MM v8 | 1 MM v8 | 2 MM v8 | Δ 1-0 v8 | Δ 2-0 v8 | Δ 2-1 v8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Spread at 1 tick (time share, %) | 98.50 ± 0.07 | 98.90 ± 0.05 | 99.76 ± 0.01 | 0.40 ± 0.07 * | 1.27 ± 0.06 * | 0.86 ± 0.06 * | 98.56 ± 0.04 | 99.37 ± 0.02 | 99.75 ± 0.01 | 0.81 ± 0.05 * | 1.19 ± 0.04 * | 0.38 ± 0.02 * |
| Mean spread (ticks) | 1.0271 ± 0.0018 | 1.0231 ± 0.0020 | 1.0057 ± 0.0008 | -0.0040 ± 0.0025 | -0.0213 ± 0.0019 * | -0.0174 ± 0.0023 * | 1.0205 ± 0.0009 | 1.0096 ± 0.0005 | 1.0041 ± 0.0003 | -0.0109 ± 0.0010 * | -0.0164 ± 0.0008 * | -0.0055 ± 0.0005 * |
| Orders at the best bid (median) | 20.25 ± 0.29 | 20.85 ± 0.27 | 22.40 ± 0.24 | 0.60 ± 0.35 | 2.15 ± 0.31 * | 1.55 ± 0.35 * | 14.43 ± 0.22 | 15.27 ± 0.21 | 16.48 ± 0.26 | 0.83 ± 0.32 * | 2.05 ± 0.36 * | 1.22 ± 0.32 * |
| Shares at the best bid (median) | 9,948 ± 159 | 9,941 ± 132 | 10,363 ± 131 | -7 ± 193 | 415 ± 172 * | 422 ± 188 * | 7,759 ± 122 | 7,815 ± 125 | 8,164 ± 154 | 55 ± 180 | 405 ± 195 * | 350 ± 181 |
| Price moves per hour | 241.6 ± 9.8 | 286.6 ± 11.6 | 142.5 ± 5.2 | 45.0 ± 12.1 * | -99.1 ± 10.2 * | -144.1 ± 13.3 * | 295.7 ± 8.0 | 282.9 ± 7.8 | 225.2 ± 6.8 | -12.8 ± 11.1 | -70.6 ± 10.4 * | -57.7 ± 9.5 * |
| Price moves that reverse (%) | 73.56 ± 0.39 | 70.53 ± 0.38 | 55.27 ± 0.80 | -3.03 ± 0.51 * | -18.29 ± 0.89 * | -15.27 ± 0.82 * | 68.48 ± 0.35 | 59.43 ± 0.34 | 50.76 ± 0.54 | -9.05 ± 0.48 * | -17.72 ± 0.61 * | -8.67 ± 0.65 * |
| Mid change std over 10 s (ticks) | 0.804 ± 0.029 | 0.835 ± 0.034 | 1.953 ± 0.908 | 0.030 ± 0.039 | 1.149 ± 0.911 | 1.119 ± 0.909 | 0.864 ± 0.020 | 1.048 ± 0.036 | 1.186 ± 0.063 | 0.184 ± 0.037 * | 0.322 ± 0.062 * | 0.138 ± 0.060 * |
| Trades per second (all) | 1.266 ± 0.024 | 1.347 ± 0.024 | 1.303 ± 0.020 | 0.082 ± 0.027 * | 0.038 ± 0.026 | -0.044 ± 0.031 | 1.509 ± 0.021 | 1.576 ± 0.022 | 1.624 ± 0.027 | 0.067 ± 0.030 * | 0.114 ± 0.033 * | 0.047 ± 0.032 |
| Trades per second (background only) | 1.401 ± 0.026 | 1.384 ± 0.022 | 1.269 ± 0.018 | -0.017 ± 0.026 | -0.132 ± 0.024 * | -0.115 ± 0.027 * | 1.651 ± 0.021 | 1.582 ± 0.021 | 1.512 ± 0.021 | -0.068 ± 0.028 * | -0.139 ± 0.029 * | -0.070 ± 0.027 * |

**Runs whose mid moved over a range of more than 150 ticks within the hour (largest with one market maker in any setting: 123 ticks)**

| Setting | Market | Seed | Mid range (ticks) | Net mm $ | Net mm2 $ | Max \|inv\| mm | Max \|inv\| mm2 |
|---|---|---|---|---|---|---|---|
| two identical | v6 | 46 | 1,177 | -9,231.05 | -8,420.48 | 1000 | 909 |
| latency 0 vs 1 ms | v6 | 8 | 151 | -822.90 | -393.71 | 618 | 373 |
| latency 0 vs 1 ms | v6 | 26 | 215 | -1,255.10 | -1,422.50 | 1000 | 1000 |
| latency 0 vs 1 ms | v8 | 26 | 151 | -556.21 | -812.91 | 739 | 799 |
| eager vs patient tol 2 | v6 | 5 | 438 | -1,566.80 | -589.91 | 478 | 444 |
| eager vs patient tol 2 | v6 | 56 | 708 | -3,621.51 | -4,142.96 | 807 | 800 |
| eager vs patient tol 2 | v8 | 26 | 168 | -319.46 | -493.99 | 348 | 486 |
| offset 0 vs offset 1 | v6 | 2 | 874 | -3,760.29 | -4,225.05 | 480 | 549 |
| offset 0 vs offset 1 | v6 | 16 | 609 | -2,496.59 | -3,284.70 | 562 | 691 |
| offset 0 vs offset 1 | v6 | 44 | 493 | -2,282.76 | -1,460.89 | 500 | 320 |
| offset 0 vs offset 1 | v8 | 1 | 956 | -5,444.77 | -3,860.90 | 723 | 525 |
| two identical, f = 0.4 | v6 | 24 | 215 | -1,187.61 | -989.42 | 380 | 300 |
| two identical, f = 0.4 | v8 | 57 | 183 | -761.79 | -983.03 | 464 | 623 |
| latency 0 vs 5 ms, f = 0.4 | v6 | 28 | 226 | -1,295.11 | -1,065.48 | 1000 | 1000 |

**Passive fills at a price with no background order when the aggressive order arrived (only market makers there), 60 seeds pooled (v6 two identical includes the runaway seed 46); quantity-weighted markouts and spread earned (fill price vs mid at the fill), ticks per share**

| Setting | MM-only fills v6 | Share of passive fills v6 | Markout 1 s, MM-only v6 | Markout 1 s, others v6 | Spread - markout 60 s, MM-only v6 | Spread - markout 60 s, others v6 | MM-only fills v8 | Share of passive fills v8 | Markout 1 s, MM-only v8 | Markout 1 s, others v8 | Spread - markout 60 s, MM-only v8 | Spread - markout 60 s, others v8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| one market maker | 1,797 | 8.4% | 0.639 | 0.511 | 0.526 - 0.596 = -0.070 | 0.621 - 0.544 = +0.078 | 981 | 3.4% | 0.666 | 0.600 | 0.359 - 0.421 = -0.063 | 0.556 - 0.666 = -0.110 |
| two identical | 3,811 | 10.4% | 2.679 | 0.744 | 0.680 - 4.075 = -3.394 | 0.567 - 1.034 = -0.467 | 3,670 | 6.7% | 1.583 | 0.711 | 0.650 - 1.471 = -0.821 | 0.547 - 0.728 = -0.182 |
| one, f = 0.4 | 1,700 | 8.9% | 0.589 | 0.537 | 0.464 - 0.117 = +0.347 | 0.643 - 0.621 = +0.023 | 1,016 | 3.7% | 0.752 | 0.648 | 0.346 - 0.292 = +0.054 | 0.567 - 0.716 = -0.149 |
| two identical, f = 0.4 | 3,112 | 9.5% | 2.689 | 0.846 | 0.884 - 2.027 = -1.143 | 0.593 - 0.885 = -0.292 | 3,258 | 6.6% | 1.899 | 0.750 | 0.613 - 1.502 = -0.889 | 0.554 - 0.839 = -0.285 |
