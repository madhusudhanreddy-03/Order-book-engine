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
