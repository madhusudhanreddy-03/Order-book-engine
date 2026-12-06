# Market maker

The market maker is an optional agent inside `sim.cpp`, turned on with `mm=1` and `key=value` settings: `offset`, `size`, `skew`, `limit`, `policy` (`eager` or `patient`), `tol` and `latency`. It writes `<prefix>_mm_orders.csv`, `<prefix>_mm_fills.csv` (with the mid 1, 10 and 60 s after each fill, and whether the fill was as taker) and `<prefix>_mm_pnl.csv` (one row per simulated second), and prints a summary on stderr. `sim_check.py` checks that its fills are exactly the engine's trades with its orders, and that its accounting is exact (see [Market simulator](simulator.md#market-simulator)).

## Fees and rebates

**Options.** `rebate=<dollars per share>` is earned on the market maker's passive fills, when an incoming order trades with its resting quote. `take_fee=<dollars per share>` is paid on its aggressive fills, when a quote it sends crosses the book on arrival, which can happen with `latency` because the quote was computed from a book that has since changed. Both default to 0, take at most 4 decimals and at most $1. Example: `rebate=0.0029 take_fee=0.0030`. Fees only change the accounting, not what the market maker does. With both 0 or both left out, every output is byte-identical to the binary from before fees were added (checked for v4-v8, seeds 1 and 2, 3,600 s, without the market maker and with two market-maker settings).

**Exact accounting.** Money is counted in integer units of $0.0001: a tick ($0.01) is 100 units, so a half-tick mid is 50 units and a fee of $0.0029 is 29 units. Nothing is rounded.

- Gross trading profit = cash from trades + inventory × mid.
- Rebates earned = rebate × passive shares; fees paid = take_fee × shares taken.
- Net profit = gross trading profit + rebates earned - fees paid.

With fees on, `cash` in the pnl file and the summary includes rebates and fees, so the identity cash + inventory × mid = profit (the net profit) still holds exactly. The pnl file gains three columns, `gross_profit`, `rebates` and `fees` (4 decimals), and stderr reports the gross trading profit (= spread earned + inventory profit), the rebates and fees with the shares they were paid on, the net profit, and the maximum drawdown of the per-second net profit. `sim_check.py` recomputes rebates and fees from the fills file's `taker` column. In every pnl row it checks cash + inventory × mid = profit and gross profit + rebates - fees = profit, and it checks the last row and the summary against the fills. It runs this for a v6 run with `rebate=0.0029 take_fee=0.0030` (patient policy, which also takes liquidity), and for a v6 run that adds the informed-flow stress test.

**Fee levels (Nasdaq, 2012).** The simulator is calibrated to MSFT on Nasdaq on 2012-06-21, so the fees are Nasdaq's 2012 levels for securities priced at $1 or more:

- $0.0030 per share to take (remove) liquidity;
- tiered credits for adding displayed liquidity, up to about $0.0029 per share in the highest-volume tiers.

Source: Nasdaq's 2012 fee filings with the SEC for its Rule 7018 fee schedule (for example SR-NASDAQ-2012-040 and SR-NASDAQ-2012-047). Tiers depend on a member's monthly volume, and a small market maker would earn a lower credit, so $0.0029 is an upper bound.

**Illustration** (v6, seed 1, 3,600 s, `mm=1 offset=0 size=100 skew=0.5 limit=1000 policy=eager`, without and with `rebate=0.0029 take_fee=0.0030`, and the informed-flow [stress test](simulator.md#stress-test-layer-informed-flow) at 0, 1x and 2x with `sigma=0.4004`). Markouts are the quantity-weighted mid move against the market maker after its fills, in ticks:

| Informed flow | Fees | Net profit | Gross trading profit | Rebates | Fees paid | Fills | Markout 1 s | Markout 10 s |
|---|---|---|---|---|---|---|---|---|
| 0 | none | $3.04 | $3.04 | $0 | $0 | 317 | 0.545 | 0.558 |
| 0 | 2012 Nasdaq | $89.69 | $3.04 | $86.65 | $0 | 317 | 0.545 | 0.558 |
| 1x (f = 1.0) | none | -$160.76 | -$160.76 | $0 | $0 | 204 | 0.931 | 1.130 |
| 1x (f = 1.0) | 2012 Nasdaq | -$104.47 | -$160.76 | $56.28 | $0 | 204 | 0.931 | 1.130 |
| 2x (f = 1.0) | none | -$160.76 | -$160.76 | $0 | $0 | 204 | 0.931 | 1.130 |
| 2x (f = 1.0) | 2012 Nasdaq | -$104.47 | -$160.76 | $56.28 | $0 | 204 | 0.931 | 1.130 |

This is one seed, so it illustrates the mechanics rather than measuring an effect. 1x and 2x are the same runs: the calibration found no f that reaches the real drift, so 1x is f = 1.0 and 2x is capped at 1.0. Two things stand out:

- Without informed flow, almost all of this market maker's net profit is the rebate: $86.65 of $89.69 (it traded 29,880 shares, all passive, so it paid no fees).
- With informed flow, its markouts nearly double, it trades less, and it loses $160.76 before fees. The rebate covers about a third of that loss.

The informed flow is a stress test, not part of the validated simulator.
