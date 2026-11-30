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