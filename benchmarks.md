## Baseline (Nov 27)
- Input: gen.exe seed 1 (earlier generator version), 1,000,000 lines (820,416 orders, rest cancels)
- Measures: reading + parsing + matching (end to end)
- Median of 5 runs: 1.391 s → ~590,000 orders/sec
- Range: 1.124 – 1.674 s

## Load and matching timed separately (Nov 27)
- Same input: gen.exe seed 1, 1,000,000 lines, 820,416 orders
- Load (read + parse), median of 5: 0.316 s
- Matching only, median of 5: 0.843 s (range 0.637 – 1.039)
- ≈ 973,000 orders/sec, ≈ 1.03 µs per order on average

## Per-order latency (Nov 27)
- Same input, 820,416 orders, median of 5 runs
- P50 0.3 us | P99 1.0 us | P99.9 3.4 us | Max ~6.4 ms
- Matching ≈ 1.2M orders/sec (runs vary 0.56–1.02 s)
- Windows clock resolution ~100 ns, so latencies are rounded to 0.1 us
- Max is dominated by rare stalls: OS pauses, plus vector/hash-map growth inside the timed region

## Pre-allocating Trades and mp (Nov 27)
- Change: Trades.reserve() and mp.reserve() before matching
- Median of 5 runs, before → after:
  - P50: 0.3 → 0.3 us
  - P99: 1.0 → 0.9 us
  - P99.9: 3.4 → 2.8 us
  - Max: 6362 → 333 us (~19x lower)
  - Throughput: ~1.20M → ~1.32M orders/sec
- Conclusion: vector growth and hash-map rehashing inside the timed loop caused the ms-level spikes

## Cancel: row search, deep book (Nov 28)
- Input: gen_deep seed 1: 100,000 resting orders on 10 price levels (~10,000 per row), then 100,000 shuffled cancels (all succeed)
- Cancel latency, median of 5: P50 43.9 us | P99 552 us | P99.9 954 us | Max 12.7 ms
- Total matching time: 8.07 s
- On the normal input (big2.txt), cancels appeared < 0.1 us; that was a measurement bug (see Nov 30 corrections). Real values: P50 0.2 us, P99 1.4 us.

## Cancel: direct erase with saved list iterator (Nov 28) — numbers invalid, see Nov 30 correction
- Change: mp stores {side, price, list iterator}; cancel erases directly instead of searching the row
- Deep book (gen_deep seed 1), cancel latency, median of 5, before → after:
  - P50: 43.9 → 0.5 us (~88x)
  - P99: 552 → 1.1 us (~500x)
  - P99.9: 954 → 2.6 us (~370x)
  - Max: 12.7 ms → 145 us
  - Total matching: 8.07 s → 0.090 s (~90x)
- Complexity: O(log P + k) → O(log P)

## Correction: cancel percentile indexing (Nov 30)
- Bug: cancel percentiles were indexed with lat.size() (order count) instead of lat_cancel.size(), so on big.txt/big2.txt they read unwritten memory and showed 0 us.
- Unaffected: order latencies, throughput, cancel max, and deep-book cancel percentiles (equal list sizes there).
- Correct values are in the "Fixed map version" and "Price-indexed arrays" entries below.

## Correction: duplicate-insertion bug (Nov 30)
- Bug: after the cancel-iterator change (Nov 28), addOrder pushed every resting order twice on main.
- Found when the map and array versions gave different output on big.txt; brute agreed with the array version on the first 200 lines.
- Invalid until re-measured: deep-book "after iterator" numbers, Finding 3's 0.399 s, the 2.05M orders/sec headline, and the "P99.9 rose to 6.3 us" observation.
- Fix: removed the duplicate push_back; stress test now uses 300-line inputs.

## Fixed map version, re-measured (Nov 30, median of 5)
- big.txt: matching 0.354 s (~2.32M orders/sec); order P50/P99/P99.9 0.2/0.7/2.3 us, max 295 us; cancel P50/P99/P99.9 0.2/1.4/52.7 us, max 257 us; 19,141 of 179,584 cancels succeed
- deep.txt: matching 0.097 s; cancel P50/P99/P99.9 0.5/1.1/9.3 us, max 290 us

## Price-indexed arrays (Nov 30, same session, median of 5)
- big.txt: load 0.321 s; matching 0.319 s (~2.57M orders/sec, ~3.1M ops/sec); order P50/P99/P99.9 0.2/0.6/2.0 us, max 302 us; cancel P50/P99/P99.9 0.2/1.4/55.0 us, max 358 us
- deep.txt: matching 0.085 s; cancel P50/P99/P99.9 0.5/1.1/4.2 us, max 211 us
- vs map: ~1.11x faster on big.txt, ~1.14x on deep.txt

## No output inside the timed loop (Nov 30, interleaved with previous build, median of 5)
- Change: failed-cancel and invalid-line messages recorded as {type, id} during matching, printed after the timer; cancelOrder returns bool. Output byte-identical.
- Matching: 0.296 -> 0.242 s (~1.22x); ~3.39M orders/sec (~4.1M ops/sec)
- Load 0.318 -> 0.321 s (unchanged); order P50/P99/P99.9 0.2/0.6/2.0 -> 0.2/0.6/1.9 us; order max 260.6 us both
- Cancel P50/P99/P99.9: 0.2/1.4/36.4 -> 0.1/1.1/2.0 us (P99.9 ~18x lower); cancel max 307.5 -> 191.9 us
- Confirms the cancel P99.9 tail was cout buffer flushes inside the timed region.
- Max values vary widely between runs (new build order max 128-484 us); treat as rough.

## Node pool and id array (Nov 30, three builds interleaved in one session, median of 5)
- Builds: ob_main.exe (std::list per level + unordered_map), ob_pool.exe (node pool only), build\ob.exe (node pool + id array). 5 rounds of (main, pool, ob) on big.txt, then 5 on deep.txt.
- Output byte-identical across all three on big.txt and deep.txt (fc: "no differences encountered").
- big.txt, main -> pool -> ob:
  - Load: 0.343 / 0.341 / 0.336 s (unchanged)
  - Matching: 0.261 -> 0.212 -> 0.154 s; ~3.15M -> ~3.87M -> ~5.34M orders/sec (~6.5M ops/sec for ob)
  - Order P50/P99/P99.9: 0.2/0.7/2.1 -> 0.1/0.5/1.7 -> 0.1/0.3/0.6 us
  - Cancel P50/P99/P99.9: 0.2/1.1/1.5 -> 0.1/1.0/1.4 -> 0.1/0.5/0.7 us; 19,141 of 179,584 cancels succeed
- deep.txt, main -> pool -> ob:
  - Matching: 0.115 -> 0.090 -> 0.037 s; ~0.87M -> ~1.11M -> ~2.67M orders/sec
  - Order P50/P99/P99.9: 0.1/0.3/45.5 -> 0.1/0.2/0.7 -> 0.1/0.1/0.3 us
  - Cancel P50/P99/P99.9: 0.7/1.3/14.9 -> 0.6/1.2/4.9 -> 0.2/0.5/0.7 us
  - Short runs, noisy: ob matching ranged 0.033 - 0.056 s
- Node pool vs list: ~1.23x on big.txt, ~1.28x on deep.txt. Id array vs map: ~1.38x on big.txt, ~2.41x on deep.txt. Both: ~1.70x and ~3.08x.
- Memory: sizeof(Node) 32 B, sizeof(Level) 8 B. Levels 8,000,008 B per side, 16.0 MB both sides (std::list levels: 24,000,024 B per side). Pool for big.txt: 769,942 valid orders x 32 B = 24,638,144 B. loc: 820,417 x 4 B = 3,281,668 B.
- Absolute times drift between days: ob_main.exe (same main.cpp as the "no output inside the timed loop" build, 0.242 s then) measured 0.261 s here. Compare same-session ratios only.
- Max values not recorded (vary widely between runs).

## Line-by-line input reading (Dec 3)
- Change: read each line with getline, strip a trailing \r, split on spaces/tabs. A malformed line is rejected on its own ("Invalid order"; BUY/SELL lines still use an id, CANCEL/MODIFY lines don't) and reading continues.
- Removes the old quirk where a non-numeric token (cin >> failing) stopped reading the rest of the input.
- big.txt: load 0.317 -> 0.212 s; matching unchanged.

## IOC and FOK (Dec 3)
- Change: optional 4th word IOC/FOK on BUY/SELL lines. IOC trades up to the limit and drops the leftover. FOK counts available quantity first (stops when enough, when the price passes the limit, or when every resting order on that side is counted); if not enough: no trades, "FOK killed: #id". Neither rests.
- First version (tif as int): sizeof(Command) 40 -> 48 B; matching ~5% slower on big.txt.
- Second version (tif as char in existing padding after is_market): sizeof(Command) back to 40 B; matching 0.1508 -> 0.1553 s (~3% slower).
- Trades reserved for the worst case.

## MODIFY (Dec 3)
- Change: MODIFY <id> <qty> <price>, qty = new remaining quantity. Same price and qty <= current keeps queue position; higher qty or new price removes the order and re-enters it as a new incoming order with the same id (may trade; leftover goes to the back of the queue). Not resting: "Modify failed: #id not found".
- brute.cpp: time priority now from an arrival counter instead of the id (a modified order keeps its id but can lose its place).
- Trades reserved as 2 x (valid orders + valid modifies).
- big.txt matching: 0.1530 vs 0.1518 s (within noise).

## Totals: before vs after IOC/FOK/MODIFY (Dec 3, interleaved in one session, median of 5)
- Builds: ob_before_orders.exe (line-by-line reading, before IOC/FOK/MODIFY), build\ob.exe (current). cmake --build build first (up to date). 5 rounds of (before, ob) on big.txt, then 5 on deep.txt.
- Output byte-identical on big.txt and deep.txt (fc: "FC: no differences encountered"). Neither input contains IOC, FOK or MODIFY lines.
- big.txt, before -> ob:
  - Load: 0.213 / 0.216 s
  - Matching: 0.1502 -> 0.1515 s (~1% slower, within noise; runs 0.1463-0.1611 vs 0.1459-0.1564)
  - ~5.46M -> ~5.42M orders/sec; ~6.66M -> ~6.60M ops/sec (1,000,000 lines)
  - Order P50/P99/P99.9: 0.1/0.3/0.6 -> 0.1/0.3/0.6 us
  - Cancel P50/P99/P99.9: 0.1/0.5/1.0 -> 0.1/0.5/1.0 us
- deep.txt, before -> ob:
  - Load: 0.036 / 0.036 s
  - Matching: 0.0323 -> 0.0304 s (within noise; runs 0.0310-0.0361 vs 0.0295-0.0319)
  - ~3.10M -> ~3.28M orders/sec; ~6.20M -> ~6.57M ops/sec (200,000 lines)
  - Order P50/P99/P99.9: 0.1/0.1/0.3 -> 0.1/0.1/0.3 us
  - Cancel P50/P99/P99.9: 0.1/0.5/0.8 -> 0.1/0.5/0.9 us
- Cancel P99.9 on big.txt is 1.0 us for both builds (0.7 us on Nov 30): day-to-day drift, not a regression.
- Max values not recorded (vary widely between runs).

## Real data: LOBSTER AAPL replay (Dec 3, interleaved with big.txt, median of 5)
- Data: LOBSTER free sample, AAPL 2012-06-21 (Nasdaq), 9:30-10:30, message file only (AAPL_2012-06-21_34200000_37800000_message_50.csv, 91,997 events). Not in the repo (data/ in .gitignore).
- Events: type 1: 44,256, type 2: 469, type 3: 41,004, type 4: 4,067, type 5: 2,201, types 6/7: 0.
- Type 4 direction = side of the resting order: all 4,055 type 4 events on orders seen as type 1 have that order's direction (0 differ).
- convert_lobster.py -> real.txt, real_expected.csv:
  - Lines written: 89,712 (BUY 21,750, SELL 22,506, BUY IOC 2,220, SELL IOC 1,835, CANCEL 40,932, MODIFY 469; no partial cancel reached 0)
  - Skipped: 2,285 (type 5 hidden: 2,201; type 3 unknown id: 72; type 4 unknown id: 12). The 19 sub-cent rows are all type 5.
  - Expected trades: 4,055
- check_real.py, per IOC:
  - Exact: 3,989 (98.4%)
  - Same price and qty, different resting order: 36 (0.9%)
  - Different price: 28 (0.7%)
  - No fill: 2 (<0.1%)
  - Other: 0
  - Engine trades: 4,104. 70 (in 50 IOCs) hit an order fully executed earlier in the real data. 1 trade between two limit orders, no IOC (buy #46401 sell #46462 100 @ 585.55).
- Real book: at most 413 resting orders on 240 price levels (following the real data).
- Benchmark: cmake --build build (up to date), then 5 rounds of (real.txt, big.txt).
  - Lines: 89,712 / 1,000,000
  - Cancels: 40,932 (46%) / 179,584 (18%); modifies: 469 / 0
  - Load: 0.021 / 0.234 s
  - Matching: 0.0112 / 0.165 s (runs 0.0108-0.0115 vs 0.1557-0.1745)
  - ~4.30M / ~4.99M orders/sec; ~7.99M / ~6.08M ops/sec
  - Order P50/P99/P99.9: 0.1/0.1/0.4 / 0.1/0.3/0.6 us
  - Cancel P50/P99/P99.9: 0.1/0.1/0.3 / 0.1/0.5/0.7 us
  - Modify P50/P99/P99.9: 0.1/0.1/0.3 us / none
- big.txt matching 0.165 s here vs 0.152 s in the Totals entry above: day-to-day drift.
- Real run is ~11 ms with a small book: noisy, and not a deep-book test.
- Max values not recorded (vary widely between runs).

## Real data: five LOBSTER stocks (Dec 5)
- Data: LOBSTER message files, 2012-06-21 (Nasdaq), in data/lobster (not in the repo; free samples from lobsterdata.com): AAPL, MSFT, SPY 9:30-10:30 with 50 levels; GOOG, INTC 9:30-16:00 with 10 levels. All prices fit 1-1,000,000 ticks (0 rows outside).
- convert_lobster.py <message.csv> <out_prefix> and check_real.py <out_prefix> take arguments now; with none they still write and read real.txt (output byte-identical to Dec 3). replay_all.py runs both on every file and prints one table.
- Per stock, AAPL / GOOG / INTC / MSFT / SPY:
  - Events: 91,997 / 147,916 / 624,040 / 141,507 / 1,154,737; per hour: 91,997 / 22,756 / 96,006 / 141,507 / 1,154,737
  - Lines written: 89,712 / 140,640 / 618,605 / 140,837 / 1,153,282; cancel share 45.6 / 44.2 / 44.9 / 45.1 / 47.3%
  - Skipped hidden executions: 2,201 / 3,913 / 3,559 / 606 / 1,203; unknown order id: 84 / 3,363 / 1,876 / 64 / 252
  - Expected trades: 4,055 / 7,233 / 28,401 / 6,549 / 33,140
  - Exact: 98.4 / 58.2 / 72.5 / 88.4 / 80.1%
  - Different resting order: 36 / 327 / 7,253 / 706 / 6,290; different price: 28 / 1,987 / 4 / 7 / 72; no fill: 2 / 658 / 457 / 33 / 152; other: 0 / 55 / 91 / 16 / 96
  - Engine trades: 4,104 / 12,655 / 35,441 / 6,961 / 37,860; against an order already fully executed in the real data: 70 / 1,794 / 4,004 / 366 / 3,551; between two limit orders: 1 / 4,394 / 2,758 / 32 / 1,173
  - Book following the real events: max resting 413 / 3,944 / 5,036 / 1,325 / 705; max price levels 240 / 1,632 / 193 / 158 / 163; widest bid-ask 92 / 235 / 5 / 16 / 16 ticks
- Real data alone (no engine), from replay_all.py:
  - Executions on the oldest live order at their price (file order): 99.4 / 62.1 / 45.6 / 96.9 / 94.4%
  - Orders queued at the traded price, median / p90: 1/2, 2/5, 17/47, 6/17, 5/16 as given; 1/2, 1/3, 11/37, 6/17, 5/16 after hindsight cancels
- 10-level correction (hindsight cancels, in replay_all.py): before each real execution, cancel every live order on that side never seen again in the file and ahead of the executed order. Cancels added: 0 / 2,786 / 1,570 / 8 / 19. Oldest-order share after: 99.4 / 99.9 / 97.6 / 96.9 / 94.4%. Exact after: 98.4 / 98.1 / 87.0 / 88.4 / 80.1%.
- Check of the correction (check_10level.py; first run as a one-off script, same numbers): the 50-level files cut to 10 levels (events more than 10 levels from the best price dropped, levels counted from orders known in the file; dropped 20.7 / 5.9 / 2.9% of events for AAPL / MSFT / SPY). Exact 98.4 / 88.4 / 80.1% -> 63.7 / 67.5 / 68.7%; with hindsight cancels (1,042 / 547 / 2,223 added) back to 98.3 / 88.4 / 80.0%.
- One-off analysis (not in the repo):
  - Of the executions not on the oldest order in the uncorrected 10-level files, the skipped order is never seen again in 2,739 of 2,744 (GOOG) and 15,049 of 15,445 (INTC).
  - Spread just before executions: 1 tick for 1% (AAPL, GOOG), 97% (INTC), 95% (MSFT), 88% (SPY); 3+ ticks for 96% (AAPL, GOOG).
  - Same-instant sweeps listed out of order: comparing whole sweeps instead of single IOCs changes 3 IOCs in total (MSFT).
- Benchmark: cmake --build build (up to date), then 5 rounds of (AAPL, GOOG, INTC, MSFT, SPY replay files, big.txt), median of 5:
  - SPY hour: 1,153,282 lines (544,974 cancels, 2,176 modifies); load 0.252 s; matching 0.1385 s (runs 0.1359-0.1452); ~4.38M orders/sec, ~8.33M ops/sec; order 0.1/0.1/0.3 us, cancel 0.1/0.1/0.3 us, modify 0.1/0.2/0.3 us
  - AAPL hour: load 0.019 s; matching 0.0108 s (0.0107-0.0124); ~4.45M orders/sec, ~8.27M ops/sec; order 0.1/0.1/0.4, cancel 0.1/0.1/0.3, modify 0.1/0.1/0.2 us
  - MSFT hour: load 0.027 s; matching 0.0174 s (0.0166-0.0180); ~4.39M orders/sec, ~8.08M ops/sec; order 0.1/0.1/0.3, cancel 0.1/0.1/0.3, modify 0.1/0.1/0.3 us
  - GOOG day: load 0.027 s; matching 0.0174 s (0.0169-0.0183); ~4.51M orders/sec, ~8.08M ops/sec; order 0.1/0.2/0.4, cancel 0.1/0.1/0.3, modify 0.1/0.1/0.1 us (18 modifies only)
  - INTC day: load 0.125 s; matching 0.0769 s (0.0739-0.0883); ~4.33M orders/sec, ~8.05M ops/sec; order 0.1/0.1/0.3, cancel 0.1/0.1/0.3, modify 0.1/0.1/0.3 us
  - big.txt: load 0.217 s; matching 0.1625 s (0.1469-0.1703); ~5.05M orders/sec, ~6.15M ops/sec; order 0.1/0.3/0.6, cancel 0.1/0.5/0.7 us
- AAPL 0.0108 s and big.txt 0.1625 s here vs 0.0112 s and 0.165 s on Dec 3: drift between sessions.
- An earlier run in the same day (matching only, 5 rounds) gave SPY 0.1401 s and big.txt 0.1527 s; the table above is from one session with latencies.
- Max values not recorded (vary widely between runs).

## Market simulator v1-v5 (Dec 5)
- Simulator: sim.cpp, calibrated to MSFT 2012-06-21 9:30-10:30 by calibrate.py (data/calib/MSFT.params). Versions: v1 818fd04, v2 (committed together with v3 in 90bd51b, so not rebuildable on its own), v3 90bd51b, v4 d6021a7, v5 e6542db.
- Validation: validate.py MSFT 20 <label>: seeds 1-20, 3,600 recorded seconds each after a 300 s warm-up, each simulated message file measured with calibrate.py's code; real values after calibrate.py's 60 s warm-up. Mean ± standard error across the 20 seeds. Tables in data/sim/validation_MSFT_v1..v5.txt.
- The gap, ratio, reversal and after-a-move rows were added to validate.py in v4 and v5. For v1 and v3 they were measured afterwards by rebuilding sim.cpp from those commits (both reproduced every earlier value exactly); v2 has "-".
- Acceptance rule (fixed before v3): spread at 1 tick at least 90% of the time and 10-second mid std within a factor of 2 of real (1.266). v1 no (std 12.9x too small), v2 no (spread 70.6%, std 3.5x too small), v3 no (2.2x), v4 no (2.8x), v5 yes (95.5%, 1.32x). v5 passes partly because two errors offset: about twice as many price moves as real (946-1,062 per hour in seeds 1-3 vs 472), with 77% reversals vs 46%.

| Statistic | Real | v1 | v2 | v3 | v4 | v5 |
|---|---|---|---|---|---|---|
| Spread 1 tick (time share) | 98.02% | 98.04% ± 0.35% | 70.56% ± 1.54% | 94.59% ± 0.10% | 98.38% ± 0.07% | 95.48% ± 0.22% |
| Spread 2 ticks | 1.98% | 1.04% ± 0.19% | 16.17% ± 0.57% | 5.41% ± 0.10% | 1.59% ± 0.07% | 3.84% ± 0.18% |
| Spread 3+ ticks | 0.01% | 0.93% ± 0.28% | 13.28% ± 1.28% | 0.01% ± 0.00% | 0.03% ± 0.00% | 0.68% ± 0.04% |
| Spread mean (ticks) | 1.020 | 1.042 ± 0.011 | 1.571 ± 0.050 | 1.054 ± 0.001 | 1.017 ± 0.001 | 1.053 ± 0.003 |
| Mid change std 1 s (ticks) | 0.387 | 0.033 ± 0.005 | 0.131 ± 0.003 | 0.322 ± 0.003 | 0.205 ± 0.004 | 0.364 ± 0.010 |
| Mid change std 10 s (ticks) | 1.266 | 0.098 ± 0.014 | 0.364 ± 0.009 | 0.570 ± 0.004 | 0.457 ± 0.009 | 0.961 ± 0.028 |
| Mid unchanged over 1 s | 89.46% | 99.74% ± 0.05% | 94.92% ± 0.21% | 82.76% ± 0.29% | 93.93% ± 0.19% | 87.28% ± 0.59% |
| Mid unchanged over 10 s | 49.11% | 98.49% ± 0.23% | 74.43% ± 0.84% | 60.72% ± 0.51% | 81.95% ± 0.48% | 67.64% ± 1.38% |
| Best bid orders median | 17.000 | 55.650 ± 0.844 | 15.050 ± 0.153 | 22.400 ± 1.164 | 20.050 ± 0.294 | 11.400 ± 0.419 |
| Best bid orders p90 | 28.000 | 74.850 ± 0.995 | 24.750 ± 0.331 | 77.350 ± 1.484 | 34.150 ± 0.504 | 27.350 ± 0.554 |
| Best ask orders median | 15.000 | 55.300 ± 0.673 | 15.000 ± 0.229 | 19.250 ± 1.516 | 19.950 ± 0.500 | 11.650 ± 0.449 |
| Best ask orders p90 | 28.000 | 74.000 ± 0.894 | 24.850 ± 0.310 | 77.200 ± 1.676 | 33.550 ± 0.540 | 27.250 ± 0.692 |
| Best bid qty median | 7,300 | 27,143 ± 393 | 7,177 ± 79.335 | 11,100 ± 443 | 10,027 ± 157 | 5,812 ± 238 |
| Best bid qty p90 | 16,166 | 39,316 ± 662 | 13,347 ± 195 | 39,948 ± 1,089 | 18,457 ± 331 | 14,319 ± 305 |
| Best ask qty median | 6,683 | 27,201 ± 347 | 7,191 ± 117 | 10,332 ± 653 | 9,880 ± 248 | 5,880 ± 214 |
| Best ask qty p90 | 13,618 | 38,808 ± 783 | 13,326 ± 235 | 38,988 ± 862 | 18,147 ± 320 | 14,526 ± 299 |
| Queue at traded price median | 6.000 | 52.350 ± 0.504 | 13.000 ± 0.145 | 4.250 ± 0.099 | 9.250 ± 0.228 | 4.200 ± 0.092 |
| Queue at traded price p90 | 17.000 | 72.300 ± 0.616 | 23.050 ± 0.223 | 69.950 ± 1.249 | 26.550 ± 0.336 | 15.750 ± 0.486 |
| Gaps opened by execution: price keeps move | 78.81% | 60.71% ± 6.65% | - | 50.44% ± 0.41% | 77.14% ± 0.56% | 77.58% ± 0.39% |
| Gaps opened by cancel: price keeps move | 62.34% | 57.63% ± 10.15% | - | 50.27% ± 0.42% | 77.24% ± 0.76% | 76.73% ± 0.38% |
| Mid std ratio 10 s / 1 s | 3.270 | 2.991 ± 0.065 | - | 1.770 ± 0.010 | 2.234 ± 0.031 | 2.637 ± 0.023 |
| Price moves that reverse the previous move | 46.28% | 68.85% ± 8.91% | - | 99.14% ± 0.09% | 91.54% ± 0.43% | 77.21% ± 0.27% |
| After a move: qty at new best, advancing side | 700 | 498 ± 166 | - | 285 ± 8.192 | 272 ± 9.614 | 290 ± 6.882 |
| After a move: qty at opposite best | 5,900 | 14,339 ± 1,830 | - | 34,389 ± 637 | 9,729 ± 215 | 2,090 ± 28.517 |
| New limit orders per s | 19.429 | 19.261 ± 0.016 | 19.434 ± 0.016 | 30.253 ± 0.304 | 18.005 ± 0.210 | 27.315 ± 0.700 |
| Cancels per s | 17.888 | 17.988 ± 0.018 | 18.310 ± 0.018 | 29.063 ± 0.297 | 16.996 ± 0.194 | 26.046 ± 0.673 |
| Executions per s | 1.822 | 2.029 ± 0.009 | 1.682 ± 0.010 | 1.959 ± 0.021 | 1.418 ± 0.027 | 1.970 ± 0.050 |
| Aggressor size median | 300 | 300 ± 0.000 | 300 ± 0.000 | 213 ± 3.168 | 292 ± 4.187 | 290 ± 2.977 |
| Aggressor size mean | 912 | 804 ± 5.537 | 895 ± 7.343 | 644 ± 6.020 | 1,018 ± 10.258 | 759 ± 8.601 |
| Placement: join best | 65.18% | 65.80% ± 0.04% | 65.85% ± 0.04% | 74.24% ± 0.16% | 63.55% ± 0.31% | 72.35% ± 0.47% |
| Placement: improve best | 0.91% | 0.02% ± 0.00% | 0.27% ± 0.01% | 1.58% ± 0.01% | 0.80% ± 0.02% | 1.45% ± 0.03% |
| Fate: executed | 7.42% | 6.49% ± 0.04% | 5.64% ± 0.05% | 3.81% ± 0.05% | 5.44% ± 0.06% | 4.63% ± 0.03% |
| Cancel lifetime median (s) | 0.234 | 0.093 ± 0.001 | 0.090 ± 0.001 | 0.025 ± 0.001 | 0.295 ± 0.035 | 0.004 ± 0.002 |

- Run time per simulated hour (3,600 recorded seconds plus the 300 s warm-up, wall time of sim.exe including writing its three output files). Each version rebuilt from its commit with g++ -std=c++17 -O2 -Wall and run with a parameter file restricted to the keys it reads (values identical to data/calib/MSFT.params); seeds 1-5, 3 rounds, all four versions interleaved in one session:

| Version | Orders in the seed-1 run (incl. warm-up) | Mean of 15 runs | Median of 5 (seeds 1-5), range |
|---|---|---|---|
| v1 | 78,216 | 0.482 s | 0.505 s (0.497-0.520) |
| v3 | 122,143 | 0.871 s | 0.904 s (0.827-0.930) |
| v4 | 74,294 | 0.532 s | 0.569 s (0.537-0.586) |
| v5 | 114,696 | 0.744 s | 0.797 s (0.650-0.850) |

- Run time follows the number of orders: v3 and v5 send about 50% more orders than v1 and v4 (more time in a wide spread, where new orders arrive at 336 per second). v5 also examines every resting order at each mid-price move: 184 per move on average over seeds 1-5, about 200,000 per simulated hour. An earlier same-session comparison gave v4 0.513 s and v5 0.725 s (mean of 15).
- Capacity: v5 runs needed 89,462-137,823 orders (seeds 1-20, incl. warm-up) against 78,135 expected from the real average rate; the safety factor is 2.5 (capacity 196,339). v4 needed 67,306-78,219.

## Market simulator v6-v7 (Dec 6)
- Versions: v6 57cedc4 (sliced parent orders), v7 0ae3ccc (first-piece size by queue, re-placement of pulled orders; a negative result). v6 is the main version: data/calib/MSFT.params is v6. Parameter files: data/calib/MSFT_v4.params, MSFT_v5.params, MSFT_v6.params, MSFT_v7.params, tracked copies tests/sim_MSFT_v4..v7.params. MSFT.params and MSFT_v7.params are written by calibrate.py (MSFT.params is byte-identical to MSFT_v6.params).
- Validation: python validate.py MSFT 20 --params data/calib/MSFT_vN.params (seeds 1-20, as for v1-v5); python adverse.py MSFT --sim v5=data/calib/MSFT_v5.params --sim v6=data/calib/MSFT_v6.params --sim v7=data/calib/MSFT_v7.params. Tables in data/sim/validation_MSFT_v5..v7.txt and data/sim/adverse_MSFT.txt.
- Code paths: files without the v6 or v7 lines give byte-identical output. Checked against the previous binary for v4, v5 (and v6 for the v7 change), seeds 1 and 7, 3,600 s, without and with both sim_check market maker settings: 18 of 18 runs identical in every output file and stderr, for each change.
- Bursts (real MSFT, after the 60 s warm-up), gap threshold 50 / 100 / 200 ms: bursts 1,021 / 980 / 915; starts per second 0.288 / 0.277 / 0.258; mean length 1.98 / 2.07 / 2.21; single-piece bursts 63.5% / 61.4% / 57.5%; gap within a burst median 0.65 / 0.71 / 0.82 ms, p90 13.9 / 22.1 / 46.3 ms. 100 ms is used. First pieces mean 1,192 shares (median 400), later pieces 702 (median 250), KS distance 0.147. Implied aggressive orders per second 0.5720 = measured 0.5720 (the .params aggressive_rate, 0.605, also counts the first minute).
- v7 measurements (real MSFT): first-piece mean size by queue bucket 347 / 704 / 1,282 / 1,674 / 1,844 shares (0-999 / 1,000-1,999 / 2,000-3,999 / 4,000-7,999 / 8,000+). Re-placement after full cancels 0-2 ticks behind the best (22,160 within 1 s after a price move, 26,847 others), excess over the random-moment baseline: 0-1 ms 43.2% / 56.5%, 1-10 ms 7.4% / 6.2%, 10-100 ms 4.9% / 1.2%, 100 ms-1 s 0 / 0 (clipped); in total 55.5% / 63.9%; 73% / 88% of re-placed orders join the best. Implied real re-placements about 29,950 per hour; v7 added 50,050 per hour on top of the measured new-order stream (mean of 20 seeds, 13.9 per second, 51% of all orders it sent), which counted them twice.
- Acceptance rule: parts 1-2 as above; part 3 (fixed before v6): 1-second move against resting orders 0.59-1.34 ticks; part 4 (fixed before v7): price moves per hour 236-944, set around 472, the real count in the 3,540 s after the warm-up (480 per hour). v5: yes, yes, no (0.344), borderline (952 per hour, 936 in 3,540 s). v6: yes (98.47%), yes (0.809), yes (0.651), yes (245): passes all four, parts 2-4 narrowly. v7: yes (99.99%), no (0.051), no (0.034), no (1.6).

| Statistic | Real | v5 | v6 | v7 |
|---|---|---|---|---|
| Spread 1 tick (time share) | 98.02% | 95.48% ± 0.22% | 98.47% ± 0.14% | 99.99% ± 0.00% |
| Spread 2 ticks | 1.98% | 3.84% ± 0.18% | 0.99% ± 0.08% | 0.01% ± 0.00% |
| Spread 3+ ticks | 0.01% | 0.68% ± 0.04% | 0.54% ± 0.06% | 0.00% ± 0.00% |
| Spread mean (ticks) | 1.020 | 1.053 ± 0.003 | 1.028 ± 0.003 | 1.000 ± 0.000 |
| Mid change std 1 s (ticks) | 0.387 | 0.364 ± 0.010 | 0.294 ± 0.018 | 0.016 ± 0.004 |
| Mid change std 10 s (ticks) | 1.266 | 0.961 ± 0.028 | 0.809 ± 0.060 | 0.051 ± 0.011 |
| Mid unchanged over 1 s | 89.46% | 87.28% ± 0.59% | 95.96% ± 0.34% | 99.96% ± 0.01% |
| Mid unchanged over 10 s | 49.11% | 67.64% ± 1.38% | 86.95% ± 0.88% | 99.70% ± 0.08% |
| Best bid orders median / p90 | 17 / 28 | 11.40 / 27.35 | 20.20 / 33.65 | 91.60 / 117 |
| Best ask orders median / p90 | 15 / 28 | 11.65 / 27.25 | 20.35 / 33.10 | 92.40 / 117 |
| Best bid qty median / p90 | 7,300 / 16,166 | 5,812 / 14,319 | 9,876 / 18,271 | 45,157 / 60,316 |
| Best ask qty median / p90 | 6,683 / 13,618 | 5,880 / 14,526 | 9,849 / 17,732 | 45,955 / 61,288 |
| Queue at traded price median / p90 | 6 / 17 | 4.20 / 15.75 | 9.70 / 26.05 | 83.70 / 112 |
| Gaps opened by execution: price keeps move | 78.81% | 77.58% ± 0.39% | 80.47% ± 0.78% | 78.21% ± 8.31% |
| Gaps opened by cancel: price keeps move | 62.34% | 76.73% ± 0.38% | 75.00% ± 0.84% | 58.33% ± 20.97% |
| Mid std ratio 10 s / 1 s | 3.270 | 2.637 ± 0.023 | 2.719 ± 0.054 | 3.175 ± 0.017 |
| Price moves per hour (1-tick spread) | 480 | 952 ± 47 | 245 ± 21 | 1.6 ± 0.5 |
| Price moves that reverse the previous move | 46.28% | 77.21% ± 0.27% | 73.51% ± 0.57% | 64.38% ± 11.36% |
| After a move: qty at new best, advancing side | 700 | 290 ± 7 | 305 ± 11 | 767 ± 215 |
| After a move: qty at opposite best | 5,900 | 2,090 ± 29 | 2,218 ± 82 | 8,305 ± 1,287 |
| Mid move vs resting, 0 s (ticks) | 0.218 ± 0.018 | 0.245 ± 0.009 | 0.421 ± 0.042 | 0.017 ± 0.005 |
| Mid move vs resting, 1 s | 0.888 ± 0.065 | 0.344 ± 0.012 | 0.651 ± 0.057 | 0.034 ± 0.009 |
| Mid move vs resting, 10 s | 0.797 ± 0.070 | 0.415 ± 0.017 | 0.630 ± 0.066 | 0.044 ± 0.011 |
| Mid move vs resting, 60 s | 0.789 ± 0.426 | 0.450 ± 0.024 | 0.649 ± 0.070 | 0.051 ± 0.013 |
| Next aggressive order same side: 0-1 / 1-10 / 10-100 ms | 93.6% / 91.8% / 79.3% | 69% (4 pairs) / 64.2% / 63.6% | 99.9% / 99.3% / 92.1% | 100.0% / 99.8% / 96.9% |
| Next aggressive order same side: 100 ms-1 s / > 1 s / all | 74.6% / 62.0% / 80.3% | 60.0% / 55.9% / 59.2% | 54.5% / 52.5% / 77.0% | 52.4% / 49.1% / 75.1% |
| Bursts (< 100 ms): mean length / longest | 2.07 / 25 | 1.10 / 4.4 | 2.08 / 22.2 | 2.05 / 20.2 |
| New limit orders per s | 19.429 | 27.315 ± 0.700 | 17.750 ± 0.472 | 26.662 ± 0.045 |
| Cancels per s | 17.888 | 26.046 ± 0.673 | 16.872 ± 0.436 | 25.995 ± 0.052 |
| Executions per s | 1.822 | 1.970 ± 0.050 | 1.283 ± 0.052 | 0.888 ± 0.016 |
| Aggressor size median / mean | 300 / 912 | 290 / 759 | 304 / 944 | 291 / 1,277 |
| Placement: join best | 65.18% | 72.35% ± 0.47% | 62.91% ± 0.69% | 71.43% ± 0.04% |
| Placement: improve best | 0.91% | 1.45% ± 0.03% | 0.74% ± 0.05% | 0.00% ± 0.00% |
| Fate: executed | 7.42% | 4.63% ± 0.03% | 4.80% ± 0.10% | 2.35% ± 0.05% |
| Cancel lifetime median (s) | 0.234 | 0.004 ± 0.002 | 0.438 ± 0.072 | 1.254 ± 0.017 |

- Run time, single runs, seed 1, 3,600 s plus warm-up (not interleaved, not comparable with the table above): v6 0.53 s (70,359 orders), v7 0.93 s (105,447 orders, 54,370 of them re-placements).
- Correctness: sim_check.py, eight runs (v4-v7, each without and with the market maker), all passed; v6 without the market maker: 32,509 commands, 1,114 trades identical in ob and brute; v7: 46,983 commands, 862 trades.
- Correctness: sim_check.py (seed 1, 600 s, tests/sim_MSFT.params): 34,982 commands, 1,351 trades identical in ob and brute.

## Market simulator v8 (Dec 6)
- Version: v8 (an order replace is one order moving), not committed; the v6-v7 code paths are unchanged. v6 stays the main version: data/calib/MSFT.params is v6, unchanged (byte-compared with a copy taken before v8). Parameter files: data/calib/MSFT_v8.params (also AAPL_v8.params, SPY_v8.params), written by calibrate.py; tracked copy tests/sim_MSFT_v8.params. The simulator is frozen: v6 main, v8 the robustness market for the market-maker experiments.
- Replace pairs: a full delete followed by a new order on the same side with the same size within the pairing window, matched first in, first out per side and size. Window rule fixed before any v8 simulation: v7's windows from the first onward while the random-moment baseline is at most 10% of the matches in both groups of cancels. Windows: MSFT 10 ms, AAPL 10 ms, SPY 1 ms.
- Flow budget (whole hour), raw new orders = genuine + moves, raw full deletes = final cancels + moves; adds up exactly on all three stocks. MSFT: 69,946 = 35,932 + 34,014 (19.429/s = 9.981 + 9.448); 63,528 = 29,514 + 34,014 (17.647/s = 8.198 + 9.448). AAPL: 44,256 = 25,658 + 18,598; 41,004 = 22,406 + 18,598. SPY: 572,992 = 229,534 + 343,458; 545,157 = 201,699 + 343,458. Pairs as a share of raw new orders / full deletes: MSFT 48.6% / 53.5%, AAPL 42.0% / 45.4%, SPY 59.9% / 63.0%.
- MSFT pairs: delay median 0.1 ms, p90 1.7 ms (same timestamp 18.2%, 0-10 us 5.9%, 10-100 us 37.7%, 0.1-1 ms 24.4%, 1-10 ms 13.7%); same price 47.8%; new place join 64.0%, 1-2 behind 12.5%, 3-5 behind 8.2%, 6-20 behind 13.5%; 9,414 of 35,955 orders move at least once, 4,788 more than once (50.9%), longest chain 173 moves; 66.5% of the raw new orders during a 2+ tick spread are moves.
- MSFT recalibration, v6 (all messages) vs v8 (cleaned stream): new orders 19.429 vs 9.981 per s (1-tick spread 12.764 vs 7.644; 2+ ticks 336.47 vs 112.65); wide spread, share on the emptied side 9.0% vs 11.7%; new size mean 500 vs 538; time to cancel median 233.9 ms (order life) vs 1.7 s (segment); time to move median 0.4 ms; segments ending in move / final cancel / execution 33,991 / 29,484 / 5,192. Extra reaction within 1 s after a mid move (v6 extra cancel vs v8 extra move / extra final cancel): toward, at the best 36.6% vs 11.1% / 28.6%; away, at the best 25.5% vs 6.5% / 21.1%; away, 1-2 behind 25.4% vs 11.8% / 15.4%.
- Disclosed change after one trial run: the first v8 code merged segment cells until each had at least 100 moves and 100 final cancels. One trial (seed 1, 3,600 s) gave 941 price moves per hour, 94% reversals and 93.96% of the time at a 1-tick spread: the 396 wide-spread improve segments had been merged into the 20,939 join segments (P(move) 79.6%, median 0.1 ms). Replaced by the v4-v6 lifetime-cell rule (at least 100 segments in total), which keeps the improve cell (P(move) 21.5%, time to cancel median 774 ms). No other run before the validation.
- Same-price priority fix: OrderBook::modify keeps the queue place when the price is unchanged and the size does not grow; a Nasdaq replace loses it. A same-price move is now written as MODIFY to size + 1 (to the back of the level) and MODIFY back to the size (keeps that place). In seed 1 (3,600 s) 24,509 of 42,138 moves kept their price (58%; real 47.8%). v4-v7: 88 output files (orders, trades, messages, market maker files and stderr; seeds 1 and 2, 900 s, without and with a market maker) byte-identical to the binary before the fix.
- Validation: python validate.py MSFT 20 --params data/calib/MSFT_v8.params (seeds 1-20, 3,600 s); python adverse.py MSFT --sim v5=data/calib/MSFT_v5.params --sim v6=data/calib/MSFT_v6.params --sim v8=data/calib/MSFT_v8.params. "v8 before the priority fix" is the same run with the binary before the fix. validate.py gained the rows "Price moves per hour opened by ..." and "Best-quote changes per hour: ..." (real and v6 measured with the same code).
- Acceptance (fixed before the v8 run): (1) spread at 1 tick at least 90%; (2) 10 s mid std within a factor of 2 of real; (3) 1 s move against resting orders 0.59-1.34 ticks; (4) price moves per hour 240-960. Decision rule: v8 becomes the main version only if it passes all four and is closer to real than v6 on at least two of: share of moves that reverse, price moves per hour, 1 s move. v8: yes (98.56%), yes (0.848), no (0.566), yes (303). Closer than v6 on reversals (68.72% vs 73.51%) and moves per hour (303 vs 245), not on the 1 s move (0.566 vs 0.651). Fails part 3, so v6 stays the main version. Before the fix: yes (98.69%), yes (0.815), no (0.523), yes (275): the same verdict.

| Statistic | Real | v6 | v8 before the priority fix | v8 |
|---|---|---|---|---|
| Spread 1 tick (time share) | 98.02% | 98.47% ± 0.14% | 98.69% ± 0.07% | 98.56% ± 0.07% |
| Spread 2 ticks | 1.98% | 0.99% ± 0.08% | 1.03% ± 0.05% | 1.12% ± 0.05% |
| Spread 3+ ticks | 0.01% | 0.54% ± 0.06% | 0.28% ± 0.02% | 0.32% ± 0.03% |
| Spread mean (ticks) | 1.020 | 1.028 ± 0.003 | 1.018 ± 0.001 | 1.020 ± 0.001 |
| Mid change std 1 s (ticks) | 0.387 | 0.294 ± 0.018 | 0.274 ± 0.008 | 0.295 ± 0.009 |
| Mid change std 10 s (ticks) | 1.266 | 0.809 ± 0.060 | 0.815 ± 0.032 | 0.848 ± 0.026 |
| Mid unchanged over 1 s | 89.46% | 95.96% ± 0.34% | 94.66% ± 0.25% | 94.27% ± 0.22% |
| Mid unchanged over 10 s | 49.11% | 86.95% ± 0.88% | 78.45% ± 0.88% | 77.15% ± 0.79% |
| Best bid orders median | 17.000 | 20.200 ± 0.516 | 15.300 ± 0.448 | 14.350 ± 0.372 |
| Best ask orders median | 15.000 | 20.350 ± 0.483 | 15.350 ± 0.418 | 14.300 ± 0.436 |
| Best bid qty median | 7,300 | 9,876 ± 302 | 8,090 ± 269 | 7,716 ± 191 |
| Best ask qty median | 6,683 | 9,849 ± 265 | 8,188 ± 217 | 7,728 ± 211 |
| Queue at traded price median | 6.000 | 9.700 ± 0.459 | 7.250 ± 0.204 | 7.050 ± 0.185 |
| Gaps opened by execution: price keeps move | 78.81% | 80.47% ± 0.78% | 82.30% ± 0.56% | 81.97% ± 0.60% |
| Gaps opened by cancel: price keeps move | 62.34% | 75.00% ± 0.84% | 79.72% ± 0.78% | 77.41% ± 0.89% |
| Mid std ratio 10 s / 1 s | 3.270 | 2.719 ± 0.054 | 2.957 ± 0.052 | 2.881 ± 0.039 |
| Price moves per hour (1-tick spread) | 480 | 245 ± 20.860 | 275 ± 12.520 | 303 ± 13.386 |
| Price moves that reverse the previous move | 46.28% | 73.51% ± 0.57% | 68.09% ± 0.53% | 68.72% ± 0.69% |
| After a move: qty at new best, advancing side | 700 | 305 ± 11.422 | 322 ± 9.127 | 307 ± 8.040 |
| After a move: qty at opposite best | 5,900 | 2,218 ± 82.158 | 3,344 ± 63.422 | 3,251 ± 82.829 |
| Price moves per hour opened by an execution | 431 | 109 ± 8.856 | 159 ± 6.970 | 174 ± 6.627 |
| Price moves per hour opened by a cancel or move | 48.814 | 136 ± 12.548 | 116 ± 6.149 | 129 ± 7.242 |
| Best-quote changes per hour: emptied by execution | 551 | 248 ± 23.597 | 258 ± 12.785 | 283 ± 12.167 |
| Best-quote changes per hour: emptied by cancel or move | 80.339 | 236 ± 21.277 | 176 ± 9.762 | 201 ± 11.358 |
| Best-quote changes per hour: improved by new order | 632 | 491 ± 44.763 | 436 ± 21.658 | 487 ± 23.343 |
| Mid move vs resting, all, 0 s (ticks) | 0.218 | 0.421 ± 0.042 | 0.270 ± 0.018 | 0.275 ± 0.013 |
| Mid move vs resting, all, 1 s (ticks) | 0.888 | 0.651 ± 0.057 | 0.523 ± 0.027 | 0.566 ± 0.026 |
| Mid move vs resting, all, 10 s (ticks) | 0.797 | 0.630 ± 0.066 | 0.594 ± 0.034 | 0.595 ± 0.031 |
| Mid move vs resting, all, 60 s (ticks) | 0.789 | 0.649 ± 0.070 | 0.609 ± 0.055 | 0.581 ± 0.034 |
| New limit orders per s | 19.429 | 17.750 ± 0.472 | 18.008 ± 0.298 | 18.581 ± 0.271 |
| Cancels per s | 17.888 | 16.872 ± 0.436 | 17.024 ± 0.275 | 17.551 ± 0.252 |
| Executions per s | 1.822 | 1.283 ± 0.052 | 1.456 ± 0.043 | 1.524 ± 0.032 |
| Aggressor size median | 300 | 304 ± 2.113 | 301 ± 0.650 | 301 ± 1.249 |
| Aggressor size mean | 912 | 944 ± 11.012 | 968 ± 10.987 | 967 ± 7.894 |
| Placement: join best | 65.18% | 62.91% ± 0.69% | 63.18% ± 0.47% | 63.96% ± 0.37% |
| Placement: improve best | 0.91% | 0.74% ± 0.05% | 0.67% ± 0.02% | 0.72% ± 0.02% |
| Fate: executed | 7.42% | 4.80% ± 0.10% | 5.33% ± 0.10% | 5.42% ± 0.06% |
| Cancel lifetime median (s) | 0.234 | 0.438 ± 0.072 | 0.254 ± 0.048 | 0.189 ± 0.026 |
| Mid move 0 s to 1 s after an execution (adverse.py) | 0.670 ± 0.065 | 0.230 ± 0.022 | 0.254 ± 0.013 | 0.291 ± 0.021 |
| ... after executions no same-side aggressive order follows within 1 s | 0.294 ± 0.038 | 0.024 ± 0.016 | 0.051 ± 0.011 | 0.063 ± 0.013 |
| Next aggressive order same side: all / 100 ms-1 s | 80.3% / 74.6% | 77.0% / 54.5% | 77.7% / 56.7% | 78.0% / 56.5% |
| Bursts (< 100 ms): mean length / longest | 2.07 / 25 | 2.08 / 22.2 | 2.09 / 22.2 | 2.12 / 23.2 |

- Run time, seed 1, 3,600 s plus warm-up, median of 5 (not interleaved with earlier entries): v6 0.46 s, v8 0.52 s (39,806 orders).
- Correctness: sim_check.py, ten runs (v4-v8, each without and with the market maker), all passed; v8 without the market maker: 28,253 commands, 1,436 trades identical in ob and brute; with the market maker (patient): 27,327 commands, 1,496 trades, 45 fills matching the trades file.

## Fees and rebates, and the informed-flow stress test (Dec 6)
- Version: sim.cpp gains `rebate=` and `take_fee=` (dollars per share, at most 4 decimals, default 0) for the market maker, and `informed=` and `sigma=` for the informed-flow stress test (off by default; not part of the validated simulator). v6 stays main and v8 the robustness market, both frozen. Money is counted in integer units of $0.0001 (tick = 100 units, half-tick = 50). With fees on, cash includes rebates and fees, so cash + inventory x mid = net profit exactly; the pnl file gains gross_profit, rebates and fees columns, and stderr reports gross trading profit (= spread earned + inventory profit), rebates, fees and net profit.
- Byte-identity: with rebate, take_fee and informed left out or zero (rebate=0 take_fee=0.0000 informed=0 sigma=0.4004), every output (orders, trades, messages, the three market-maker files, stderr) of v4-v8, seeds 1 and 2, 3,600 s, without the market maker and with eager (offset 0, size 100, skew 0.5, limit 1000) and patient (skew 0.2, limit 300, tol 1, latency 50) settings: 60 of 60 combinations byte-identical to the binary before the change. Build with -O2 -Wall: no warnings.
- Correctness: sim_check.py, twelve runs (v4-v8 without and with the market maker; v6 patient with rebate=0.0029 take_fee=0.0030; v6 eager with the fees and the informed layer). All passed. v6 patient with fees: 33,383 commands, 1,298 trades identical in ob and brute, 50 fills (1 as taker, 83 shares), net 28.3929 = gross 16.140 + rebates 12.5019 - fees 0.2490. sim_check also checks that zero fees and informed=0 give byte-identical output in every market-maker run without fees, and that mm=0 with fees and informed=0 matches no arguments. Negative test: a fee of 0.2480 written into the last pnl row, and an assumed rebate of 0.0028, both fail the check.
- Fee levels (Nasdaq Rule 7018, Exhibit 5 of SR-NASDAQ-2012-047, -053 and -103, read with pdftotext): $0.0030 per share executed to take liquidity in all three. Credits for displayed liquidity: $0.00295 (above 0.90% of consolidated volume), $0.0029 (above 0.45%), $0.0027 (more than 25 million shares a day), $0.0025 (several lower tiers), $0.0020 (other members).
- sigma: real MSFT 10-second mid std 1.2663 ticks / sqrt(10) = 0.4004 ticks per square root second (calibrate.py's definition, after its 60 s warm-up).
- First calibration (replaced): target adverse.py's unexplained drift (0-1 s move against the resting order after executions that no same-side aggressive order follows within 1 s), real 0.294 +- 0.038; rule: smallest f reaching 0.294 on the grid 0-1.0, 10 seeds (1-10), 3,600 s each, 220 runs, about 6 minutes on 16 cores. A one-seed trial ran first to test the script. No f reached the target: 1x would have been f = 1.0 on both markets, and 2x = min(2f, 1) = 1.0 too. The target excludes the layer's only channel (the side of aggressive orders) by construction, so it was replaced by the upper bound below. Mean +- s.e. over 10 seeds:

| f | v6 drift | v6 10 s std | v6 moves per hour | v6 reversals | v6 1 s move | v8 drift | v8 10 s std | v8 moves per hour | v8 reversals | v8 1 s move |
|---|---|---|---|---|---|---|---|---|---|---|
| 0.0 | 0.026 ± 0.017 | 0.710 ± 0.064 | 223 ± 32 | 73.72% ± 0.61% | 0.544 ± 0.060 | 0.035 ± 0.020 | 0.841 ± 0.046 | 307 ± 23 | 68.54% ± 1.03% | 0.558 ± 0.048 |
| 0.1 | -0.006 ± 0.027 | 0.792 ± 0.056 | 274 ± 24 | 72.81% ± 0.70% | 0.592 ± 0.040 | 0.076 ± 0.034 | 0.840 ± 0.057 | 282 ± 23 | 66.52% ± 1.14% | 0.569 ± 0.060 |
| 0.2 | -0.005 ± 0.022 | 0.768 ± 0.055 | 266 ± 18 | 71.30% ± 1.13% | 0.611 ± 0.063 | 0.069 ± 0.027 | 0.820 ± 0.040 | 268 ± 17 | 67.00% ± 0.99% | 0.553 ± 0.032 |
| 0.3 | 0.025 ± 0.014 | 0.704 ± 0.051 | 207 ± 21 | 69.76% ± 1.17% | 0.502 ± 0.042 | 0.084 ± 0.015 | 0.920 ± 0.037 | 283 ± 14 | 65.62% ± 1.18% | 0.637 ± 0.030 |
| 0.4 | 0.029 ± 0.027 | 0.861 ± 0.058 | 254 ± 19 | 69.68% ± 0.79% | 0.618 ± 0.042 | 0.050 ± 0.021 | 0.800 ± 0.037 | 284 ± 22 | 65.48% ± 1.29% | 0.498 ± 0.023 |
| 0.5 | 0.009 ± 0.030 | 0.924 ± 0.075 | 220 ± 19 | 72.41% ± 1.00% | 0.619 ± 0.051 | 0.093 ± 0.014 | 0.917 ± 0.053 | 300 ± 19 | 64.59% ± 0.90% | 0.618 ± 0.059 |
| 0.6 | 0.021 ± 0.025 | 0.801 ± 0.048 | 256 ± 23 | 69.52% ± 0.56% | 0.611 ± 0.054 | 0.096 ± 0.024 | 0.862 ± 0.035 | 271 ± 15 | 63.13% ± 0.79% | 0.596 ± 0.062 |
| 0.7 | 0.027 ± 0.049 | 0.929 ± 0.047 | 290 ± 27 | 71.11% ± 0.66% | 0.787 ± 0.049 | 0.086 ± 0.033 | 0.875 ± 0.040 | 281 ± 22 | 63.33% ± 0.88% | 0.597 ± 0.034 |
| 0.8 | 0.001 ± 0.030 | 0.921 ± 0.076 | 287 ± 30 | 67.73% ± 0.98% | 0.746 ± 0.080 | 0.078 ± 0.023 | 0.924 ± 0.034 | 288 ± 19 | 64.03% ± 1.29% | 0.617 ± 0.027 |
| 0.9 | 0.037 ± 0.022 | 0.916 ± 0.042 | 291 ± 17 | 67.88% ± 0.79% | 0.698 ± 0.046 | 0.110 ± 0.019 | 0.913 ± 0.046 | 279 ± 18 | 61.04% ± 1.09% | 0.557 ± 0.023 |
| 1.0 | 0.063 ± 0.013 | 1.023 ± 0.084 | 271 ± 26 | 67.62% ± 0.56% | 0.874 ± 0.105 | 0.127 ± 0.031 | 0.876 ± 0.025 | 301 ± 17 | 63.83% ± 1.21% | 0.630 ± 0.030 |
| Real | 0.294 | 1.266 | 480 | 46.28% | 0.888 | 0.294 | 1.266 | 480 | 46.28% | 0.888 |

- Upper bound (rule fixed before it was run): f_max is the largest f on the grid 0-1.0 such that on both v6 and v8 (seeds 1-20, 3,600 s each, means across seeds): (a) spread at 1 tick at least 90%; (b) 10 s mid std at most 2 x real = 2.533; (c) 60 s move against resting orders at most 1.65 ticks (real 0.789 + 2 x 0.426, its jackknife s.e. over 300 s blocks from adverse.py). Levels: 0, f_max / 2 (rounded to the grid, halves up), f_max. python informed.py --seeds 20: 440 runs, about 12 minutes on 16 cores; the simulator's files are deleted after each run is measured; full tables in data/sim/informed_MSFT.txt. Mean +- s.e. over 20 seeds (drift for reference, not part of the rule):

| f | v6 spread at 1 tick | v6 10 s std | v6 60 s move | v6 drift | v8 spread at 1 tick | v8 10 s std | v8 60 s move | v8 drift | Passes on both |
|---|---|---|---|---|---|---|---|---|---|
| 0.0 | 98.47% ± 0.14% | 0.809 ± 0.060 | 0.649 ± 0.070 | 0.024 ± 0.016 | 98.56% ± 0.07% | 0.848 ± 0.026 | 0.581 ± 0.034 | 0.063 ± 0.013 | yes |
| 0.1 | 98.28% ± 0.12% | 0.844 ± 0.054 | 0.694 ± 0.076 | 0.026 ± 0.019 | 98.70% ± 0.08% | 0.810 ± 0.038 | 0.627 ± 0.054 | 0.085 ± 0.021 | yes |
| 0.2 | 98.43% ± 0.10% | 0.806 ± 0.048 | 0.716 ± 0.070 | 0.014 ± 0.013 | 98.70% ± 0.06% | 0.828 ± 0.048 | 0.759 ± 0.074 | 0.055 ± 0.015 | yes |
| 0.3 | 98.63% ± 0.09% | 0.769 ± 0.038 | 0.844 ± 0.067 | 0.039 ± 0.013 | 98.67% ± 0.07% | 0.864 ± 0.030 | 0.902 ± 0.057 | 0.062 ± 0.015 | yes |
| 0.4 | 98.33% ± 0.10% | 0.870 ± 0.043 | 0.939 ± 0.057 | 0.007 ± 0.023 | 98.58% ± 0.07% | 0.874 ± 0.040 | 0.914 ± 0.071 | 0.070 ± 0.016 | yes |
| 0.5 | 98.54% ± 0.10% | 0.877 ± 0.049 | 1.233 ± 0.089 | 0.008 ± 0.019 | 98.53% ± 0.08% | 0.899 ± 0.031 | 1.191 ± 0.063 | 0.081 ± 0.012 | yes |
| 0.6 | 98.40% ± 0.11% | 0.859 ± 0.040 | 1.218 ± 0.083 | 0.038 ± 0.017 | 98.68% ± 0.06% | 0.883 ± 0.028 | 1.265 ± 0.070 | 0.066 ± 0.017 | yes |
| 0.7 | 98.29% ± 0.14% | 0.895 ± 0.046 | 1.286 ± 0.082 | 0.047 ± 0.030 | 98.63% ± 0.07% | 0.875 ± 0.027 | 1.345 ± 0.051 | 0.089 ± 0.019 | yes |
| 0.8 | 98.15% ± 0.14% | 0.951 ± 0.053 | 1.516 ± 0.112 | 0.021 ± 0.021 | 98.65% ± 0.08% | 0.898 ± 0.035 | 1.336 ± 0.077 | 0.063 ± 0.014 | yes |
| 0.9 | 98.13% ± 0.10% | 0.963 ± 0.055 | 1.698 ± 0.127 | 0.015 ± 0.030 | 98.66% ± 0.06% | 0.911 ± 0.030 | 1.627 ± 0.080 | 0.097 ± 0.013 | no: v6 (c) |
| 1.0 | 98.18% ± 0.16% | 1.042 ± 0.061 | 1.958 ± 0.114 | 0.100 ± 0.019 | 98.51% ± 0.08% | 0.895 ± 0.023 | 1.460 ± 0.055 | 0.097 ± 0.023 | no: v6 (c) |
| Real | 98.02% | 1.266 | 0.789 | 0.294 | 98.02% | 1.266 | 0.789 | 0.294 | |

- Result: f_max = 0.8 (f = 0 to 0.8 pass on both; only (c) on v6 binds; v8 passes at every f). Stress-test levels: 0, 0.4, 0.8. The f = 0 rows reproduce the 20-seed v6 and v8 validation tables exactly (same runs, layer off). At f_max: v6 10 s std 0.951 (f = 0: 0.809), reversals 68.36% (73.51%), 60 s move 1.516 (0.649); v8 10 s std 0.898 (0.848), reversals 63.56% (68.72%), 60 s move 1.336 (0.581); the unexplained drift is unchanged (v6 0.021, v8 0.063). The side-effect table for 0, 0.4 and 0.8 is in docs/simulator.md.
- Illustration, market maker (v6, seed 1, 3,600 s, mm=1 offset=0 size=100 skew=0.5 limit=1000 policy=eager, sigma=0.4004; fees = rebate=0.0029 take_fee=0.0030; one seed, so it shows the mechanics only). The eager market maker took no liquidity in any run, so fees paid are 0. First run, at the first calibration's levels (1x and 2x were both f = 1.0, so those rows are identical):

| Informed flow | Fees | Net profit | Gross trading profit | Rebates | Fills | Markout 1 s | Markout 10 s |
|---|---|---|---|---|---|---|---|
| f = 0 | none | 3.040 | 3.040 | 0 | 317 | 0.545 | 0.558 |
| f = 0 | 2012 Nasdaq | 89.6920 | 3.0400 | 86.6520 | 317 | 0.545 | 0.558 |
| 1x (f = 1.0) | none | -160.755 | -160.755 | 0 | 204 | 0.931 | 1.130 |
| 1x (f = 1.0) | 2012 Nasdaq | -104.4747 | -160.7550 | 56.2803 | 204 | 0.931 | 1.130 |
| 2x (f = 1.0) | none | -160.755 | -160.755 | 0 | 204 | 0.931 | 1.130 |
| 2x (f = 1.0) | 2012 Nasdaq | -104.4747 | -160.7550 | 56.2803 | 204 | 0.931 | 1.130 |

- Illustration rerun at the upper-bound levels (the version in docs/market-maker.md):

| Informed flow | Fees | Net profit | Gross trading profit | Rebates | Fills | Markout 1 s | Markout 10 s |
|---|---|---|---|---|---|---|---|
| f = 0 | none | 3.040 | 3.040 | 0 | 317 | 0.545 | 0.558 |
| f = 0 | 2012 Nasdaq | 89.6920 | 3.0400 | 86.6520 | 317 | 0.545 | 0.558 |
| f = 0.4 | none | 16.765 | 16.765 | 0 | 277 | 0.457 | 0.506 |
| f = 0.4 | 2012 Nasdaq | 93.2003 | 16.7650 | 76.4353 | 277 | 0.457 | 0.506 |
| f = 0.8 | none | -8.045 | -8.045 | 0 | 148 | 0.395 | 0.371 |
| f = 0.8 | 2012 Nasdaq | 31.8503 | -8.0450 | 39.8953 | 148 | 0.395 | 0.371 |

## Market-maker experiments (Dec 6)
- Script: mm_experiments.py (standard library only). 26 distinct market-maker settings from experiments A-G (duplicates run once) plus no market maker, on v6 (data\calib\MSFT.params) and v8 (data\calib\MSFT_v8.params), seeds 1-20, 3,600 s each: 1,080 runs.
- Time: 94.6 s for the runs on a 16-process pool (one run alone takes ~0.75 s), 1 min 35 s end to end. A second full run gave identical tables.
- Disk: 550 MB in data\mm\ after deleting each run's _message.csv and _orders.txt (about 5.7 of its 6.2 MB).
- Baseline (offset 0, size 100, skew 0.5, limit 1000, eager, latency 0, rebate $0.0020, take fee $0.0030), $ per hour, mean ± s.e. over 20 seeds: net 93.21 ± 4.34 (v6), 26.42 ± 13.88 (v8; seed 16 loses 220.85, the other 19 average 39.44); rebates 61.85 / 90.70; gross trading profit 31.37 / -64.27.
- Best setting and paired change in net profit from the baseline ($ per hour):

| Experiment | Best v6 | Best v8 | Agree? |
|---|---|---|---|
| A. Offset 0-3 | offset 0 (others -69 to -83) | offset 0 (offset 1 -3.39 ± 13.77) | yes |
| B. Eager vs patient tol 1-3 | eager (patient -45 to -54) | patient tol 1 (+31.51 ± 14.18) | no |
| C. Skew 0-2 | 0.25 (+13.68 ± 10.12, noise) | 0 (+72.40 ± 21.03, at the inventory limit) | partly: skew 1-2 hurts on both |
| D. Latency 0-200 ms | 0 ms (1 ms -18.38 ± 7.52) | 5 ms (+34.35 ± 16.08) | only that 200 ms hurts |
| E. Informed f 0-0.8 | f = 0 (f = 0.8 -117.99 ± 7.87) | f = 0 (f = 0.8 -112.04 ± 18.52) | yes |
| F. Rebate 0 / 0.0020 / 0.0029 | 0.0029 (+27.83 ± 1.02, accounting only) | 0.0029 (+40.81 ± 1.21) | yes |
| G. Offset x informed | f = 0.8: offset 3 (21.99 ± 3.21) | f = 0.8: offset 2 (9.24 ± 3.83) | yes: wider is better as f grows |

- Market impact of the baseline market maker (paired, same seeds): background trades per second -5.5% (v6) / -3.7% (v8), mid moves +5.8% / -4.5%; no change beyond 2 s.e.
- Results, tables and conclusions: docs/market-maker.md, "Results".

## Market-maker experiments, 60 seeds (Dec 7)
- Script: python mm_experiments.py --seeds 60. Same 26 market-maker settings plus no market maker, v6 and v8, seeds 1-60, 3,600 s each: 3,240 runs. The seed count was fixed before any new result was seen.
- Time: 262.1 s for the runs on a 16-process pool, 4 min 24 s end to end. This includes rebuilding the book from the 120 baseline runs' message files for the queue-position check, and the per-fill tables. An earlier 60-seed run without the per-fill table took 294.8 s (4 min 57 s); its numbers are identical. Seeds 1-20 reproduce the 20-seed entry exactly.
- Disk: 1.7 GB in data\mm\.
- New columns: median and 5th percentile of hourly net profit; spread earned and inventory profit; per-fill spread and markout for the policy and latency settings; a queue-position check whose rebuilt order counts match the simulator's orders ahead for 100% of 94,442 (v6) and 76,048 (v8) baseline orders.
- Baseline, $ per hour, mean ± s.e. (median, P5): net 91.29 ± 3.07 (89.55, 56.91) on v6, 39.09 ± 5.90 (50.63, -6.06) on v8; rebates 65.98 / 89.22; gross trading profit 25.30 / -50.12.
- Best setting and paired change in net profit from the baseline ($ per hour):

| Experiment | Best v6 | Best v8 | Agree? |
|---|---|---|---|
| A. Offset 0-3 | offset 0 (others -63 to -86) | offset 0 (others -15 to -40) | yes (v8 now significant) |
| B. Eager vs patient tol 1-3 | eager (patient -47 to -50) | patient tol 2 (+18.10 ± 7.29; tol 1 +15.89 ± 6.66) | no |
| C. Skew 0-2 | 0.25 (+9.81 ± 4.62, now significant) | 0 (+45.52 ± 13.12, at the inventory limit; 0.25 +30.06 ± 7.61) | yes: 0.25 beats 0.5, 1-2 hurt |
| D. Latency 0-200 ms | 0 ms (1 ms -14.92 ± 4.38) | 1 ms (+13.35 ± 7.36, within noise) | 50 ms and up hurts on both; 1-20 ms costs on v6 only |
| E. Informed f 0-0.8 | f = 0 (f = 0.8 -120.00 ± 5.34) | f = 0 (f = 0.8 -121.90 ± 8.20) | yes |
| F. Rebate 0 / 0.0020 / 0.0029 | 0.0029 (+29.69 ± 0.78, accounting only) | 0.0029 (+40.15 ± 0.80) | yes |
| G. Offset x informed | f = 0.8: offset 3 (15.14 ± 3.01) | f = 0.8: offset 2 (7.53 ± 1.77) | yes: wider is better as f grows |

- Verdicts changed from 20 seeds: v8 offsets 1-3 now significantly worse; v8 patient tol 2 now significantly better than eager; v6 skew 0.25 now significantly better than 0.5; v8 5 ms no longer significantly better (one v8 5 ms hour, seed 59, lost 684.65); v8 50 ms now significantly worse; at offset 3 the gain from f = 0.8 is now significant on both markets; the market maker now significantly adds trades on both markets (+5.8% / +4.0%). Full list in docs/market-maker.md, "Results".
- Results, tables and conclusions: docs/market-maker.md, "Results".

## Eager vs patient ablation (Dec 7)
- Change: four diagnostic switches in sim.cpp, each defaulting to the current behaviour: move_mode=modify|split, same_price=lose|keep, first_piece=queue|v6, move_react=on|off. Diagnostics for the market-maker analysis, not simulator versions.
- Byte-identity check against a binary built from the previous commit's sim.cpp: v4-v8, seeds 1 and 2, 3,600 s, without the market maker, with the baseline eager market maker (rebate 0.0020, take fee 0.0030) and with patient tol 1, skew 0.2, limit 300, latency 50 ms (rebate 0.0029, take fee 0.0030), plus the switches given at their defaults on v6-v8: 211 output files (_orders, _trades, _message, _mm_orders, _mm_fills, _mm_pnl, stderr). All identical, except the stderr notice when first_piece=v6 is given on v6, where it changes nothing.
- Script: python mm_ablation.py (standard library only). 7 variants (v8; v8 with each switch flipped alone; v6; v6 with first_piece=queue, i.e. v6 plus v8's five burst_size_first_queue lines) x eager, patient tol 1, patient tol 2 x seeds 1-60 = 1,260 runs; the 7 variants without the market maker, seeds 1-20 (140 runs, measured with calibrate.py); eager again, seeds 1-20, with the message file kept for a FIFO queue rebuild (140 runs).
- Time: 305.8 s for the runs on a 16-process pool (5 min 6 s end to end). Three full runs gave identical numbers; the last differs from the second only in how standard errors are formatted in the market-statistics table.
- Disk: 682 MB in data\mm\ablation\.
- The v8 and v6 rows reproduce the 60-seed experiments exactly (eager $39.09 / $91.29; per-fill, queue-joining fills -0.098 / +0.129 ticks). same_price=keep reproduces the "before the priority fix" market statistics in docs/simulator.md exactly (98.69%, 275 moves per hour, 68.09%, 15.3 orders at the best bid).
- Patient - eager, net profit, $ per hour, paired by seed (60 seeds), and the 60 s markout after a swept queue-joining eager fill (seeds 1-20):

| Variant | Tol 1 - eager | Tol 2 - eager | Change of tol 2 - eager | Eager queue-joining fills: spread - markout | Swept share | Markout 60 s after a swept fill | Price moves/h (no MM) | Reversals (no MM) |
|---|---|---|---|---|---|---|---|---|
| v8 | +15.89 ± 6.66 | +18.10 ± 7.29 | 0 | -0.098 ± 0.018 | 35.7% | 1.257 | 303 | 68.72% |
| v8, move_mode=split | -36.33 ± 6.55 | -37.77 ± 6.02 | -55.87 ± 10.36 | -0.025 ± 0.023 | 33.3% | 1.178 | 196 | 70.75% |
| v8, same_price=keep | +8.37 ± 6.83 | -2.59 ± 6.06 | -20.69 ± 9.39 | -0.071 ± 0.019 | 35.9% | 1.095 | 275 | 68.09% |
| v8, first_piece=v6 | +2.21 ± 4.55 | -6.46 ± 4.83 | -24.56 ± 9.33 | -0.004 ± 0.034 | 29.6% | 1.131 | 152 | 67.93% |
| v8, move_react=off | -30.90 ± 2.40 | -53.57 ± 2.46 | -71.67 ± 7.38 | +0.082 ± 0.009 | 30.9% | 0.735 | 208 | 84.95% |
| v6 | -50.36 ± 4.44 | -47.98 ± 4.78 | - | +0.129 ± 0.029 | 33.7% | 0.827 | 245 | 73.51% |
| v6, first_piece=queue | -33.30 ± 5.35 | -36.30 ± 5.76 | +11.68 ± 6.49 | +0.018 ± 0.016 | 39.1% | 0.938 | 411 | 73.77% |

- Queue rebuild: for every eager queue-joining fill the rebuilt FIFO queue had nothing left ahead (100.0% on every variant except same_price=keep, which is not rebuilt).
- Conclusion: no single part; the pulls after price moves matter most (price continuation after a swept level), then modelling a replace as a move; the queue-sized first piece and the same-price priority loss each contribute a little. Details: docs/market-maker.md, "Eager vs patient: what drives the difference".

## Competing market makers (Dec 7)
- Change: sim.cpp takes a second market maker, mm2=1 with the same settings prefixed mm2_ (mm2_offset, mm2_size, mm2_skew, mm2_limit, mm2_policy, mm2_tol, mm2_latency, mm2_rebate, mm2_take_fee). Each has its own quotes, inventory, cash, fees, files (_mm2_orders.csv, _mm2_fills.csv, _mm2_pnl.csv) and mm2: lines on stderr. Each leaves out only its own orders from its reference price. Both react to every background event, to their own taker fills and to trades between them; same-latency reactions to one event are ordered at random from a separate random stream.
- Byte-identity check against a binary built from the previous commit's sim.cpp: v4-v8, seeds 1 and 2, 3,600 s, without the market maker, eager without and with fees, patient tol 1 at 50 ms with high-tier fees, eager offset 1 at 5 ms, eager with informed f = 0.4, and mm2=0 with other mm2_ settings: 80 run pairs, 500 output files including stderr, all identical.
- sim_check.py: 16 runs (4 new with two market makers), all pass; trades between the two market makers in the eager-vs-patient runs: 21 (v6) and 20 (v8).
- Script: python mm_compete.py (standard library only). 18 settings x v6 and v8 x seeds 1-60, 3,600 s each: 2,160 runs, 998.0 s on a 16-process pool (16 min 38 s), including calibrate.py's market measures for 720 runs (about 8.5 s each) and a book rebuild for every run with a market maker. --reuse rebuilds the tables in 6.9 s.
- Disk: 945 MB in data\mm\compete\ after deleting each run's _message.csv, _orders.txt and _trades.txt.
- The one-market-maker runs reproduce the 60-seed experiments exactly (baseline $91.29 ± 3.07 on v6, $39.09 ± 5.90 on v8; latency 1 ms -14.92 ± 4.38 / +13.35 ± 7.36).
- Runaway hours: 14 of 1,440 two-market-maker runs have a mid range above 150 ticks (largest 1,177, v6 seed 46); none of the 480 one-market-maker runs (largest 123). Results are given over all seeds and without those seeds.
- Main results, $ per hour, mean ± s.e., without runaway seeds (paired):

| Comparison | v6 | v8 |
|---|---|---|
| Each of two identical - alone | -88.62 ± 7.15 | -44.16 ± 7.68 |
| Total of two identical - one alone | -85.73 ± 12.92 | -49.23 ± 13.95 |
| Faster - slower, 0 vs 1 ms | +15.55 ± 2.96 | +24.51 ± 2.07 |
| Faster - slower, 0 vs 5 ms | +21.37 ± 2.47 | +45.69 ± 3.63 |
| Faster - slower, 1 vs 5 ms | +14.94 ± 2.85 | +36.03 ± 4.14 |
| Equal latency, first - second | -0.69 ± 2.10 | +0.91 ± 1.61 |
| Eager - patient tol 2, head to head | +8.52 ± 3.94 | -4.28 ± 4.63 |
| Offset 0 - offset 1, head to head | +23.36 ± 3.51 | +18.46 ± 4.47 |
| Each of two identical - alone, f = 0.4 | -92.92 ± 13.20 | -40.49 ± 12.98 |

- Results, tables and conclusions: docs/market-maker.md, "Competing market makers".

## Skew modes; competition rerun in retreat mode (Dec 7)
- Change: sim.cpp takes skew_mode=improve|retreat (and mm2_skew_mode). improve (default) is the old rule, which moves both quotes against the inventory. retreat never lets inventory make a quote more aggressive: when long only the bid moves away (lower), when short only the ask moves away (higher), with the same shift and limit. stderr notes the mode only when it is retreat.
- Byte-identity check, v4-v8, seeds 1 and 2, 3,600 s, each setting without skew_mode and with skew_mode=improve (and mm2_skew_mode=improve) given: no market maker and one market maker in five settings against a binary built from the commit before two market makers were added; two market makers in four settings against a binary built from the previous commit. 190 run pairs, 1,540 output files including stderr, all identical.
- Book rebuild from the message file (latency 0, seed 1): retreat placed 0 of 977 (one market maker, v6) and 0 of 1,190 (two, v8) resting quotes better than the best of all other orders; improve placed 376 and 286.
- sim_check.py: 17 runs (new: two eager market makers with skew_mode=retreat at 0 and 1 ms with fees, v6), all pass; its byte-identity checks now also pass skew_mode=improve.
- Script: mm_compete.py --skew-mode retreat|improve (default retreat), outputs in data\mm\compete\<mode>\; 22 settings (the 18 competition settings plus the single-market-maker skew experiment, skew 0, 0.25, 1, 2) x v6 and v8 x seeds 1-60 = 2,640 runs per mode. Retreat: 1,161.6 s on a 16-process pool (19 min 22 s), 1.1 GB. Improve: the 18 competition settings reused from the previous run (moved to data\mm\compete\improve\), the 480 skew runs added in 69.0 s. All results over all 60 seeds, with no exclusions; this supersedes the "without runaway seeds" table of the previous entry.
- The improve-mode one-market-maker runs reproduce the 60-seed experiments exactly (baseline $91.29 ± 3.07 / $39.09 ± 5.90; skew 0.25 +$9.81 ± 4.62 / +$30.06 ± 7.61).
- Hours with a mid range above 150 ticks (600 hours per market and group):

| Market makers | improve v6 | improve v8 | retreat v6 | retreat v8 |
|---|---|---|---|---|
| One | 0 (largest 112) | 0 (largest 124) | 0 (largest 54) | 0 (largest 57) |
| Two | 10 (largest 1,177) | 4 (largest 956) | 1 (largest 232; a spread blowout, profitable for the market makers) | 0 (largest 143) |

- Main competition results, retreat mode, $ per hour, mean ± s.e. over 60 seeds (paired):

| Comparison | v6 | v8 |
|---|---|---|
| One alone, net | 71.62 ± 2.83 | 71.84 ± 2.87 |
| Each of two identical - alone | -34.12 ± 7.52 | -28.14 ± 4.81 |
| Total of two identical - one alone | +3.38 ± 14.02 | +15.57 ± 7.95 |
| Equal latency, first - second | +0.86 ± 1.03 | +0.11 ± 1.15 |
| Faster - slower, 0 vs 1 ms | +4.54 ± 1.17 | +8.08 ± 1.59 |
| Faster - slower, 0 vs 5 ms | +7.14 ± 2.00 | +15.03 ± 3.66 |
| Faster - slower, 1 vs 5 ms | +4.59 ± 1.25 | +10.69 ± 1.41 |
| Eager - patient tol 2, head to head | +12.60 ± 3.12 | +19.17 ± 3.82 |
| Offset 0 - offset 1, head to head | +58.03 ± 12.78 | +62.02 ± 3.15 |
| f = 0.4: each of two identical - alone | -5.49 ± 4.62 | -34.25 ± 4.98 |

- Single market maker, retreat - improve, paired, by skew (v6 / v8): 0.25: -29.50 ± 5.87 / +11.48 ± 5.35; 0.5: -19.67 ± 4.08 / +32.75 ± 6.40; 1: +4.73 ± 5.78 / +62.98 ± 5.47; 2: +55.29 ± 8.60 / +81.14 ± 6.18 (skew 0 identical by construction).
- Results, tables and conclusions: docs/market-maker.md, "Competing market makers".
