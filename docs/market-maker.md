# Market maker

The market maker is an optional agent inside `sim.cpp`, turned on with `mm=1` and `key=value` settings: `offset`, `size`, `skew`, `limit`, `policy` (`eager` or `patient`), `tol` and `latency`. It writes `<prefix>_mm_orders.csv`, `<prefix>_mm_fills.csv` (with the mid 1, 10 and 60 s after each fill, and whether the fill was as taker) and `<prefix>_mm_pnl.csv` (one row per simulated second), and prints a summary on stderr. `sim_check.py` checks that its fills are exactly the engine's trades with its orders, and that its accounting is exact (see [Market simulator](simulator.md#market-simulator)).

## Fees and rebates

**Options.** `rebate=<dollars per share>` is earned on the market maker's passive fills, when an incoming order trades with its resting quote. `take_fee=<dollars per share>` is paid on its aggressive fills, when a quote it sends crosses the book on arrival, which can happen with `latency` because the quote was computed from a book that has since changed. Both default to 0, take at most 4 decimals and at most $1. Example: `rebate=0.0029 take_fee=0.0030`. Fees only change the accounting, not what the market maker does. With both 0 or both left out, every output is byte-identical to the binary from before fees were added (checked for v4-v8, seeds 1 and 2, 3,600 s, without the market maker and with two market-maker settings).

**Exact accounting.** Money is counted in integer units of $0.0001: a tick ($0.01) is 100 units, so a half-tick mid is 50 units and a fee of $0.0029 is 29 units. Nothing is rounded.

- Gross trading profit = cash from trades + inventory × mid.
- Rebates earned = rebate × passive shares; fees paid = take_fee × shares taken.
- Net profit = gross trading profit + rebates earned - fees paid.

With fees on, `cash` in the pnl file and the summary includes rebates and fees, so the identity cash + inventory × mid = profit (the net profit) still holds exactly. The pnl file gains three columns, `gross_profit`, `rebates` and `fees` (4 decimals), and stderr reports the gross trading profit (= spread earned + inventory profit), the rebates and fees with the shares they were paid on, the net profit, and the maximum drawdown of the per-second net profit. `sim_check.py` recomputes rebates and fees from the fills file's `taker` column. In every pnl row it checks cash + inventory × mid = profit and gross profit + rebates - fees = profit, and it checks the last row and the summary against the fills. It runs this for a v6 run with `rebate=0.0029 take_fee=0.0030` (patient policy, which also takes liquidity), and for a v6 run that adds the informed-flow stress test.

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

This is one seed, so it shows how the accounting works and does not measure an effect. For example, the markouts here fall as f rises, against what the 20-seed side-effect table in the simulator docs shows for the market as a whole. Two things hold by construction and do not depend on the seed:

- Fees change only the accounting: with and without them, the fills, gross trading profit and markouts are identical.
- This eager market maker never takes liquidity, so it pays no take fee, and the rebate is $0.0029 × its traded shares (29,880 at f = 0).

On this seed the rebate is most of the net profit at every level: $86.65 of $89.69 at f = 0. At f = 0.8, the rebate turns a $8.05 trading loss into a $31.85 net profit. The informed flow is a stress test, not part of the validated simulator.

## Results

**What was run.** `python mm_experiments.py` (standard library only) runs every distinct setting of the seven experiments below on v6 (`data\calib\MSFT.params`, the main market) and v8 (`data\calib\MSFT_v8.params`, the robustness market), seeds 1-20, one simulated hour each, plus the same seeds without the market maker. That is 26 market-maker settings (duplicates between experiments run once) and 1 without, × 2 markets × 20 seeds = 1,080 runs. On a 16-process pool they took 94.6 s (1 min 35 s in all), and a second full run gave identical numbers. Outputs are in `data\mm\` (git-ignored): `results.csv` (every statistic below with its mean, standard error and n), `runs.csv` (one row per run), `tables.md` and `report.txt`. Each run's `_message.csv` and `_orders.txt` are deleted, because the experiments do not use them.

**Baseline:** `offset=0 size=100 skew=0.5 limit=1000 policy=eager tol=0 latency=0 rebate=0.0020 take_fee=0.0030 informed=0`, that is, the base 2012 Nasdaq rebate and the take fee. Each experiment changes one factor from the baseline; G changes two.

**How to read the tables.**

- Profit is in dollars per simulated hour; 1 tick = $0.01. Cells are mean ± standard error across the 20 seeds. "SD net" is the standard deviation of hourly net profit across seeds, and "Mean/SD" is the mean divided by it.
- Δ is the paired difference from the baseline: same seed, same market. The background is identical until the market maker's first order and then diverges, because its orders change what the background sees. Pairing therefore removes only part of the noise.
- Markouts are the quantity-weighted mid move against the market maker after its fills, mid to mid, in ticks (positive is bad). They leave out the half-spread earned and the fees.
- One v8 seed dominates v8's noise. In the baseline, seed 16 loses $220.85: inventory reaches 976 and the drawdown is $336. The other 19 seeds average $39.44, and the median of all 20 is $42.49. That seed enters every v8 paired difference, so v8 Δ values have standard errors near ±14 whatever the setting. Where it changes a conclusion, the text also gives the v8 difference without seed 16, computed from `runs.csv`. That is a sensitivity check, not the main result.
- About 50 paired comparisons are made. At 2 standard errors, one or two are expected to pass by chance.
- Informed flow (E and G) is the [stress test](simulator.md#stress-test-layer-informed-flow), not part of the validated simulator.

**Summary.**

- On v6 the baseline is the best setting tested. Every one-factor change lowers mean net profit, except two that are within noise (skew 0.25, +$13.68 ± 10.12; skew 0, -$5.13 ± 14.94) and the higher rebate, which only changes the accounting.
- v8 agrees on the direction of offset, informed flow, rebate, high skew and 200 ms latency. It disagrees on policy and small latency: on v8, patient tol 1 (+$31.51 ± 14.18) and 5 ms latency (+$34.35 ± 16.08) beat the baseline, while on v6 both lose money.
- Most of the baseline's profit is rebate. On v6 the rebate is $61.85 of $93.21 (66%). On v8 the trading itself loses $64.27 an hour and the $90.70 rebate makes the hour profitable; without a rebate the v8 baseline loses money.
- Wider quotes protect against informed flow. The paired cost of f = 0.8 falls from about $115 an hour at offset 0 to within noise of zero at offsets 2-3. At f = 0 and 0.4, however, wide quotes give up far more volume and rebate than they save.
- The market maker barely changes the market: no background statistic moves by more than 2 standard errors.

### A. Quote offset

**Best setting:** offset 0 on v6 ($93.21 ± 4.34). Every wider offset makes $69-83 less, more than 10 standard errors. On v8, offset 0 also has the highest mean ($26.42), but offset 1 ($23.04) is within noise of it (Δ -$3.39 ± 13.77). Without seed 16 the gap is -$16.10 ± 5.57, about 3 standard errors, so the two markets agree on the direction. Offset 1 has the better Mean/SD on v8 (1.45 against 0.43).

Wider quotes trade far less (334 → 8 fills an hour on v6) and earn more per share (0.31 → 0.95 ticks), but not enough to make up for the lost volume. Markouts rise with the offset (1 s: 0.47 → 2.66 ticks on v6), because a quote 3 ticks away fills only when the price runs through it. Rebates are 66%, 68%, 26% and 15% of net profit at offsets 0-3 on v6, and 343%, 58%, 36% and 21% on v8.

**A. Quote offset: profit per hour ($)**

| Setting | Net v6 | Net v8 | Δ net v6 | Δ net v8 | Gross v6 | Gross v8 | Rebates v6 | Rebates v8 | Fees v6 | Fees v8 | SD net v6 | SD net v8 | Mean/SD v6 | Mean/SD v8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| offset 0 (baseline) | 93.21 ± 4.34 | 26.42 ± 13.88 | 0 | 0 | 31.37 ± 3.92 | -64.27 ± 15.00 | 61.85 ± 2.27 | 90.70 ± 2.69 | 0.00 ± 0.00 | 0.00 ± 0.00 | 19.41 | 62.08 | 4.80 | 0.43 |
| offset 1 | 24.50 ± 3.56 | 23.04 ± 3.54 | -68.72 ± 6.72 | -3.39 ± 13.77 | 7.74 ± 3.70 | 9.60 ± 3.68 | 16.75 ± 0.96 | 13.44 ± 0.75 | 0.00 ± 0.00 | 0.00 ± 0.00 | 15.94 | 15.85 | 1.54 | 1.45 |
| offset 2 | 17.32 ± 5.01 | 5.83 ± 2.21 | -75.89 ± 6.48 | -20.60 ± 13.73 | 12.74 ± 4.86 | 3.70 ± 2.19 | 4.59 ± 0.57 | 2.12 ± 0.19 | 0.00 ± 0.00 | 0.00 ± 0.00 | 22.39 | 9.87 | 0.77 | 0.59 |
| offset 3 | 9.92 ± 3.18 | 3.70 ± 2.73 | -83.30 ± 5.22 | -22.73 ± 15.01 | 8.40 ± 3.07 | 2.93 ± 2.69 | 1.51 ± 0.24 | 0.77 ± 0.11 | 0.00 ± 0.00 | 0.00 ± 0.00 | 14.22 | 12.22 | 0.70 | 0.30 |

**A. Quote offset: activity**

| Setting | Fills/h v6 | Fills/h v8 | Δ fills v6 | Δ fills v8 | Shares v6 | Shares v8 | Net/share $ v6 | Net/share $ v8 | Net/share ticks v6 | Net/share ticks v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| offset 0 (baseline) | 333.8 ± 12.3 | 494.3 ± 14.8 | 0 | 0 | 30,924 ± 1,134 | 45,348 ± 1,346 | 0.00305 ± 0.00014 | 0.00065 ± 0.00030 | 0.305 ± 0.014 | 0.065 ± 0.030 |
| offset 1 | 87.0 ± 5.1 | 71.0 ± 4.1 | -246.8 ± 11.2 | -423.3 ± 16.5 | 8,376 ± 478 | 6,721 ± 373 | 0.00313 ± 0.00045 | 0.00367 ± 0.00051 | 0.313 ± 0.045 | 0.367 ± 0.051 |
| offset 2 | 23.6 ± 3.0 | 10.9 ± 1.0 | -310.2 ± 11.2 | -483.4 ± 14.8 | 2,293 ± 286 | 1,061 ± 96 | 0.00753 ± 0.00272 | 0.00610 ± 0.00186 | 0.753 ± 0.272 | 0.610 ± 0.186 |
| offset 3 | 7.7 ± 1.2 | 3.9 ± 0.6 | -326.1 ± 12.2 | -490.4 ± 14.7 | 757 ± 120 | 383 ± 54 | 0.00953 ± 0.00662 | -0.00047 ± 0.01015 | 0.953 ± 0.662 | -0.047 ± 1.015 |

**A. Quote offset: markouts (ticks, + = against the market maker) and risk**

| Setting | Markout 1 s v6 | Markout 1 s v8 | Markout 10 s v6 | Markout 10 s v8 | Markout 60 s v6 | Markout 60 s v8 | Max \|inv\| v6 | Max \|inv\| v8 | Max drawdown $ v6 | Max drawdown $ v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| offset 0 (baseline) | 0.465 ± 0.022 | 0.616 ± 0.015 | 0.479 ± 0.022 | 0.672 ± 0.031 | 0.498 ± 0.023 | 0.682 ± 0.030 | 353 ± 12 | 368 ± 34 | 13.99 ± 1.09 | 46.93 ± 15.90 |
| offset 1 | 1.130 ± 0.053 | 1.021 ± 0.047 | 1.191 ± 0.062 | 1.111 ± 0.055 | 1.135 ± 0.044 | 1.031 ± 0.071 | 268 ± 15 | 210 ± 8 | 14.05 ± 1.92 | 10.87 ± 2.05 |
| offset 2 | 1.679 ± 0.175 | 1.932 ± 0.104 | 1.675 ± 0.151 | 1.826 ± 0.134 | 1.638 ± 0.171 | 1.825 ± 0.220 | 203 ± 12 | 140 ± 12 | 11.23 ± 1.14 | 7.18 ± 1.08 |
| offset 3 | 2.663 ± 0.217 | 2.835 ± 0.298 | 2.524 ± 0.262 | 2.861 ± 0.363 | 2.288 ± 0.275 | 3.088 ± 0.622 | 133 ± 15 | 136 ± 18 | 9.92 ± 1.67 | 12.16 ± 1.93 |

### B. Policy

`policy=patient tol=t` keeps a quote that is up to t ticks worse than its target instead of replacing it.

**Best setting:** eager on v6. Patient tol 1-3 make $45-54 less, 7-8 standard errors. On v8, patient tol 1 is best ($57.94; Δ +$31.51 ± 14.18, 2.2 standard errors; without seed 16, +$19.32 ± 7.63), with tol 2 close behind (+$30.12 ± 16.32). **v6 and v8 disagree.** On both markets the patient policy cuts fills by 40-70% and raises the 1 s markout (v6: 0.47 → 0.78-0.94 ticks). On v8, eager quoting loses more on trading than patient does (gross -$64.27 against +$2.75 at tol 1).

With latency 0, the patient policy never crossed the book, so fees are $0 throughout B. In these experiments, taker fills come only from latency (D). Rebates are 76%, 66% and 53% of net profit for tol 1-3 on v6, and 95%, 66% and 63% on v8.

**B. Policy: profit per hour ($)**

| Setting | Net v6 | Net v8 | Δ net v6 | Δ net v8 | Gross v6 | Gross v8 | Rebates v6 | Rebates v8 | Fees v6 | Fees v8 | SD net v6 | SD net v8 | Mean/SD v6 | Mean/SD v8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| eager (baseline) | 93.21 ± 4.34 | 26.42 ± 13.88 | 0 | 0 | 31.37 ± 3.92 | -64.27 ± 15.00 | 61.85 ± 2.27 | 90.70 ± 2.69 | 0.00 ± 0.00 | 0.00 ± 0.00 | 19.41 | 62.08 | 4.80 | 0.43 |
| patient tol 1 | 48.01 ± 6.06 | 57.94 ± 5.90 | -45.20 ± 6.00 | 31.51 ± 14.18 | 11.55 ± 5.56 | 2.75 ± 6.50 | 36.46 ± 2.14 | 55.19 ± 2.38 | 0.00 ± 0.00 | 0.00 ± 0.00 | 27.11 | 26.40 | 1.77 | 2.19 |
| patient tol 2 | 39.07 ± 6.86 | 56.55 ± 4.34 | -54.14 ± 6.43 | 30.12 ± 16.32 | 13.38 ± 7.10 | 19.37 ± 4.11 | 25.70 ± 1.58 | 37.18 ± 2.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 30.68 | 19.43 | 1.27 | 2.91 |
| patient tol 3 | 40.93 ± 5.86 | 42.13 ± 5.91 | -52.28 ± 7.75 | 15.70 ± 13.95 | 19.36 ± 5.87 | 15.62 ± 5.24 | 21.57 ± 1.43 | 26.51 ± 1.55 | 0.00 ± 0.00 | 0.00 ± 0.00 | 26.22 | 26.43 | 1.56 | 1.59 |

**B. Policy: activity**

| Setting | Fills/h v6 | Fills/h v8 | Δ fills v6 | Δ fills v8 | Shares v6 | Shares v8 | Net/share $ v6 | Net/share $ v8 | Net/share ticks v6 | Net/share ticks v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| eager (baseline) | 333.8 ± 12.3 | 494.3 ± 14.8 | 0 | 0 | 30,924 ± 1,134 | 45,348 ± 1,346 | 0.00305 ± 0.00014 | 0.00065 ± 0.00030 | 0.305 ± 0.014 | 0.065 ± 0.030 |
| patient tol 1 | 196.8 ± 11.4 | 302.4 ± 12.6 | -137.0 ± 16.0 | -191.9 ± 19.1 | 18,230 ± 1,072 | 27,594 ± 1,190 | 0.00271 ± 0.00030 | 0.00220 ± 0.00024 | 0.271 ± 0.030 | 0.220 ± 0.024 |
| patient tol 2 | 137.6 ± 8.7 | 203.6 ± 10.9 | -196.2 ± 12.1 | -290.8 ± 16.3 | 12,848 ± 791 | 18,589 ± 998 | 0.00328 ± 0.00051 | 0.00318 ± 0.00027 | 0.328 ± 0.051 | 0.318 ± 0.027 |
| patient tol 3 | 115.3 ± 7.7 | 145.1 ± 8.2 | -218.4 ± 16.0 | -349.2 ± 19.3 | 10,784 ± 716 | 13,253 ± 773 | 0.00397 ± 0.00059 | 0.00315 ± 0.00037 | 0.397 ± 0.059 | 0.315 ± 0.037 |

**B. Policy: markouts (ticks, + = against the market maker) and risk**

| Setting | Markout 1 s v6 | Markout 1 s v8 | Markout 10 s v6 | Markout 10 s v8 | Markout 60 s v6 | Markout 60 s v8 | Max \|inv\| v6 | Max \|inv\| v8 | Max drawdown $ v6 | Max drawdown $ v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| eager (baseline) | 0.465 ± 0.022 | 0.616 ± 0.015 | 0.479 ± 0.022 | 0.672 ± 0.031 | 0.498 ± 0.023 | 0.682 ± 0.030 | 353 ± 12 | 368 ± 34 | 13.99 ± 1.09 | 46.93 ± 15.90 |
| patient tol 1 | 0.784 ± 0.032 | 0.700 ± 0.033 | 0.785 ± 0.027 | 0.684 ± 0.029 | 0.745 ± 0.025 | 0.703 ± 0.033 | 319 ± 9 | 339 ± 13 | 17.33 ± 2.47 | 17.85 ± 1.91 |
| patient tol 2 | 0.916 ± 0.050 | 0.724 ± 0.027 | 0.899 ± 0.054 | 0.741 ± 0.031 | 0.872 ± 0.067 | 0.736 ± 0.033 | 337 ± 17 | 321 ± 14 | 20.45 ± 3.99 | 19.89 ± 4.35 |
| patient tol 3 | 0.938 ± 0.048 | 0.835 ± 0.049 | 0.957 ± 0.060 | 0.872 ± 0.068 | 0.973 ± 0.080 | 0.886 ± 0.069 | 331 ± 22 | 333 ± 11 | 19.65 ± 4.39 | 21.60 ± 3.13 |

### C. Inventory skew

`skew=s` shifts both quotes by round(s × inventory / size) ticks against the inventory.

**Best setting:** on v6, skew 0.25 has the highest mean ($106.90), but its Δ of +$13.68 ± 10.12 is within noise, and so is skew 0's. Skew 1 (-$35.70 ± 7.61) and skew 2 (-$86.59 ± 16.51) are clearly worse. The baseline (0.5) has the best Mean/SD (4.80) and the smallest drawdown. On v8, less skew is better: skew 0 makes $98.82 (Δ +$72.40 ± 21.03, 3.4 standard errors), skew 0.25 makes $64.64 (+$38.21 ± 15.47; without seed 16, +$24.21 ± 6.94), and skew 2 is worse (-$47.10 ± 18.16). The markets agree that skew 1 and above hurts; v8 rewards low skew much more than v6.

Skew 0 is not free. Inventory reaches the 1,000-share limit in every seed on both markets, and the maximum drawdown is $80-83 against $14-47 at the baseline. The extra profit is pay for holding inventory risk. Higher skew raises markouts (v6 1 s: 0.47 → 0.81 at skew 2). On v6, rebates are more than the whole net profit from skew 1 up, because the trading profit turns negative.

**C. Inventory skew: profit per hour ($)**

| Setting | Net v6 | Net v8 | Δ net v6 | Δ net v8 | Gross v6 | Gross v8 | Rebates v6 | Rebates v8 | Fees v6 | Fees v8 | SD net v6 | SD net v8 | Mean/SD v6 | Mean/SD v8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| skew 0 | 88.08 ± 14.19 | 98.82 ± 17.40 | -5.13 ± 14.94 | 72.40 ± 21.03 | 17.56 ± 15.76 | -3.39 ± 17.60 | 70.52 ± 3.27 | 102.21 ± 3.46 | 0.00 ± 0.00 | 0.00 ± 0.00 | 63.45 | 77.80 | 1.39 | 1.27 |
| skew 0.25 | 106.90 ± 9.62 | 64.64 ± 5.88 | 13.68 ± 10.12 | 38.21 ± 15.47 | 40.14 ± 9.83 | -33.24 ± 8.06 | 66.75 ± 2.38 | 97.88 ± 3.63 | 0.00 ± 0.00 | 0.00 ± 0.00 | 43.01 | 26.29 | 2.49 | 2.46 |
| skew 0.5 (baseline) | 93.21 ± 4.34 | 26.42 ± 13.88 | 0 | 0 | 31.37 ± 3.92 | -64.27 ± 15.00 | 61.85 ± 2.27 | 90.70 ± 2.69 | 0.00 ± 0.00 | 0.00 ± 0.00 | 19.41 | 62.08 | 4.80 | 0.43 |
| skew 1 | 57.52 ± 5.38 | 15.17 ± 7.58 | -35.70 ± 7.61 | -11.25 ± 17.25 | -4.45 ± 6.36 | -69.80 ± 9.01 | 61.97 ± 3.52 | 84.97 ± 3.59 | 0.00 ± 0.00 | 0.00 ± 0.00 | 24.04 | 33.90 | 2.39 | 0.45 |
| skew 2 | 6.63 ± 15.23 | -20.68 ± 9.39 | -86.59 ± 16.51 | -47.10 ± 18.16 | -47.82 ± 15.46 | -98.81 ± 11.55 | 54.45 ± 3.47 | 78.14 ± 3.07 | 0.00 ± 0.00 | 0.00 ± 0.00 | 68.09 | 42.00 | 0.10 | -0.49 |

**C. Inventory skew: activity**

| Setting | Fills/h v6 | Fills/h v8 | Δ fills v6 | Δ fills v8 | Shares v6 | Shares v8 | Net/share $ v6 | Net/share $ v8 | Net/share ticks v6 | Net/share ticks v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| skew 0 | 386.6 ± 17.5 | 558.3 ± 18.8 | 52.8 ± 17.8 | 64.0 ± 20.6 | 35,262 ± 1,636 | 51,107 ± 1,728 | 0.00272 ± 0.00045 | 0.00197 ± 0.00032 | 0.272 ± 0.045 | 0.197 ± 0.032 |
| skew 0.25 | 360.4 ± 12.7 | 531.6 ± 19.9 | 26.6 ± 18.7 | 37.4 ± 24.2 | 33,377 ± 1,190 | 48,938 ± 1,813 | 0.00327 ± 0.00033 | 0.00140 ± 0.00016 | 0.327 ± 0.033 | 0.140 ± 0.016 |
| skew 0.5 (baseline) | 333.8 ± 12.3 | 494.3 ± 14.8 | 0 | 0 | 30,924 ± 1,134 | 45,348 ± 1,346 | 0.00305 ± 0.00014 | 0.00065 ± 0.00030 | 0.305 ± 0.014 | 0.065 ± 0.030 |
| skew 1 | 335.3 ± 19.1 | 458.1 ± 19.2 | 1.5 ± 21.9 | -36.2 ± 27.2 | 30,985 ± 1,759 | 42,484 ± 1,797 | 0.00194 ± 0.00020 | 0.00040 ± 0.00018 | 0.194 ± 0.020 | 0.040 ± 0.018 |
| skew 2 | 293.9 ± 18.8 | 424.2 ± 16.8 | -39.9 ± 18.3 | -70.0 ± 26.5 | 27,223 ± 1,735 | 39,068 ± 1,537 | 0.00018 ± 0.00068 | -0.00044 ± 0.00021 | 0.018 ± 0.068 | -0.044 ± 0.021 |

**C. Inventory skew: markouts (ticks, + = against the market maker) and risk**

| Setting | Markout 1 s v6 | Markout 1 s v8 | Markout 10 s v6 | Markout 10 s v8 | Markout 60 s v6 | Markout 60 s v8 | Max \|inv\| v6 | Max \|inv\| v8 | Max drawdown $ v6 | Max drawdown $ v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| skew 0 | 0.458 ± 0.019 | 0.497 ± 0.014 | 0.477 ± 0.028 | 0.517 ± 0.019 | 0.493 ± 0.044 | 0.566 ± 0.037 | 1,000 ± 0 | 1,000 ± 0 | 79.72 ± 11.29 | 82.82 ± 6.84 |
| skew 0.25 | 0.462 ± 0.021 | 0.556 ± 0.020 | 0.498 ± 0.031 | 0.587 ± 0.020 | 0.468 ± 0.036 | 0.626 ± 0.023 | 445 ± 28 | 424 ± 19 | 26.43 ± 9.38 | 28.81 ± 4.14 |
| skew 0.5 (baseline) | 0.465 ± 0.022 | 0.616 ± 0.015 | 0.479 ± 0.022 | 0.672 ± 0.031 | 0.498 ± 0.023 | 0.682 ± 0.030 | 353 ± 12 | 368 ± 34 | 13.99 ± 1.09 | 46.93 ± 15.90 |
| skew 1 | 0.588 ± 0.027 | 0.721 ± 0.031 | 0.609 ± 0.022 | 0.711 ± 0.025 | 0.605 ± 0.024 | 0.708 ± 0.024 | 290 ± 12 | 268 ± 8 | 23.57 ± 3.93 | 33.87 ± 4.26 |
| skew 2 | 0.814 ± 0.063 | 0.824 ± 0.031 | 0.809 ± 0.074 | 0.805 ± 0.032 | 0.828 ± 0.088 | 0.825 ± 0.029 | 286 ± 32 | 230 ± 9 | 46.46 ± 10.97 | 50.02 ± 6.46 |

### D. Latency

**Best setting:** on v6, latency 0. Profit falls at every step, from $93.21 at 0 ms to -$2.82 at 200 ms; 1 ms already costs $18.38 ± 7.52 (2.4 standard errors). On v8, latencies of 1-20 ms have higher means than 0 ms, but only 5 ms is more than 2 standard errors: there the market maker makes $60.77 (Δ +$34.35 ± 16.08, 2.1 standard errors; without seed 16, +$20.23 ± 8.12). 50 ms is level with the baseline and 200 ms is worse (-$42.41 ± 13.78). **The markets agree only that large latency hurts.**

Latency makes the market maker cross the book: fees rise from $0 to $25-31 an hour at 200 ms (8,500-10,400 shares taken). Markouts fall with latency (v6 1 s: 0.47 → 0.26 ticks at 200 ms) while profit falls too. A late quote that crosses pays the spread and the take fee, which a mid-to-mid markout does not measure. On v6, rebates are more than the whole net profit from 20 ms up.

**D. Latency: profit per hour ($)**

| Setting | Net v6 | Net v8 | Δ net v6 | Δ net v8 | Gross v6 | Gross v8 | Rebates v6 | Rebates v8 | Fees v6 | Fees v8 | SD net v6 | SD net v8 | Mean/SD v6 | Mean/SD v8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| latency 0 ms (baseline) | 93.21 ± 4.34 | 26.42 ± 13.88 | 0 | 0 | 31.37 ± 3.92 | -64.27 ± 15.00 | 61.85 ± 2.27 | 90.70 ± 2.69 | 0.00 ± 0.00 | 0.00 ± 0.00 | 19.41 | 62.08 | 4.80 | 0.43 |
| latency 1 ms | 74.83 ± 7.37 | 51.05 ± 8.45 | -18.38 ± 7.52 | 24.62 ± 16.55 | 9.87 ± 7.27 | -39.80 ± 8.73 | 65.15 ± 2.99 | 91.03 ± 2.24 | 0.18 ± 0.05 | 0.18 ± 0.05 | 32.97 | 37.79 | 2.27 | 1.35 |
| latency 5 ms | 67.62 ± 5.01 | 60.77 ± 6.55 | -25.59 ± 7.12 | 34.35 ± 16.08 | 11.43 ± 4.88 | -24.60 ± 7.72 | 57.42 ± 2.09 | 86.68 ± 3.04 | 1.23 ± 0.18 | 1.30 ± 0.16 | 22.40 | 29.31 | 3.02 | 2.07 |
| latency 20 ms | 43.71 ± 8.01 | 47.87 ± 5.81 | -49.50 ± 8.37 | 21.45 ± 16.00 | -11.32 ± 9.38 | -28.94 ± 6.73 | 59.65 ± 2.94 | 80.78 ± 2.64 | 4.62 ± 0.45 | 3.97 ± 0.36 | 35.81 | 26.00 | 1.22 | 1.84 |
| latency 50 ms | 22.37 ± 7.07 | 18.19 ± 8.49 | -70.84 ± 7.69 | -8.23 ± 17.50 | -31.48 ± 8.67 | -50.03 ± 8.93 | 63.85 ± 3.13 | 78.18 ± 2.66 | 10.00 ± 0.89 | 9.96 ± 0.49 | 31.62 | 37.97 | 0.71 | 0.48 |
| latency 200 ms | -2.82 ± 9.67 | -15.99 ± 7.18 | -96.03 ± 10.89 | -42.41 ± 13.78 | -31.31 ± 9.70 | -57.82 ± 6.96 | 53.85 ± 2.30 | 72.89 ± 1.58 | 25.36 ± 2.08 | 31.06 ± 1.32 | 43.25 | 32.09 | -0.07 | -0.50 |

**D. Latency: activity**

| Setting | Fills/h v6 | Fills/h v8 | Δ fills v6 | Δ fills v8 | Shares v6 | Shares v8 | Net/share $ v6 | Net/share $ v8 | Net/share ticks v6 | Net/share ticks v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| latency 0 ms (baseline) | 333.8 ± 12.3 | 494.3 ± 14.8 | 0 | 0 | 30,924 ± 1,134 | 45,348 ± 1,346 | 0.00305 ± 0.00014 | 0.00065 ± 0.00030 | 0.305 ± 0.014 | 0.065 ± 0.030 |
| latency 1 ms | 355.1 ± 16.1 | 498.9 ± 12.6 | 21.2 ± 19.8 | 4.5 ± 17.3 | 32,634 ± 1,499 | 45,576 ± 1,121 | 0.00233 ± 0.00025 | 0.00113 ± 0.00018 | 0.233 ± 0.025 | 0.113 ± 0.018 |
| latency 5 ms | 317.9 ± 11.9 | 477.6 ± 16.9 | -15.9 ± 17.8 | -16.7 ± 21.7 | 29,123 ± 1,080 | 43,773 ± 1,548 | 0.00236 ± 0.00018 | 0.00144 ± 0.00016 | 0.236 ± 0.018 | 0.144 ± 0.016 |
| latency 20 ms | 342.9 ± 17.6 | 454.8 ± 15.3 | 9.1 ± 13.3 | -39.5 ± 23.6 | 31,366 ± 1,596 | 41,713 ± 1,386 | 0.00157 ± 0.00029 | 0.00120 ± 0.00016 | 0.157 ± 0.029 | 0.120 ± 0.016 |
| latency 50 ms | 381.1 ± 19.3 | 461.9 ± 16.1 | 47.4 ± 22.8 | -32.5 ± 17.2 | 35,260 ± 1,835 | 42,410 ± 1,455 | 0.00080 ± 0.00023 | 0.00045 ± 0.00021 | 0.080 ± 0.023 | 0.045 ± 0.021 |
| latency 200 ms | 380.7 ± 19.3 | 504.2 ± 12.9 | 46.9 ± 23.6 | 9.9 ± 16.4 | 35,378 ± 1,804 | 46,797 ± 1,141 | 0.00008 ± 0.00022 | -0.00033 ± 0.00015 | 0.008 ± 0.022 | -0.033 ± 0.015 |

**D. Latency: markouts (ticks, + = against the market maker) and risk**

| Setting | Markout 1 s v6 | Markout 1 s v8 | Markout 10 s v6 | Markout 10 s v8 | Markout 60 s v6 | Markout 60 s v8 | Max \|inv\| v6 | Max \|inv\| v8 | Max drawdown $ v6 | Max drawdown $ v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| latency 0 ms (baseline) | 0.465 ± 0.022 | 0.616 ± 0.015 | 0.479 ± 0.022 | 0.672 ± 0.031 | 0.498 ± 0.023 | 0.682 ± 0.030 | 353 ± 12 | 368 ± 34 | 13.99 ± 1.09 | 46.93 ± 15.90 |
| latency 1 ms | 0.521 ± 0.022 | 0.579 ± 0.016 | 0.544 ± 0.028 | 0.625 ± 0.022 | 0.536 ± 0.027 | 0.629 ± 0.027 | 365 ± 21 | 359 ± 14 | 22.51 ± 5.26 | 25.37 ± 3.86 |
| latency 5 ms | 0.482 ± 0.019 | 0.540 ± 0.015 | 0.494 ± 0.026 | 0.586 ± 0.019 | 0.482 ± 0.021 | 0.570 ± 0.020 | 383 ± 17 | 367 ± 16 | 18.11 ± 2.55 | 19.17 ± 2.40 |
| latency 20 ms | 0.470 ± 0.022 | 0.497 ± 0.014 | 0.500 ± 0.026 | 0.528 ± 0.018 | 0.498 ± 0.027 | 0.548 ± 0.020 | 394 ± 23 | 366 ± 13 | 25.98 ± 5.10 | 22.06 ± 3.01 |
| latency 50 ms | 0.464 ± 0.020 | 0.470 ± 0.013 | 0.473 ± 0.026 | 0.516 ± 0.020 | 0.509 ± 0.026 | 0.549 ± 0.025 | 389 ± 16 | 392 ± 20 | 30.69 ± 3.69 | 33.96 ± 5.58 |
| latency 200 ms | 0.264 ± 0.015 | 0.342 ± 0.010 | 0.312 ± 0.020 | 0.378 ± 0.015 | 0.321 ± 0.018 | 0.382 ± 0.017 | 417 ± 12 | 415 ± 15 | 40.23 ± 8.55 | 44.21 ± 4.79 |

### E. Informed flow (stress test)

**Best setting:** f = 0 on both markets. f = 0.4 costs $41.13 ± 6.68 an hour on v6 and $59.63 ± 22.07 on v8. f = 0.8 costs $117.99 ± 7.87 and $112.04 ± 18.52. Every cost is more than 2 standard errors, and the markets agree. Net profit turns negative at f = 0.8 on both markets (-$24.77 and -$85.62), and on v8 already at f = 0.4 (-$33.20).

Markouts rise with f (60 s: v6 0.50 → 0.79, v8 0.68 → 0.93 ticks), fills fall slightly, and the v6 drawdown more than triples (14 → 48). The rebate barely moves ($61.85 → $55.48 on v6), so the whole loss is in trading: gross profit falls from $31.37 to -$80.25. At f = 0.4 on v6, the $60.49 rebate is more than the whole $52.08 net profit. Across 20 seeds the markouts rise with f; the one-seed illustration above showed them falling, which is why it is labelled an illustration.

**E. Informed flow (stress test): profit per hour ($)**

| Setting | Net v6 | Net v8 | Δ net v6 | Δ net v8 | Gross v6 | Gross v8 | Rebates v6 | Rebates v8 | Fees v6 | Fees v8 | SD net v6 | SD net v8 | Mean/SD v6 | Mean/SD v8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| f = 0 (baseline) | 93.21 ± 4.34 | 26.42 ± 13.88 | 0 | 0 | 31.37 ± 3.92 | -64.27 ± 15.00 | 61.85 ± 2.27 | 90.70 ± 2.69 | 0.00 ± 0.00 | 0.00 ± 0.00 | 19.41 | 62.08 | 4.80 | 0.43 |
| f = 0.4 | 52.08 ± 4.87 | -33.20 ± 16.36 | -41.13 ± 6.68 | -59.63 ± 22.07 | -8.41 ± 4.28 | -116.29 ± 18.49 | 60.49 ± 2.73 | 83.09 ± 3.53 | 0.00 ± 0.00 | 0.00 ± 0.00 | 21.79 | 73.17 | 2.39 | -0.45 |
| f = 0.8 | -24.77 ± 6.54 | -85.62 ± 11.26 | -117.99 ± 7.87 | -112.04 ± 18.52 | -80.25 ± 7.80 | -157.60 ± 13.81 | 55.48 ± 3.38 | 71.98 ± 3.76 | 0.00 ± 0.00 | 0.00 ± 0.00 | 29.27 | 50.37 | -0.85 | -1.70 |

**E. Informed flow (stress test): activity**

| Setting | Fills/h v6 | Fills/h v8 | Δ fills v6 | Δ fills v8 | Shares v6 | Shares v8 | Net/share $ v6 | Net/share $ v8 | Net/share ticks v6 | Net/share ticks v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| f = 0 (baseline) | 333.8 ± 12.3 | 494.3 ± 14.8 | 0 | 0 | 30,924 ± 1,134 | 45,348 ± 1,346 | 0.00305 ± 0.00014 | 0.00065 ± 0.00030 | 0.305 ± 0.014 | 0.065 ± 0.030 |
| f = 0.4 | 327.1 ± 14.9 | 450.8 ± 19.2 | -6.7 ± 16.4 | -43.5 ± 22.9 | 30,247 ± 1,366 | 41,545 ± 1,765 | 0.00173 ± 0.00013 | -0.00064 ± 0.00035 | 0.173 ± 0.013 | -0.064 ± 0.035 |
| f = 0.8 | 298.9 ± 18.2 | 391.2 ± 20.7 | -34.9 ± 20.8 | -103.1 ± 23.3 | 27,741 ± 1,691 | 35,990 ± 1,880 | -0.00087 ± 0.00025 | -0.00230 ± 0.00027 | -0.087 ± 0.025 | -0.230 ± 0.027 |

**E. Informed flow (stress test): markouts (ticks, + = against the market maker) and risk**

| Setting | Markout 1 s v6 | Markout 1 s v8 | Markout 10 s v6 | Markout 10 s v8 | Markout 60 s v6 | Markout 60 s v8 | Max \|inv\| v6 | Max \|inv\| v8 | Max drawdown $ v6 | Max drawdown $ v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| f = 0 (baseline) | 0.465 ± 0.022 | 0.616 ± 0.015 | 0.479 ± 0.022 | 0.672 ± 0.031 | 0.498 ± 0.023 | 0.682 ± 0.030 | 353 ± 12 | 368 ± 34 | 13.99 ± 1.09 | 46.93 ± 15.90 |
| f = 0.4 | 0.547 ± 0.015 | 0.658 ± 0.034 | 0.535 ± 0.011 | 0.726 ± 0.033 | 0.563 ± 0.019 | 0.747 ± 0.046 | 371 ± 11 | 387 ± 17 | 23.40 ± 3.46 | 65.82 ± 15.60 |
| f = 0.8 | 0.633 ± 0.028 | 0.726 ± 0.029 | 0.709 ± 0.034 | 0.797 ± 0.032 | 0.787 ± 0.031 | 0.928 ± 0.030 | 416 ± 14 | 356 ± 11 | 47.58 ± 4.00 | 96.64 ± 11.15 |

### F. Rebate tier

Fees only change the accounting. Fills, gross profit, markouts and inventory are therefore identical in all three rows (Δ fills is exactly 0), and net profit moves by the rebate difference × shares: +$27.83 on v6 ($0.0009 × 30,924 shares) and +$40.81 on v8. The high tier is best, trivially. What matters is the level: without a rebate, v6 still makes $31.37 ± 3.92 an hour, while v8 loses $64.27 ± 15.00. Rebates are 66% (v6) and 343% (v8) of net profit at the base tier, and 74% and 196% at the high tier. Max drawdown differs between the rows only because it is measured on net profit.

**F. Rebate tier: profit per hour ($)**

| Setting | Net v6 | Net v8 | Δ net v6 | Δ net v8 | Gross v6 | Gross v8 | Rebates v6 | Rebates v8 | Fees v6 | Fees v8 | SD net v6 | SD net v8 | Mean/SD v6 | Mean/SD v8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| rebate $0 | 31.37 ± 3.92 | -64.27 ± 15.00 | -61.85 ± 2.27 | -90.70 ± 2.69 | 31.37 ± 3.92 | -64.27 ± 15.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 17.54 | 67.10 | 1.79 | -0.96 |
| rebate $0.0020 (base) (baseline) | 93.21 ± 4.34 | 26.42 ± 13.88 | 0 | 0 | 31.37 ± 3.92 | -64.27 ± 15.00 | 61.85 ± 2.27 | 90.70 ± 2.69 | 0.00 ± 0.00 | 0.00 ± 0.00 | 19.41 | 62.08 | 4.80 | 0.43 |
| rebate $0.0029 (high tier) | 121.04 ± 4.87 | 67.24 ± 13.52 | 27.83 ± 1.02 | 40.81 ± 1.21 | 31.37 ± 3.92 | -64.27 ± 15.00 | 89.68 ± 3.29 | 131.51 ± 3.90 | 0.00 ± 0.00 | 0.00 ± 0.00 | 21.80 | 60.47 | 5.55 | 1.11 |

**F. Rebate tier: activity**

| Setting | Fills/h v6 | Fills/h v8 | Δ fills v6 | Δ fills v8 | Shares v6 | Shares v8 | Net/share $ v6 | Net/share $ v8 | Net/share ticks v6 | Net/share ticks v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| rebate $0 | 333.8 ± 12.3 | 494.3 ± 14.8 | 0.0 ± 0.0 | 0.0 ± 0.0 | 30,924 ± 1,134 | 45,348 ± 1,346 | 0.00105 ± 0.00014 | -0.00135 ± 0.00030 | 0.105 ± 0.014 | -0.135 ± 0.030 |
| rebate $0.0020 (base) (baseline) | 333.8 ± 12.3 | 494.3 ± 14.8 | 0 | 0 | 30,924 ± 1,134 | 45,348 ± 1,346 | 0.00305 ± 0.00014 | 0.00065 ± 0.00030 | 0.305 ± 0.014 | 0.065 ± 0.030 |
| rebate $0.0029 (high tier) | 333.8 ± 12.3 | 494.3 ± 14.8 | 0.0 ± 0.0 | 0.0 ± 0.0 | 30,924 ± 1,134 | 45,348 ± 1,346 | 0.00395 ± 0.00014 | 0.00155 ± 0.00030 | 0.395 ± 0.014 | 0.155 ± 0.030 |

**F. Rebate tier: markouts (ticks, + = against the market maker) and risk**

| Setting | Markout 1 s v6 | Markout 1 s v8 | Markout 10 s v6 | Markout 10 s v8 | Markout 60 s v6 | Markout 60 s v8 | Max \|inv\| v6 | Max \|inv\| v8 | Max drawdown $ v6 | Max drawdown $ v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| rebate $0 | 0.465 ± 0.022 | 0.616 ± 0.015 | 0.479 ± 0.022 | 0.672 ± 0.031 | 0.498 ± 0.023 | 0.682 ± 0.030 | 353 ± 12 | 368 ± 34 | 18.57 ± 1.49 | 78.73 ± 16.31 |
| rebate $0.0020 (base) (baseline) | 0.465 ± 0.022 | 0.616 ± 0.015 | 0.479 ± 0.022 | 0.672 ± 0.031 | 0.498 ± 0.023 | 0.682 ± 0.030 | 353 ± 12 | 368 ± 34 | 13.99 ± 1.09 | 46.93 ± 15.90 |
| rebate $0.0029 (high tier) | 0.465 ± 0.022 | 0.616 ± 0.015 | 0.479 ± 0.022 | 0.672 ± 0.031 | 0.498 ± 0.023 | 0.682 ± 0.030 | 353 ± 12 | 368 ± 34 | 13.14 ± 1.12 | 43.17 ± 15.94 |

### G. Offset × informed flow

**Does quoting wider protect against informed flow? Yes.** The last table gives the paired cost of informed flow at each offset: the same offset and seed, compared with f = 0. At f = 0.8 the cost is $118 (v6) and $112 (v8) at offset 0, $35 and $21 at offset 1, $11 and -$3 at offset 2, and -$12 and -$0.3 at offset 3 (a negative cost means a gain). At offsets 0 and 1 the cost is more than 2 standard errors on both markets. At offsets 2-3 it is within noise, except for v6 at offset 3: there informed flow raises profit by $12.08 ± 5.27 (2.3 standard errors). v8 does not show this, so it may be chance.

Protection is not the same as profit. The best offset by net profit:

- f = 0: offset 0 on both markets (on v8, offset 1 is within noise of it).
- f = 0.4: offset 0 on v6 ($52.08 against $25.87 at offset 1); offset 1 on v8 ($13.33 against -$33.20 at offset 0).
- f = 0.8: offset 3 on v6 ($21.99 ± 3.21); offset 2 on v8 ($9.24 ± 3.83, with offset 3's $3.99 within noise of it).

The best offset widens as informed flow grows, and the two markets agree on that pattern. At wide offsets the rebate is a small part of net profit: $1.87 of $21.99 at offset 3, f = 0.8 on v6. Markouts at offsets 1-3 barely change with f, because those quotes fill only on large moves anyway.

**G. Offset x informed flow: profit per hour ($)**

| Setting | Net v6 | Net v8 | Δ net v6 | Δ net v8 | Gross v6 | Gross v8 | Rebates v6 | Rebates v8 | Fees v6 | Fees v8 | SD net v6 | SD net v8 | Mean/SD v6 | Mean/SD v8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| offset 0, f = 0 (baseline) | 93.21 ± 4.34 | 26.42 ± 13.88 | 0 | 0 | 31.37 ± 3.92 | -64.27 ± 15.00 | 61.85 ± 2.27 | 90.70 ± 2.69 | 0.00 ± 0.00 | 0.00 ± 0.00 | 19.41 | 62.08 | 4.80 | 0.43 |
| offset 0, f = 0.4 | 52.08 ± 4.87 | -33.20 ± 16.36 | -41.13 ± 6.68 | -59.63 ± 22.07 | -8.41 ± 4.28 | -116.29 ± 18.49 | 60.49 ± 2.73 | 83.09 ± 3.53 | 0.00 ± 0.00 | 0.00 ± 0.00 | 21.79 | 73.17 | 2.39 | -0.45 |
| offset 0, f = 0.8 | -24.77 ± 6.54 | -85.62 ± 11.26 | -117.99 ± 7.87 | -112.04 ± 18.52 | -80.25 ± 7.80 | -157.60 ± 13.81 | 55.48 ± 3.38 | 71.98 ± 3.76 | 0.00 ± 0.00 | 0.00 ± 0.00 | 29.27 | 50.37 | -0.85 | -1.70 |
| offset 1, f = 0 | 24.50 ± 3.56 | 23.04 ± 3.54 | -68.72 ± 6.72 | -3.39 ± 13.77 | 7.74 ± 3.70 | 9.60 ± 3.68 | 16.75 ± 0.96 | 13.44 ± 0.75 | 0.00 ± 0.00 | 0.00 ± 0.00 | 15.94 | 15.85 | 1.54 | 1.45 |
| offset 1, f = 0.4 | 25.87 ± 6.18 | 13.33 ± 3.56 | -67.34 ± 7.67 | -13.10 ± 13.74 | 8.66 ± 5.98 | -1.72 ± 3.32 | 17.22 ± 0.83 | 15.04 ± 0.90 | 0.00 ± 0.00 | 0.00 ± 0.00 | 27.65 | 15.92 | 0.94 | 0.84 |
| offset 1, f = 0.8 | -10.61 ± 7.89 | 2.32 ± 3.92 | -103.82 ± 8.03 | -24.10 ± 14.02 | -26.80 ± 7.99 | -10.60 ± 3.66 | 16.19 ± 1.18 | 12.92 ± 0.58 | 0.00 ± 0.00 | 0.00 ± 0.00 | 35.30 | 17.55 | -0.30 | 0.13 |
| offset 2, f = 0 | 17.32 ± 5.01 | 5.83 ± 2.21 | -75.89 ± 6.48 | -20.60 ± 13.73 | 12.74 ± 4.86 | 3.70 ± 2.19 | 4.59 ± 0.57 | 2.12 ± 0.19 | 0.00 ± 0.00 | 0.00 ± 0.00 | 22.39 | 9.87 | 0.77 | 0.59 |
| offset 2, f = 0.4 | 16.97 ± 3.81 | 1.46 ± 2.71 | -76.24 ± 5.43 | -24.96 ± 14.37 | 11.91 ± 3.77 | -1.05 ± 2.64 | 5.06 ± 0.45 | 2.51 ± 0.25 | 0.00 ± 0.00 | 0.00 ± 0.00 | 17.02 | 12.10 | 1.00 | 0.12 |
| offset 2, f = 0.8 | 6.24 ± 4.96 | 9.24 ± 3.83 | -86.97 ± 7.30 | -17.19 ± 13.39 | 1.21 ± 4.80 | 6.66 ± 3.84 | 5.03 ± 0.40 | 2.58 ± 0.24 | 0.00 ± 0.00 | 0.00 ± 0.00 | 22.20 | 17.15 | 0.28 | 0.54 |
| offset 3, f = 0 | 9.92 ± 3.18 | 3.70 ± 2.73 | -83.30 ± 5.22 | -22.73 ± 15.01 | 8.40 ± 3.07 | 2.93 ± 2.69 | 1.51 ± 0.24 | 0.77 ± 0.11 | 0.00 ± 0.00 | 0.00 ± 0.00 | 14.22 | 12.22 | 0.70 | 0.30 |
| offset 3, f = 0.4 | 11.31 ± 3.67 | 5.19 ± 3.08 | -81.90 ± 4.76 | -21.23 ± 15.78 | 9.35 ± 3.53 | 4.37 ± 3.06 | 1.95 ± 0.21 | 0.82 ± 0.11 | 0.00 ± 0.00 | 0.00 ± 0.00 | 16.42 | 13.76 | 0.69 | 0.38 |
| offset 3, f = 0.8 | 21.99 ± 3.21 | 3.99 ± 2.95 | -71.22 ± 5.61 | -22.44 ± 14.91 | 20.12 ± 3.16 | 3.29 ± 2.93 | 1.87 ± 0.18 | 0.69 ± 0.08 | 0.00 ± 0.00 | 0.00 ± 0.00 | 14.34 | 13.17 | 1.53 | 0.30 |

**G. Offset x informed flow: activity**

| Setting | Fills/h v6 | Fills/h v8 | Δ fills v6 | Δ fills v8 | Shares v6 | Shares v8 | Net/share $ v6 | Net/share $ v8 | Net/share ticks v6 | Net/share ticks v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| offset 0, f = 0 (baseline) | 333.8 ± 12.3 | 494.3 ± 14.8 | 0 | 0 | 30,924 ± 1,134 | 45,348 ± 1,346 | 0.00305 ± 0.00014 | 0.00065 ± 0.00030 | 0.305 ± 0.014 | 0.065 ± 0.030 |
| offset 0, f = 0.4 | 327.1 ± 14.9 | 450.8 ± 19.2 | -6.7 ± 16.4 | -43.5 ± 22.9 | 30,247 ± 1,366 | 41,545 ± 1,765 | 0.00173 ± 0.00013 | -0.00064 ± 0.00035 | 0.173 ± 0.013 | -0.064 ± 0.035 |
| offset 0, f = 0.8 | 298.9 ± 18.2 | 391.2 ± 20.7 | -34.9 ± 20.8 | -103.1 ± 23.3 | 27,741 ± 1,691 | 35,990 ± 1,880 | -0.00087 ± 0.00025 | -0.00230 ± 0.00027 | -0.087 ± 0.025 | -0.230 ± 0.027 |
| offset 1, f = 0 | 87.0 ± 5.1 | 71.0 ± 4.1 | -246.8 ± 11.2 | -423.3 ± 16.5 | 8,376 ± 478 | 6,721 ± 373 | 0.00313 ± 0.00045 | 0.00367 ± 0.00051 | 0.313 ± 0.045 | 0.367 ± 0.051 |
| offset 1, f = 0.4 | 89.5 ± 4.4 | 79.5 ± 4.7 | -244.2 ± 12.2 | -414.9 ± 14.2 | 8,608 ± 417 | 7,522 ± 448 | 0.00293 ± 0.00074 | 0.00170 ± 0.00047 | 0.293 ± 0.074 | 0.170 ± 0.047 |
| offset 1, f = 0.8 | 84.1 ± 6.0 | 68.8 ± 3.3 | -249.7 ± 14.1 | -425.4 ± 14.1 | 8,094 ± 590 | 6,458 ± 292 | -0.00132 ± 0.00093 | 0.00009 ± 0.00065 | -0.132 ± 0.093 | 0.009 ± 0.065 |
| offset 2, f = 0 | 23.6 ± 3.0 | 10.9 ± 1.0 | -310.2 ± 11.2 | -483.4 ± 14.8 | 2,293 ± 286 | 1,061 ± 96 | 0.00753 ± 0.00272 | 0.00610 ± 0.00186 | 0.753 ± 0.272 | 0.610 ± 0.186 |
| offset 2, f = 0.4 | 25.9 ± 2.2 | 12.9 ± 1.3 | -307.9 ± 11.9 | -481.4 ± 14.5 | 2,530 ± 223 | 1,257 ± 127 | 0.00713 ± 0.00152 | 0.00069 ± 0.00270 | 0.713 ± 0.152 | 0.069 ± 0.270 |
| offset 2, f = 0.8 | 25.7 ± 2.0 | 13.3 ± 1.2 | -308.1 ± 12.5 | -480.9 ± 14.9 | 2,517 ± 198 | 1,291 ± 119 | 0.00174 ± 0.00172 | 0.00829 ± 0.00311 | 0.174 ± 0.172 | 0.829 ± 0.311 |
| offset 3, f = 0 | 7.7 ± 1.2 | 3.9 ± 0.6 | -326.1 ± 12.2 | -490.4 ± 14.7 | 757 ± 120 | 383 ± 54 | 0.00953 ± 0.00662 | -0.00047 ± 0.01015 | 0.953 ± 0.662 | -0.047 ± 1.015 |
| offset 3, f = 0.4 | 9.9 ± 1.1 | 4.2 ± 0.6 | -323.9 ± 12.2 | -490.1 ± 14.7 | 977 ± 106 | 410 ± 56 | 0.00922 ± 0.00473 | 0.01017 ± 0.00825 | 0.922 ± 0.473 | 1.017 ± 0.825 |
| offset 3, f = 0.8 | 9.6 ± 0.9 | 3.5 ± 0.4 | -324.2 ± 12.5 | -490.8 ± 14.8 | 937 ± 89 | 347 ± 41 | 0.02588 ± 0.00451 | 0.00411 ± 0.01265 | 2.588 ± 0.451 | 0.411 ± 1.265 |

**G. Offset x informed flow: markouts (ticks, + = against the market maker) and risk**

| Setting | Markout 1 s v6 | Markout 1 s v8 | Markout 10 s v6 | Markout 10 s v8 | Markout 60 s v6 | Markout 60 s v8 | Max \|inv\| v6 | Max \|inv\| v8 | Max drawdown $ v6 | Max drawdown $ v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| offset 0, f = 0 (baseline) | 0.465 ± 0.022 | 0.616 ± 0.015 | 0.479 ± 0.022 | 0.672 ± 0.031 | 0.498 ± 0.023 | 0.682 ± 0.030 | 353 ± 12 | 368 ± 34 | 13.99 ± 1.09 | 46.93 ± 15.90 |
| offset 0, f = 0.4 | 0.547 ± 0.015 | 0.658 ± 0.034 | 0.535 ± 0.011 | 0.726 ± 0.033 | 0.563 ± 0.019 | 0.747 ± 0.046 | 371 ± 11 | 387 ± 17 | 23.40 ± 3.46 | 65.82 ± 15.60 |
| offset 0, f = 0.8 | 0.633 ± 0.028 | 0.726 ± 0.029 | 0.709 ± 0.034 | 0.797 ± 0.032 | 0.787 ± 0.031 | 0.928 ± 0.030 | 416 ± 14 | 356 ± 11 | 47.58 ± 4.00 | 96.64 ± 11.15 |
| offset 1, f = 0 | 1.130 ± 0.053 | 1.021 ± 0.047 | 1.191 ± 0.062 | 1.111 ± 0.055 | 1.135 ± 0.044 | 1.031 ± 0.071 | 268 ± 15 | 210 ± 8 | 14.05 ± 1.92 | 10.87 ± 2.05 |
| offset 1, f = 0.4 | 1.170 ± 0.061 | 1.134 ± 0.046 | 1.192 ± 0.079 | 1.169 ± 0.041 | 1.209 ± 0.075 | 1.199 ± 0.047 | 293 ± 17 | 224 ± 11 | 16.39 ± 2.60 | 16.04 ± 1.92 |
| offset 1, f = 0.8 | 1.143 ± 0.055 | 1.119 ± 0.056 | 1.225 ± 0.074 | 1.213 ± 0.067 | 1.421 ± 0.084 | 1.346 ± 0.072 | 349 ± 25 | 226 ± 11 | 34.98 ± 6.31 | 18.86 ± 3.25 |
| offset 2, f = 0 | 1.679 ± 0.175 | 1.932 ± 0.104 | 1.675 ± 0.151 | 1.826 ± 0.134 | 1.638 ± 0.171 | 1.825 ± 0.220 | 203 ± 12 | 140 ± 12 | 11.23 ± 1.14 | 7.18 ± 1.08 |
| offset 2, f = 0.4 | 1.992 ± 0.072 | 2.190 ± 0.164 | 1.964 ± 0.113 | 2.032 ± 0.231 | 1.852 ± 0.105 | 2.127 ± 0.276 | 239 ± 20 | 168 ± 13 | 13.15 ± 2.13 | 16.42 ± 2.66 |
| offset 2, f = 0.8 | 1.939 ± 0.104 | 1.770 ± 0.107 | 1.970 ± 0.144 | 1.755 ± 0.166 | 1.958 ± 0.126 | 1.959 ± 0.210 | 211 ± 17 | 153 ± 12 | 18.53 ± 2.89 | 11.44 ± 1.52 |
| offset 3, f = 0 | 2.663 ± 0.217 | 2.835 ± 0.298 | 2.524 ± 0.262 | 2.861 ± 0.363 | 2.288 ± 0.275 | 3.088 ± 0.622 | 133 ± 15 | 136 ± 18 | 9.92 ± 1.67 | 12.16 ± 1.93 |
| offset 3, f = 0.4 | 2.621 ± 0.154 | 3.016 ± 0.385 | 2.555 ± 0.180 | 2.989 ± 0.354 | 2.340 ± 0.245 | 2.314 ± 0.339 | 157 ± 13 | 139 ± 13 | 13.63 ± 2.06 | 11.64 ± 1.59 |
| offset 3, f = 0.8 | 2.913 ± 0.185 | 3.386 ± 0.400 | 2.528 ± 0.194 | 3.229 ± 0.497 | 1.836 ± 0.243 | 2.530 ± 0.472 | 187 ± 21 | 114 ± 13 | 11.97 ± 1.74 | 14.06 ± 2.53 |

**G. Cost of informed flow at each offset: paired change from f = 0 at the same offset ($ per hour)**

| Offset | Δ net f=0.4 v6 | Δ net f=0.4 v8 | Δ net f=0.8 v6 | Δ net f=0.8 v8 | Δ gross f=0.4 v6 | Δ gross f=0.4 v8 | Δ gross f=0.8 v6 | Δ gross f=0.8 v8 |
|---|---|---|---|---|---|---|---|---|
| offset 0 | -41.13 ± 6.68 | -59.63 ± 22.07 | -117.99 ± 7.87 | -112.04 ± 18.52 | -39.78 ± 5.97 | -52.02 ± 24.24 | -111.62 ± 9.86 | -93.33 ± 21.07 |
| offset 1 | 1.38 ± 7.58 | -9.71 ± 5.24 | -35.10 ± 7.87 | -20.72 ± 5.90 | 0.91 ± 7.48 | -11.32 ± 5.24 | -34.54 ± 7.70 | -20.19 ± 5.82 |
| offset 2 | -0.35 ± 5.37 | -4.37 ± 2.78 | -11.08 ± 6.03 | 3.41 ± 4.03 | -0.83 ± 5.31 | -4.76 ± 2.74 | -11.53 ± 5.98 | 2.95 ± 4.15 |
| offset 3 | 1.39 ± 5.85 | 1.50 ± 4.27 | 12.08 ± 5.27 | 0.29 ± 3.99 | 0.95 ± 5.61 | 1.44 ± 4.23 | 11.72 ± 5.11 | 0.36 ± 3.93 |

### Queue position

Every placed order is bucketed by the number of orders ahead of it at its price when it was placed (`ahead` in `_mm_orders.csv` and `_mm_fills.csv`), pooling all 20 seeds. Filled share = placed orders with at least one fill / placed orders; most of the others were cancelled when the quote moved. The markout standard errors treat fills as independent, so they understate the uncertainty.

**Being first at a price is not the best place here.** On v6, orders with 0 ahead were filled least often (13.1%) and orders with more than 10 ahead most often (37.6%); on v8, orders with 1-2 ahead fill most often (46.2%). Fills with 1-5 ahead have the worst 1 s markouts (v6 0.64-0.66, v8 0.74-0.76 ticks), and fills with more than 10 ahead the best (v6 0.17, v8 0.42). A likely reason, not checked: an order with 0 ahead usually sits at an empty level, either one a price move has just created or one behind the best because of skew, and such levels are short-lived, while a long queue is a level the market is holding. Under informed flow (f = 0.8), fills with 1-10 ahead become much more adverse (10 s: v6 0.55-0.61 → 0.92-1.05 ticks), while fills with 0 ahead do not (v6 0.57 → 0.37, v8 0.59 → 0.51).

**Queue position, baseline: all fills of 20 seeds pooled, bucketed by orders ahead when placed (markout: quantity-weighted mean ± per-fill standard error, ticks)**

| Orders ahead | Placed v6 | Placed v8 | Fills v6 | Fills v8 | Filled share v6 | Filled share v8 | Markout 1 s v6 | Markout 1 s v8 | Markout 10 s v6 | Markout 10 s v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 10,677 | 6,378 | 1,502 | 2,504 | 13.1% | 35.7% | 0.499 ± 0.031 | 0.486 ± 0.023 | 0.572 ± 0.049 | 0.590 ± 0.048 |
| 1-2 | 6,631 | 6,313 | 1,882 | 3,092 | 27.2% | 46.2% | 0.663 ± 0.030 | 0.744 ± 0.022 | 0.612 ± 0.044 | 0.784 ± 0.036 |
| 3-5 | 3,115 | 3,762 | 749 | 1,543 | 23.2% | 39.0% | 0.640 ± 0.047 | 0.760 ± 0.032 | 0.591 ± 0.074 | 0.772 ± 0.051 |
| 6-10 | 3,846 | 5,174 | 822 | 1,389 | 20.0% | 25.3% | 0.481 ± 0.032 | 0.630 ± 0.036 | 0.551 ± 0.056 | 0.682 ± 0.064 |
| >10 | 4,259 | 4,462 | 1,721 | 1,358 | 37.6% | 28.7% | 0.173 ± 0.013 | 0.424 ± 0.030 | 0.209 ± 0.024 | 0.519 ± 0.052 |

**Queue position, informed f = 0.8: all fills of 20 seeds pooled, bucketed by orders ahead when placed (markout: quantity-weighted mean ± per-fill standard error, ticks)**

| Orders ahead | Placed v6 | Placed v8 | Fills v6 | Fills v8 | Filled share v6 | Filled share v8 | Markout 1 s v6 | Markout 1 s v8 | Markout 10 s v6 | Markout 10 s v8 |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 15,757 | 7,420 | 1,722 | 2,321 | 10.1% | 28.8% | 0.526 ± 0.030 | 0.517 ± 0.025 | 0.368 ± 0.044 | 0.513 ± 0.037 |
| 1-2 | 7,029 | 5,630 | 1,785 | 2,460 | 24.4% | 41.2% | 0.812 ± 0.030 | 0.942 ± 0.029 | 0.932 ± 0.047 | 1.063 ± 0.038 |
| 3-5 | 3,593 | 3,496 | 778 | 1,206 | 20.8% | 33.0% | 0.858 ± 0.048 | 0.933 ± 0.038 | 1.050 ± 0.072 | 0.985 ± 0.053 |
| 6-10 | 4,070 | 4,502 | 688 | 987 | 16.2% | 21.0% | 0.717 ± 0.041 | 0.811 ± 0.039 | 0.916 ± 0.065 | 0.875 ± 0.053 |
| >10 | 3,478 | 3,391 | 1,006 | 850 | 27.1% | 23.7% | 0.400 ± 0.027 | 0.430 ± 0.028 | 0.624 ± 0.044 | 0.617 ± 0.042 |

### Market impact

These runs use the same seeds with and without the baseline market maker. Background trades (trades not involving the market maker) per second fall by 5.5% on v6 (-0.078 ± 0.054) and 3.7% on v8 (-0.061 ± 0.039). All trades rise by 1.1% and 4.6%, and mid moves change by +5.8% and -4.5%. None of these changes is more than 2 standard errors; the largest is v8's rise in all trades, at 1.9. The market maker takes part in about 6.5% (v6) and 7.9% (v8) of all trades, and its fills partly replace trades the background would have made with other resting orders. Pairing barely narrows the errors (v6 background trades: ±0.054 paired against ±0.063 unpaired), which shows how quickly the background diverges once the market maker trades.

**Market impact: no market maker vs baseline market maker (same seeds); Δ = paired difference**

| Statistic | No MM v6 | Baseline MM v6 | Δ v6 | Δ% v6 | No MM v8 | Baseline MM v8 | Δ v8 | Δ% v8 |
|---|---|---|---|---|---|---|---|---|
| Background trades per second | 1.417 ± 0.054 | 1.339 ± 0.032 | -0.078 ± 0.054 | -5.5% | 1.658 ± 0.034 | 1.597 ± 0.036 | -0.061 ± 0.039 | -3.7% |
| All trades per second | 1.417 ± 0.054 | 1.432 ± 0.035 | 0.015 ± 0.055 | +1.1% | 1.658 ± 0.034 | 1.735 ± 0.040 | 0.076 ± 0.041 | +4.6% |
| Mid moves per hour | 284.0 ± 20.9 | 300.6 ± 17.6 | 16.6 ± 24.1 | +5.8% | 335.8 ± 14.5 | 320.6 ± 14.1 | -15.2 ± 13.4 | -4.5% |
