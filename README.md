# Limit Order Book Matching Engine (C++)
![CI](https://github.com/madhusudhanreddy-03/Order-book-engine/actions/workflows/ci.yml/badge.svg)

A single-threaded limit order book and matching engine written in C++17. It supports limit orders, market orders and cancels with price-time priority, and it is checked against an independently written brute-force engine on thousands of random inputs.

On my machine, with synthetic data: **about 5.3 million orders/sec (about 6.5 million operations/sec including cancels), with P99 latency of 0.3 µs** on a 1M-line workload. Cancelling an order from a 10,000-deep price level takes **0.2 µs (P50)**. Replacing the original linear search over the price level made those cancels about 88x faster (Finding 2).

## Features

- Limit orders: trade at the limit price or better; any leftover quantity rests in the book
- Market orders: trade at the best available prices; any leftover quantity is dropped
- Cancels by order id
- Price-time priority: best price first, and at the same price, the order that arrived first
- Partial fills, and orders that sweep through several price levels
- Prices stored as integer ticks (1 tick = 0.01), never as floating point
- Input validation: rejects bad sides, non-positive quantities, and negative, zero, malformed, sub-tick or out-of-range prices (valid range 0.01 to 10,000.00)

## Build and run

Requires g++ with C++17, CMake 3.16 or newer, and Python 3 (standard library only). The same steps work on Windows and Linux.

Build all four programs (`ob`, `brute`, `gen`, `gen_deep`) into `build\`. Every target compiles with `-std=c++17 -O2 -Wall` in every configuration (no `-O3`, no `NDEBUG`, so asserts stay on):

```powershell
cmake -S . -B build -G "MinGW Makefiles"   # on Linux, leave out -G "MinGW Makefiles"
cmake --build build
Get-Content tests\orders.txt | .\build\ob.exe
```

Run the tests:

```powershell
python run_tests.py         # fixed test files vs expected outputs
python stress.py            # 1000 random 300-line inputs vs brute-force engine
python stress.py 200 1000   # optional: [seeds] [lines]
```

Both scripts exit with 0 if everything passes and 1 otherwise. On Windows, use `py` if `python` is not found.

Without CMake, the engine builds with a single command:

```powershell
g++ -std=c++17 -O2 -Wall main.cpp -o ob
Get-Content tests\orders.txt | .\ob.exe
```

On Windows, the older PowerShell scripts compile with g++ directly and run the same tests:

```powershell
powershell -ExecutionPolicy Bypass -File .\run_tests.ps1
powershell -ExecutionPolicy Bypass -File .\stress.ps1
```

Run the benchmarks:

```powershell
g++ -std=c++17 -O2 -Wall gen.cpp -o gen
g++ -std=c++17 -O2 -Wall gen_deep.cpp -o gen_deep
cmd /c "gen.exe 1 1000000 > big.txt"       # normal workload, 1M lines
cmd /c "gen_deep.exe 1 > deep.txt"         # deep-book cancel workload
cmd /c "ob.exe < big.txt > out.txt"        # timings print to stderr
```

## Input and output format

One command per line:

```
BUY|SELL <quantity> <price>     limit order, e.g. BUY 60 101.00
BUY|SELL <quantity> MKT         market order, e.g. SELL 70 MKT
CANCEL <id>                     cancel a resting order, e.g. CANCEL 3
```

Every order line gets an id (1, 2, 3, ...) in the order it arrives, including rejected ones. Cancel lines do not get an id.

Output: messages for invalid input and failed cancels (in input order), then every trade, then the remaining book. Bids are printed from the highest price, asks from the lowest, and at the same price in arrival order.

Example input:

```
SELL 50 101.00
BUY 40 100.00
SELL 30 102.00
BUY 60 99.00
BUY 60 101.00
SELL 70 MKT
CANCEL 3
CANCEL 9
```

Output:

```
Cancel failed: #9 not found
TRADE buy #5 sell #1 50 @ 101.00
TRADE buy #5 sell #6 10 @ 101.00
TRADE buy #2 sell #6 40 @ 100.00
TRADE buy #4 sell #6 20 @ 99.00
BIDS:
#4 BUY 40 @ 99.00
ASKS:
```

Order #5 buys all 50 from #1 and rests with 10. The market sell #6 then sweeps three price levels: 10 @ 101.00, 40 @ 100.00 and 20 @ 99.00. `CANCEL 3` removes the last ask, and #9 never existed.

## Design

**Price levels: one array slot per price.** Prices are integer ticks in a bounded range (1 to 1,000,000), so each side of the book is a `vector<Level>` where the index *is* the price: the orders at 100.50 live in slot 10050. A `Level` is just two node indices, `{head, tail}` (8 bytes), into the order pool described below. Finding any price level is one step, O(1). The engine keeps `best_bid` (highest bid with orders) and `best_ask` (lowest ask with orders), plus a count of resting orders per side. When the best level empties, the best moves to the next non-empty level, skipping empty slots; if the count is 0, it is set to "none" without scanning. An earlier version used `std::map` (a sorted tree, O(log P) per lookup, with `greater<>` for bids); see Finding 4 for the measured difference.

**Orders: one preallocated node pool.** All resting orders live in one `vector<Node>`, where a `Node` is an `Order` plus `prev` and `next` indices (-1 means none). Each price level is a doubly linked list threaded through the pool by these indices: new orders are linked at the tail and trades take from the head, which gives time priority. Removing a node only rewires its neighbours, so no other node moves and every saved index stays valid while other orders at the same price are filled or cancelled. Freed slots form a stack linked through `next`, so a new order reuses the most recently freed slot. The pool is sized to the number of valid orders in the input before the timed loop, so no memory is allocated for orders while matching. This replaced a `std::list<Order>` per level, which allocated and freed a separate heap node for every order (Finding 6).

**Cancel lookup: an array indexed by order id.** The engine assigns ids itself (1, 2, 3, ...), so they are dense and can index an array directly: `loc[id]` holds the pool index of a resting order, or -1 if the order is not resting. A cancel checks that the id is in range, reads `loc[id]`, takes the side and price from the node, and unlinks the node from its level. `loc[id]` is set only when an order rests and is reset to -1 as soon as it leaves the book, so it never points to a freed slot. This replaced a `std::unordered_map` from order id to the order's location (Finding 7).

**Costs.** Add: O(1): take a free slot, link it at the tail of its level, set `loc`. Match: O(t + g), where t is the number of trades and g the number of empty levels skipped when the best level empties. Cancel: O(1): one array read plus unlinking, plus O(g) if it empties the best level. None of these allocate memory, because the pool, `loc` and the output vectors are sized before matching starts.

**Memory.** A `Node` is 32 bytes and a `Level` 8 bytes. The level arrays take 8 MB per side (1,000,001 × 8 bytes, 16 MB for both sides); with `std::list` they took 24 MB per side. The pool takes 32 bytes per order: 769,942 valid orders for the normal workload, about 24.6 MB. `loc` takes 4 bytes per order id: 820,417 entries, about 3.3 MB.

**Prices as integer ticks.** Binary floating point cannot store most decimals exactly: 0.1 + 0.2 gives 0.30000000000000004. A buyer and a seller at the "same" price could then fail the `buy >= ask` check and not trade, and two equal prices could end up at different levels. Integer ticks (101.05 → 10105) compare exactly. Prices are parsed from text without ever using `double`.

**Trades happen at the resting order's price.** The resting order was in the book first and publicly stated its price. The incoming order accepted at least that price, so the price improvement goes to the incoming order.

**No output inside matching.** Messages for invalid lines and failed cancels are recorded as small {type, id} records during matching and printed afterwards, in input order. Writing to `cout` inside the matching loop caused rare long stalls (Finding 5).

**Market orders** get the price `LLONG_MAX` (buy) or `0` (sell), so the normal price check never stops them; any leftover is dropped instead of resting. These values are only compared, never used as array indexes.

## Testing

After building with CMake (see Build and run), run:

```powershell
python run_tests.py   # fixed tests
python stress.py      # random stress test
```

Both scripts also run automatically on every push: GitHub Actions builds the project on Linux and runs them (see `.github/workflows/ci.yml`).

On Windows, `run_tests.ps1` and `stress.ps1` are an alternative that compiles with g++ directly and runs the same tests.

1. **Fixed tests.** 10 hand-written inputs in `tests\` (exact fills, partial fills, multi-level sweeps, market orders on an empty book, cancels of resting, filled and unknown orders, invalid and out-of-range input), each with a verified `.expected` output. `run_tests.py` compares them automatically.
2. **Brute-force reference engine (`brute.cpp`).** Same input and output format, but the simplest possible method: one vector of all resting orders, scanned in full for every incoming order and cancel. Time priority comes from the smallest id at the same price, since ids increase with arrival. It shares no matching or cancel code with `main.cpp`; otherwise both would share the same bugs.
3. **Random stress test.** `gen.cpp` produces seeded random inputs: prices in a narrow range (99.00 to 101.00) so orders cross and tie often, about 10% of orders are market orders, about 18% cancels (half targeting recent orders so they usually succeed), and about 5% invalid lines. `stress.py` runs 1000 seeds of 300 lines each through both engines and stops at the first difference, saving the failing input.
4. **Checking the stress test can fail.** I planted a bug in the brute-force engine (newest order wins ties instead of oldest) and confirmed the stress test reported a mismatch.
5. **Asserts** check `parse_price` on valid, malformed, sub-tick and overflowing inputs. Both engines use the same copied parsing code, so the stress test cannot catch parsing bugs.
6. **A bug the stress test originally missed.** The stress test first used 1-30 line inputs. After the cancel redesign, `addOrder` inserted every resting order twice. I found it when two versions of the engine disagreed on the benchmark input, then used the brute-force engine as the referee on the first 200 lines. The inputs are now 300 lines, so the book gets deep enough to exercise these paths.

## Performance

### Setup

- CPU: AMD Ryzen 7 7435HS
- Compiler: g++ 16.2.0 (MSYS2), `-std=c++17 -O2`
- OS: Windows
- Single-threaded

### Method

- The program first loads every command into memory, then times only the matching. File reading and parsing are timed separately.
- Each order and each cancel is timed individually with `std::chrono::steady_clock` to get latency percentiles.
- Every result is the median of 5 runs. Before/after comparisons are measured in the same session.
- The Windows clock ticks about every 100 ns, so latencies are rounded to 0.1 µs.
- Timings are printed to stderr, so the test outputs are unaffected.
- The matching time includes the two clock reads per operation used for the latency percentiles, so throughput is slightly understated.

### Results

**Normal workload:** 1,000,000 lines (820,416 orders, the rest cancels), generated with an earlier version of `gen.cpp` (uniformly random cancel ids), seed 1. 50,474 order lines (25,082 "Invalid order" + 25,392 "Invalid price", about 5%) are rejected, leaving 769,942 valid orders; orders/sec counts all 820,416 order lines, including the rejected ones. Current version:

| Measure | Value |
|---|---|
| Load (read and parse) | 0.336 s |
| Matching | 0.154 s |
| Throughput | ~5.34M orders/sec (~6.5M ops/sec) |
| Order P50 / P99 / P99.9 latency | 0.1 / 0.3 / 0.6 µs |
| Cancel P50 / P99 / P99.9 latency | 0.1 / 0.5 / 0.7 µs |

**Deep-book workload** (`gen_deep.cpp` seed 1, described in Finding 2): matching 0.037 s, cancel P50 / P99 / P99.9 latency 0.2 / 0.5 / 0.7 µs.

Max latency is not listed because it varies widely between runs (see `benchmarks.md`).

Findings 1-5 were measured on earlier versions of the engine (`std::list` price levels and a hash map for cancels) and keep the numbers measured at the time.

**Finding 1: container growth caused millisecond spikes.** At first, the max latency was about 6.4 ms. The cause was the trades vector reallocating and the id hash map rehashing inside the timed loop, so one unlucky order paid for copying everything. Reserving capacity before matching fixed it.

| Measure | Before | After `reserve` |
|---|---|---|
| P99.9 | 3.4 µs | 2.8 µs |
| Max | 6,362 µs | 333 µs (~19x lower) |
| Throughput | ~1.20M/sec | ~1.32M/sec |

**Finding 2: cancel cost depends on how deep the book is.** On the normal workload, price levels are short, so cancels were already fast at the median (P50 0.2 µs, P99 1.4 µs). `gen_deep.cpp` models market makers: 100,000 resting orders on 10 price levels (about 10,000 per level), then 100,000 cancels in random order. There, searching the price level dominated. Storing a list iterator per order removed the search. Both columns were measured with the earlier `std::map` price levels, so the comparison isolates the cancel change; with the price-array version from Finding 4, the same workload measured P99.9 4.2 µs, max 211 µs and 0.085 s total (Finding 4).

| Cancel latency (deep book) | Linear search | Saved iterator | Speed-up |
|---|---|---|---|
| P50 | 43.9 µs | 0.5 µs | ~88x |
| P99 | 552 µs | 1.1 µs | ~500x |
| P99.9 | 954 µs | 9.3 µs | ~100x |
| Max | 12,656 µs | 290 µs | ~44x |
| Total matching time | 8.07 s | 0.097 s | ~83x |

**Finding 3: the cancel redesign also sped up normal matching.** Before, every incoming order was inserted into the id map and then erased, even if it traded immediately. Now only orders that rest in the book are added. On the normal workload, matching time dropped from 0.623 s to 0.354 s (~1.76x). These two were measured on different days, so treat the ratio as approximate.

**Finding 4: replacing `std::map` with price-indexed arrays gave a modest gain.** Measured in the same session:

| Measure | `std::map` | Price array | Change |
|---|---|---|---|
| Matching, normal workload | 0.354 s | 0.319 s | ~1.11x faster |
| Throughput | ~2.32M/sec | ~2.57M/sec | |
| Order P99 / P99.9 | 0.7 / 2.3 µs | 0.6 / 2.0 µs | |
| Matching, deep book | 0.097 s | 0.085 s | ~1.14x faster |

With only about 200 price levels, a map lookup is about 8 steps and mostly stays in the CPU cache, so the map was already cheap. The array removes the tree walk and level allocations entirely; it would matter more with many active price levels.

**Finding 5: printing inside the timed loop caused the cancel tail.** About 160,000 cancels fail on this workload, and each failure used to print a message with `cout` inside the cancel's stopwatch. `cout` buffers text and occasionally writes the whole buffer to the file; the cancel that triggers that write pays tens of microseconds. Recording messages during matching and printing them afterwards removed it. Old and new builds were run alternately, 5 each, with byte-identical output:

| Measure | Printing inside matching | Printing after matching | Change |
|---|---|---|---|
| Matching | 0.296 s | 0.242 s | ~1.22x faster |
| Cancel P50 / P99 | 0.2 / 1.4 µs | 0.1 / 1.1 µs | |
| Cancel P99.9 | 36.4 µs | 2.0 µs | ~18x lower |
| Cancel max | 307.5 µs | 191.9 µs | |
| Order latencies, load time | unchanged | unchanged | only the message path changed |

**How Findings 6 and 7 were measured.** Three builds were run interleaved in one session: `ob_main.exe` (before both changes), `ob_pool.exe` (node pool only) and `build\ob.exe` (node pool and id array), 5 rounds of all three on the normal workload, then 5 on the deep book. All three gave byte-identical output on both inputs (checked with `fc`). Absolute times vary between days on this laptop: `ob_main.exe` has the same `main.cpp` as the "after" build in Finding 5, which measured 0.242 s then and 0.261 s in this session. So only ratios measured in the same session are compared. Deep-book runs are short and noisier: individual `build\ob.exe` runs ranged from 0.033 to 0.056 s.

**Finding 6: a preallocated node pool instead of `std::list` per level.** Each price level was a `std::list<Order>`, so every resting order allocated a heap node and every fill or cancel freed one, all inside the timed loop. Now all orders live in one `vector<Node>` sized before matching; levels are `{head, tail}` index pairs, and freed slots are reused from a stack. This should help because no allocation happens while matching, nodes sit in one contiguous array, a reused slot was freed recently and is likely still in cache, and the level arrays shrink from 24 MB to 8 MB per side.

| Measure | `std::list` levels | Node pool | Change |
|---|---|---|---|
| Matching, normal workload | 0.261 s | 0.212 s | ~1.23x faster |
| Throughput | ~3.15M/sec | ~3.87M/sec | |
| Order P50 / P99 / P99.9 | 0.2 / 0.7 / 2.1 µs | 0.1 / 0.5 / 1.7 µs | |
| Cancel P50 / P99 / P99.9 | 0.2 / 1.1 / 1.5 µs | 0.1 / 1.0 / 1.4 µs | |
| Matching, deep book | 0.115 s | 0.090 s | ~1.28x faster |
| Throughput, deep book | ~0.87M/sec | ~1.11M/sec | |
| Deep order P50 / P99 / P99.9 | 0.1 / 0.3 / 45.5 µs | 0.1 / 0.2 / 0.7 µs | |
| Deep cancel P50 / P99 / P99.9 | 0.7 / 1.3 / 14.9 µs | 0.6 / 1.2 / 4.9 µs | |

The largest change is the deep-book order P99.9 (45.5 → 0.7 µs). There, the first 100,000 orders all rest, and with `std::list` each one allocated memory inside its own timing. Heap growth during those allocations is the likely cause of the old tail, but I did not measure it separately.

**Finding 7: an array indexed by order id instead of `std::unordered_map`.** Every order that rests was inserted into the map (id to pool index) and erased when it filled or was cancelled, and every incoming order that did not rest also paid a hash lookup for an erase of its own id. So the map was on the matching path, not only the cancel path. Each insert allocated a map node, each erase freed one, and each lookup hashed the id and followed a pointer to a separately allocated node. Because the engine assigns ids densely, `loc[id]` can hold the pool index directly (-1 = not resting), with a range check before indexing on cancel. A lookup, insert or erase is now one read or write in a contiguous 3.3 MB array, and a cancel is one array read plus unlinking.

| Measure | Hash map | Id array | Change |
|---|---|---|---|
| Matching, normal workload | 0.212 s | 0.154 s | ~1.38x faster |
| Throughput | ~3.87M/sec | ~5.34M/sec | |
| Order P50 / P99 / P99.9 | 0.1 / 0.5 / 1.7 µs | 0.1 / 0.3 / 0.6 µs | |
| Cancel P50 / P99 / P99.9 | 0.1 / 1.0 / 1.4 µs | 0.1 / 0.5 / 0.7 µs | |
| Matching, deep book | 0.090 s | 0.037 s | ~2.41x faster |
| Throughput, deep book | ~1.11M/sec | ~2.67M/sec | |
| Deep order P50 / P99 / P99.9 | 0.1 / 0.2 / 0.7 µs | 0.1 / 0.1 / 0.3 µs | |
| Deep cancel P50 / P99 / P99.9 | 0.6 / 1.2 / 4.9 µs | 0.2 / 0.5 / 0.7 µs | |

The deep book gains most because all 100,000 orders are inserted and then all are cancelled, so it exercises the map more than the normal workload does. Together, Findings 6 and 7 made matching ~1.70x faster on the normal workload (0.261 → 0.154 s) and ~3.08x faster on the deep book (0.115 → 0.037 s).

**Lessons from measurement bugs.** Two bugs affected earlier numbers and are corrected above. (1) Cancel percentiles were indexed with the order count instead of the cancel count, so they read unwritten memory and showed 0 µs. (2) The duplicate-insertion bug in Testing item 6 made one version's P99.9 look like 6.3 µs; with the bug fixed it is 2.3 µs. Both were found by distrusting numbers that looked too good or unexplained, and checking them against the reference engine.

## Limitations and next steps

- Single-threaded, synthetic random data, one machine. The numbers show relative improvements, not exchange-grade guarantees.
- Prices are limited to 0.01-10,000.00, because each side is an array of 1,000,001 levels (8 MB per side). Moving the best price past empty levels costs one step per empty level, which is cheap here but would hurt with sparse, wide books.
- Clock resolution is about 100 ns, so sub-microsecond latencies are approximate.
- All trades are kept in memory and printed at the end. A real engine would stream them out.
- Capacity is reserved from the known input size: the trades vector, the node pool (one slot per valid order) and `loc` (one entry per order id). A live system would pre-allocate for expected peak load at startup. `loc` also grows by 4 bytes for every id ever assigned, resting or not, so a long-running system would need to reuse ids or map them into a bounded range.
- Known quirks: a token that fails to parse as a number (a non-numeric or too-large quantity, or `CANCEL abc`) stops reading the rest of the input; state is global rather than in a class.
- Next: a bitmap to skip empty price levels quickly; a cycle-counter timer for sub-100 ns resolution; modify and IOC orders; split into a class and headers with CMake.