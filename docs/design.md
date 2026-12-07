# Engine design and performance

## Features

- Limit orders: trade at the limit price or better; any leftover quantity rests in the book
- Market orders: trade at the best available prices; any leftover quantity is dropped
- IOC (immediate-or-cancel): trade what is available up to the limit, drop the leftover
- FOK (fill-or-kill): trade the full quantity immediately, or do nothing
- Cancels by order id
- Modifies by order id: change a resting order's remaining quantity and price, keeping its queue position only when the change cannot jump the queue
- Price-time priority: best price first, and at the same price, the order that arrived first
- Partial fills, and orders that sweep through several price levels
- Prices stored as integer ticks (1 tick = 0.01), never as floating point
- Input validation: rejects bad sides, non-positive quantities, and negative, zero, malformed, sub-tick or out-of-range prices (valid range 0.01 to 10,000.00). Each line is checked on its own, so a malformed line is reported and reading continues

## Input and output format

One command per line:

```
BUY|SELL <quantity> <price> [IOC|FOK]   limit order, e.g. BUY 60 101.00 or BUY 60 101.00 IOC
BUY|SELL <quantity> MKT [IOC|FOK]       market order, e.g. SELL 70 MKT
CANCEL <id>                             cancel a resting order, e.g. CANCEL 3
MODIFY <id> <quantity> <price>          change a resting order, e.g. MODIFY 4 30 99.50
```

Every BUY/SELL line gets an id (1, 2, 3, ...) in the order it arrives, including rejected ones. CANCEL and MODIFY lines do not get an id.

- **IOC / FOK** is an optional fourth word on a BUY/SELL line. IOC trades as much as it can up to its limit and drops the rest. FOK trades its full quantity immediately or not at all; a FOK that cannot be filled prints `FOK killed: #id` and makes no trades. Neither ever rests in the book.
- **MODIFY** sets a resting order's new remaining quantity and price. With the same price and a lower or equal quantity, the order keeps its place in the queue. A higher quantity or a new price removes the order and enters it again like a new incoming order with the same id: it may trade immediately, and any leftover goes to the back of the queue at its price. If the id is not resting (never existed, already filled, cancelled, or an IOC/FOK/market order), it prints `Modify failed: #id not found`.

**Reading and malformed lines.** Input is read one line at a time. A trailing `\r` is stripped (so Windows CRLF files work), words are split on spaces and tabs, and blank lines are skipped. Each line is checked on its own: a malformed line is reported and reading continues with the next line.

- BUY/SELL lines (any line not starting with CANCEL or MODIFY): a wrong number of words, a quantity that is not a positive integer, an unknown side or a fourth word other than IOC/FOK prints `Invalid order`; a bad price prints `Invalid price`. The line still uses up an id.
- CANCEL lines: a wrong number of words or a non-integer id prints `Invalid order`.
- MODIFY lines: a wrong number of words, a non-integer id, a quantity that is not positive or a price of `MKT` prints `Invalid order`; a bad price prints `Invalid price`.

Output: messages for invalid input, failed cancels, failed modifies and killed FOK orders (in input order), then every trade, then the remaining book. Bids are printed from the highest price, asks from the lowest, and at the same price in arrival order.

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

A second example with IOC, FOK and MODIFY:

```
SELL 50 101.00
SELL 30 102.00
BUY 100 102.00 FOK
BUY 60 102.00 IOC
BUY 20 100.00
BUY 10 100.00
MODIFY 5 25 100.00
MODIFY 2 15 100.00
MODIFY 4 10 100.00
```

Output:

```
FOK killed: #3
Modify failed: #4 not found
TRADE buy #4 sell #1 50 @ 101.00
TRADE buy #4 sell #2 10 @ 102.00
TRADE buy #6 sell #2 10 @ 100.00
TRADE buy #5 sell #2 5 @ 100.00
BIDS:
#5 BUY 20 @ 100.00
ASKS:
```

The FOK buy #3 needs 100 but only 80 are offered up to 102.00, so it is killed without trading. The IOC buy #4 takes 50 @ 101.00 and 10 @ 102.00 and does not rest. Raising #5 from 20 to 25 moves it behind #6. Moving #2's price to 100.00 re-enters it as a sell of 15, which trades with #6 first (now ahead in the queue) and then with #5. #4 never rested, so its modify fails.

## Design

**Price levels: one array slot per price.** Prices are integer ticks in a bounded range (1 to 1,000,000), so each side of the book is a `vector<Level>` where the index *is* the price: the orders at 100.50 live in slot 10050. A `Level` is just two node indices, `{head, tail}` (8 bytes), into the order pool described below. Finding any price level is one step, O(1). The `OrderBook` class keeps `top_bid` (highest bid with orders) and `top_ask` (lowest ask with orders), plus a count of resting orders per side. When the best level empties, the best moves to the next non-empty level, skipping empty slots; if the count is 0, it is reset to an out-of-range value without scanning, and `best_bid()` / `best_ask()` return `OrderBook::none`. An earlier version used `std::map` (a sorted tree, O(log P) per lookup, with `greater<>` for bids); see Finding 4 for the measured difference.

**Orders: one preallocated node pool.** All resting orders live in one `vector<Node>`, where a `Node` is an `Order` plus `prev` and `next` indices (-1 means none). Each price level is a doubly linked list threaded through the pool by these indices: new orders are linked at the tail and trades take from the head, which gives time priority. Removing a node only rewires its neighbours, so no other node moves and every saved index stays valid while other orders at the same price are filled or cancelled. Freed slots form a stack linked through `next`, so a new order reuses the most recently freed slot. The pool is sized to the number of valid orders in the input before the timed loop, so no memory is allocated for orders while matching. This replaced a `std::list<Order>` per level, which allocated and freed a separate heap node for every order (Finding 6).

**Cancel lookup: an array indexed by order id.** The engine assigns ids itself (1, 2, 3, ...), so they are dense and can index an array directly: `loc[id]` holds the pool index of a resting order, or -1 if the order is not resting. A cancel checks that the id is in range, reads `loc[id]`, takes the side and price from the node, and unlinks the node from its level. `loc[id]` is set only when an order rests and is reset to -1 as soon as it leaves the book, so it never points to a freed slot. This replaced a `std::unordered_map` from order id to the order's location (Finding 7).

**Costs.** Add: O(1): take a free slot, link it at the tail of its level, set `loc`. Match: O(t + g), where t is the number of trades and g the number of empty levels skipped when the best level empties. Cancel: O(1): one array read plus unlinking, plus O(g) if it empties the best level. None of these allocate memory, because the pool, `loc` and the output vectors are sized before matching starts.

**Memory.** A `Node` is 32 bytes and a `Level` 8 bytes. The level arrays take 8 MB per side (1,000,001 × 8 bytes, 16 MB for both sides); with `std::list` they took 24 MB per side. The pool takes 32 bytes per order: 769,942 valid orders for the normal workload, about 24.6 MB. `loc` takes 4 bytes per order id: 820,417 entries, about 3.3 MB.

**Prices as integer ticks.** Binary floating point cannot store most decimals exactly: 0.1 + 0.2 gives 0.30000000000000004. A buyer and a seller at the "same" price could then fail the `buy >= ask` check and not trade, and two equal prices could end up at different levels. Integer ticks (101.05 → 10105) compare exactly. Prices are parsed from text without ever using `double`.

**Trades happen at the resting order's price.** The resting order was in the book first and publicly stated its price. The incoming order accepted at least that price, so the price improvement goes to the incoming order.

**No output inside matching.** Messages for invalid lines, failed cancels, failed modifies and killed FOK orders are recorded as small {type, id} records during matching and printed afterwards, in input order. Writing to `cout` inside the matching loop caused rare long stalls (Finding 5).

**Market orders** get the price `LLONG_MAX` (buy) or `0` (sell), so the normal price check never stops them; any leftover is dropped instead of resting. These values are only compared, never used as array indexes.

**IOC and FOK.** The time-in-force is stored with each parsed command as one `char` (0 = rest, 1 = IOC, 2 = FOK) and passed to `OrderBook::add` alongside the order. An IOC runs the normal matching loop with its limit price; afterwards the leftover is dropped, through the same check that drops a market order's leftover. This lets a trader take what is available now without leaving an order behind in the book. A FOK must fill completely or not at all, so before any trade the engine counts the quantity available to it. Counting first means a killed FOK changes nothing, so there is nothing to undo. IOC and FOK can be combined with `MKT`.

**The FOK counting stop rule.** The count starts at the best opposite price and walks toward the FOK's limit, adding up resting quantities in queue order. It stops as soon as one of three things happens: the total reaches the FOK's quantity (fillable), the next price is past the limit (not fillable), or every resting order on that side has been counted (not fillable). The third rule matters for thin books and market FOKs: without it, a FOK that cannot be filled would keep walking empty price slots all the way to the end of the 1,000,000-slot array.

**MODIFY.** `loc[id]` finds the resting order in one step, as for a cancel. If the price is the same and the new quantity is lower or equal, only the quantity field changes, so the order keeps its place in the queue. Otherwise the order is unlinked from its level (moving the best price if that level empties, as a cancel does), its node is freed, and it is passed to the normal order-processing code as a new limit order with the same id. It may trade immediately, and any leftover rests at the back of the queue at its price. Because the node is freed before the order re-enters, a modify never needs an extra pool slot, so the pool stays sized to the number of valid orders.

**Why raising the quantity or changing the price loses priority.** Time priority rewards orders that committed first. If an order could raise its quantity in place, a trader could rest 1 share early to hold the front of the queue and later raise it to 10,000, jumping ahead of everyone who committed larger size in the meantime. A new price is a different queue altogether, where every order already there arrived first. Lowering the quantity only gives up part of the order's own claim, so it is allowed in place. This follows the usual exchange rule: a modify that could disadvantage other orders is treated as a cancel plus a new order.

**Trades are reserved for the worst case.** Every trade completes either the incoming order or a resting one. Each valid order and each valid MODIFY line enters the matching code at most once as an incoming order and rests at most once, so there are at most 2 × (valid orders + valid modifies) trades. The trades vector is reserved to that size before matching, so it never reallocates inside the timed loop (see Finding 1).

## Performance

On my machine, with synthetic data: **about 5.4 million orders/sec (about 6.6 million operations/sec including cancels), with P99 latency of 0.3 µs** on a 1M-line workload. Cancelling an order from a 10,000-deep price level takes **0.1 µs (P50)**. Replacing the original linear search over the price level made those cancels about 88x faster (Finding 2).

### Setup

- CPU: AMD Ryzen 7 7435HS
- Compiler: g++ 16.2.0 (MSYS2), `-std=c++17 -O2`
- OS: Windows
- Single-threaded

### Method

- The program first loads every command into memory, then times only the matching. File reading and parsing are timed separately.
- Each order, cancel and modify is timed individually with `std::chrono::steady_clock` to get latency percentiles. Modify percentiles are printed only when the input has MODIFY lines; the synthetic benchmark inputs have none, and the real-data replay in Finding 9 has 469.
- Every result is the median of 5 runs. Before/after comparisons are measured in the same session.
- The Windows clock ticks about every 100 ns, so latencies are rounded to 0.1 µs.
- Timings are printed to stderr, so the test outputs are unaffected.
- The matching time includes the two clock reads per operation used for the latency percentiles, so throughput is slightly understated.

### Results

**Normal workload:** 1,000,000 lines (820,416 orders, the rest cancels), generated with an earlier version of `gen.cpp` (uniformly random cancel ids), seed 1. 50,474 order lines (25,082 "Invalid order" + 25,392 "Invalid price", about 5%) are rejected, leaving 769,942 valid orders; orders/sec counts all 820,416 order lines, including the rejected ones. Current version (with IOC, FOK and MODIFY), measured Dec 3 in the same session as Finding 8:

| Measure | Value |
|---|---|
| Load (read and parse) | 0.216 s |
| Matching | 0.152 s |
| Throughput | ~5.42M orders/sec (~6.6M ops/sec) |
| Order P50 / P99 / P99.9 latency | 0.1 / 0.3 / 0.6 µs |
| Cancel P50 / P99 / P99.9 latency | 0.1 / 0.5 / 1.0 µs |

**Deep-book workload** (`gen_deep.cpp` seed 1, described in Finding 2): matching 0.030 s, cancel P50 / P99 / P99.9 latency 0.1 / 0.5 / 0.9 µs.

Load time is lower than in Finding 7 (0.336 s) because input is now read line by line (see Finding 8). Cancel P99.9 on the normal workload is 1.0 µs here against 0.7 µs in Finding 7, but the build without the new order types also measured 1.0 µs in this session, so this is drift between days, not a regression.

Max latency is not listed because it varies widely between runs (see `benchmarks.md`).

![Matching throughput on big.txt after each optimization step](figures/fig1_throughput.png)

Read the × above each bar, the speed-up over the build before it measured in the same session; the bar heights come from different days and carry about 10% drift.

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

**Finding 8: IOC, FOK and MODIFY cost almost nothing on the existing paths, once a struct stopped growing.** Before adding the new order types, input reading changed from `cin >>` tokens to whole lines (`getline`, then splitting on spaces and tabs). That cut load time from 0.317 s to 0.212 s on the normal workload with matching unchanged, and removed a quirk where one non-numeric token stopped reading the rest of the input. `ob_before_orders.exe` is that line-by-line build, before IOC, FOK and MODIFY. It was run against `build\ob.exe` (the current version) interleaved in one session, 5 rounds on the normal workload, then 5 on the deep book; both gave byte-identical output on both inputs (`fc`: no differences encountered). Neither input contains IOC, FOK or MODIFY lines, so this measures what the new features cost the existing order and cancel paths, not the speed of the new commands themselves.

| Measure | Before new order types | Current | Change |
|---|---|---|---|
| Load, normal workload | 0.213 s | 0.216 s | unchanged |
| Matching, normal workload | 0.150 s | 0.152 s | ~1% slower (within noise) |
| Throughput | ~5.46M orders/sec (~6.66M ops/sec) | ~5.42M orders/sec (~6.60M ops/sec) | |
| Order P50 / P99 / P99.9 | 0.1 / 0.3 / 0.6 µs | 0.1 / 0.3 / 0.6 µs | |
| Cancel P50 / P99 / P99.9 | 0.1 / 0.5 / 1.0 µs | 0.1 / 0.5 / 1.0 µs | |
| Load, deep book | 0.036 s | 0.036 s | unchanged |
| Matching, deep book | 0.032 s | 0.030 s | within noise |
| Throughput, deep book | ~3.10M orders/sec (~6.20M ops/sec) | ~3.28M orders/sec (~6.57M ops/sec) | |
| Deep order P50 / P99 / P99.9 | 0.1 / 0.1 / 0.3 µs | 0.1 / 0.1 / 0.3 µs | |
| Deep cancel P50 / P99 / P99.9 | 0.1 / 0.5 / 0.8 µs | 0.1 / 0.5 / 0.9 µs | |

Individual matching times overlapped: 0.1463-0.1611 s before and 0.1459-0.1564 s after on the normal workload, 0.0310-0.0361 s and 0.0295-0.0319 s on the deep book. When each change was measured on its own, IOC/FOK made matching ~3% slower (0.1508 → 0.1553 s) and MODIFY was within noise (0.1530 vs 0.1518 s). In this session the total difference is about 1%, smaller than the run-to-run spread, so the IOC/FOK cost is at the edge of what these runs can detect.

**The padding lesson.** The first IOC/FOK version stored the time-in-force as an `int` in `Command`, the record each input line is loaded into. That grew `Command` from 40 to 48 bytes, and matching on the normal workload became about 5% slower. `Command` has 3 unused padding bytes after its `bool is_market`, so storing the time-in-force as a `char` there brought it back to 40 bytes, and the slowdown fell to about 3%. The matching loop reads every `Command` in order, so the likely reason is simply that a 20% larger record means 20% more memory to read (about 8 MB more for 1M lines). The lesson: check `sizeof` when adding a field to a struct on the hot path, and use existing padding before adding new bytes.

**Finding 9: on real order flow, the engine works through an hour of AAPL in about 11 ms.** `real.txt` (the replay in ["Replaying a real trading day"](real-data.md#replaying-a-real-trading-day)) and `big.txt` were run interleaved in one session, 5 rounds of each, after `cmake --build build`:

| Measure | Real AAPL hour (`real.txt`) | Synthetic (`big.txt`) |
|---|---|---|
| Lines | 89,712 | 1,000,000 |
| Cancels | 40,932 (46%) | 179,584 (about 18%) |
| Modifies | 469 | 0 |
| Load (read and parse) | 0.021 s | 0.234 s |
| Matching | 0.0112 s | 0.165 s |
| Throughput | ~4.30M orders/sec (~7.99M ops/sec) | ~4.99M orders/sec (~6.08M ops/sec) |
| Order P50 / P99 / P99.9 | 0.1 / 0.1 / 0.4 µs | 0.1 / 0.3 / 0.6 µs |
| Cancel P50 / P99 / P99.9 | 0.1 / 0.1 / 0.3 µs | 0.1 / 0.5 / 0.7 µs |
| Modify P50 / P99 / P99.9 | 0.1 / 0.1 / 0.3 µs | none |

Ops/sec is higher on the real data because almost half of its lines are cancels, which are cheaper than orders. Orders/sec is lower for the same reason: it divides only the order lines by the time spent on all lines. The real orders include the 4,055 IOC lines, and all 469 modifies lower the quantity at the same price, so they all take the keep-place path.

Caution: the real run is only about 11 ms (individual runs 0.0108-0.0115 s), so one interruption by the OS would move it noticeably. The book is also small: following the real data, at most 413 orders rest at once, on at most 240 price levels, so everything stays in cache. This shows the engine keeps up with real order flow with room to spare, not how it behaves on a deep book. `big.txt` matched in 0.165 s here against 0.152 s in Finding 8: drift between sessions, so compare only within one session.

**Finding 10: an hour of SPY, 1.15 million real events, matches in 0.14 s (~8.3M ops/sec).** The replay files of all five stocks from ["Five stocks"](real-data.md#five-stocks) (written by `replay_all.py`) and `big.txt` were run interleaved in one session, 5 rounds of all six, after `cmake --build build` (up to date):

| Measure | SPY hour | AAPL hour | MSFT hour | GOOG day | INTC day | Synthetic (`big.txt`) |
|---|---|---|---|---|---|---|
| Lines | 1,153,282 | 89,712 | 140,837 | 140,640 | 618,605 | 1,000,000 |
| Cancels | 544,974 (47%) | 40,932 (46%) | 63,475 (45%) | 62,131 (44%) | 277,579 (45%) | 179,584 (18%) |
| Modifies | 2,176 | 469 | 867 | 18 | 7,835 | 0 |
| Load (read and parse) | 0.252 s | 0.019 s | 0.027 s | 0.027 s | 0.125 s | 0.217 s |
| Matching | 0.1385 s | 0.0108 s | 0.0174 s | 0.0174 s | 0.0769 s | 0.1625 s |
| Matching, individual runs | 0.1359-0.1452 s | 0.0107-0.0124 s | 0.0166-0.0180 s | 0.0169-0.0183 s | 0.0739-0.0883 s | 0.1469-0.1703 s |
| Throughput, orders/sec | ~4.38M | ~4.45M | ~4.39M | ~4.51M | ~4.33M | ~5.05M |
| Throughput, ops/sec | ~8.33M | ~8.27M | ~8.08M | ~8.08M | ~8.05M | ~6.15M |
| Order P50 / P99 / P99.9 | 0.1 / 0.1 / 0.3 µs | 0.1 / 0.1 / 0.4 µs | 0.1 / 0.1 / 0.3 µs | 0.1 / 0.2 / 0.4 µs | 0.1 / 0.1 / 0.3 µs | 0.1 / 0.3 / 0.6 µs |
| Cancel P50 / P99 / P99.9 | 0.1 / 0.1 / 0.3 µs | 0.1 / 0.1 / 0.3 µs | 0.1 / 0.1 / 0.3 µs | 0.1 / 0.1 / 0.3 µs | 0.1 / 0.1 / 0.3 µs | 0.1 / 0.5 / 0.7 µs |
| Modify P50 / P99 / P99.9 | 0.1 / 0.2 / 0.3 µs | 0.1 / 0.1 / 0.2 µs | 0.1 / 0.1 / 0.3 µs | 0.1 / 0.1 / 0.1 µs | 0.1 / 0.1 / 0.3 µs | none |

SPY's hour is the main real-data number: it has about as many lines as `big.txt` and is the busiest file by far (1.15M events in one hour). Its matching takes about 15% less time than `big.txt`'s, because 47% of its lines are cancels against 18%, and cancels are cheaper than orders. Throughput is about 8M ops/sec on all five stocks, so the cost per line does not depend on the stock, the price level or the length of the queues. All modifies come from partial cancels, so they lower the quantity at the same price and take the keep-place path. GOOG has only 18, too few for meaningful percentiles.

The same caution as in Finding 9 applies. The books are small: SPY has at most 705 resting orders on 163 price levels, so everything stays in cache. The largest book is INTC's (5,036 resting orders, inflated by the leftover orders of its 10-level file), and it runs at the same speed. The replay ignores timestamps, so this measures how fast the engine works through the events, not how it handles real bursts. In this session AAPL matched in 0.0108 s and `big.txt` in 0.1625 s, against 0.0112 s and 0.165 s in Finding 9: drift between sessions, so compare only within one session.

![Order latency percentiles on big.txt and the real SPY hour](figures/fig8_latency.png)

Compare the two bars at P99.9: at that percentile an order takes at most 0.6 µs on `big.txt` and 0.3 µs on the real SPY hour, whose small book stays in cache.

**Lessons from measurement bugs.** Two bugs affected earlier numbers and are corrected above. (1) Cancel percentiles were indexed with the order count instead of the cancel count, so they read unwritten memory and showed 0 µs. (2) The duplicate-insertion bug in [Testing](testing.md#testing) item 6 made one version's P99.9 look like 6.3 µs; with the bug fixed it is 2.3 µs. Both were found by distrusting numbers that looked too good or unexplained, and checking them against the reference engine.

## Limitations and next steps

- Single-threaded, mostly synthetic random data (Findings 9 and 10 use real order flow), one machine. The numbers show relative improvements, not exchange-grade guarantees.
- Prices are limited to 0.01-10,000.00, because each side is an array of 1,000,001 levels (8 MB per side). Moving the best price past empty levels costs one step per empty level, which is cheap here but would hurt with sparse, wide books.
- Clock resolution is about 100 ns, so sub-microsecond latencies are approximate.
- All trades are kept in memory and printed at the end. A real engine would stream them out.
- A FOK order counts the available quantity before trading, walking one price slot at a time from the best opposite price toward its limit, including empty slots, and visiting every resting order on the way. On a wide or sparse book this costs O(price levels + orders) per FOK, even for a FOK that is then killed.
- Capacity is reserved from the known input size: the trades vector, the node pool (one slot per valid order) and `loc` (one entry per order id). A live system would pre-allocate for expected peak load at startup. `loc` also grows by 4 bytes for every id ever assigned, resting or not, so a long-running system would need to reuse ids or map them into a bounded range.
- The synthetic benchmark inputs contain no IOC, FOK or MODIFY lines. The real-data replay in Finding 9 measures MODIFY latency (469 modifies, all lowering the quantity at the same price, so all on the keep-place path) and includes its 4,055 IOC lines in the order latencies. IOC latency on its own, FOK, and modifies that re-enter the book have not been measured.
- Known quirk: the engine is now the `OrderBook` class, but `main.cpp` still keeps its parsed commands and output messages in global vectors (`commands`, `msgs`), and `brute.cpp` keeps its whole book in globals.
- Next: a bitmap to skip empty price levels quickly (it would also speed up the FOK count); a cycle-counter timer for sub-100 ns resolution; a benchmark workload with IOC, FOK and MODIFY lines; market-maker experiments on the frozen simulator, run on v6 and repeated on v8 (see ["Market simulator"](simulator.md)).
