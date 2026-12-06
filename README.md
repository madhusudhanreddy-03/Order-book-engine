# Limit Order Book Matching Engine (C++)
![CI](https://github.com/madhusudhanreddy-03/Order-book-engine/actions/workflows/ci.yml/badge.svg)

A single-threaded limit order book and matching engine written in C++17. It supports limit and market orders (optionally IOC or FOK), cancels and modifies with price-time priority, and it is checked against an independently written brute-force engine on thousands of random inputs.

On my machine, with synthetic data: **about 5.4 million orders/sec (about 6.6 million operations/sec including cancels), with P99 latency of 0.3 µs** on a 1M-line workload. Cancelling an order from a 10,000-deep price level takes **0.1 µs (P50)**. Replacing the original linear search over the price level made those cancels about 88x faster (Finding 2).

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

## Build and run

Requires g++ with C++17, CMake 3.16 or newer, and Python 3 (standard library only). The same steps work on Windows and Linux.

Build all five programs (`ob`, `brute`, `gen`, `gen_deep`, `sim`) into `build\`. Every target compiles with `-std=c++17 -O2 -Wall` in every configuration (no `-O3`, no `NDEBUG`, so asserts stay on):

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
g++ -std=c++17 -O2 -Wall main.cpp orderbook.cpp -o ob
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

## Testing

After building with CMake (see Build and run), run:

```powershell
python run_tests.py   # fixed tests
python stress.py      # random stress test
```

Both scripts also run automatically on every push: GitHub Actions builds the project on Linux and runs them (see `.github/workflows/ci.yml`). A second CI job builds with AddressSanitizer and UndefinedBehaviorSanitizer and runs the fixed tests and 200 stress-test seeds under them, so memory errors, leaks and undefined behaviour fail the build. Both jobs then run `sim_check.py`, which checks that `ob` and `brute` reproduce the market simulator's trades exactly (see "Market simulator").

On Windows, `run_tests.ps1` and `stress.ps1` are an alternative that compiles with g++ directly and runs the same tests.

1. **Fixed tests.** 31 hand-written inputs in `tests\`, each with a verified `.expected` output: exact fills, partial fills, multi-level sweeps, market orders on an empty book, cancels of resting, filled and unknown orders, invalid and out-of-range input, malformed lines, CRLF line endings and blank lines, IOC and FOK orders (partial fill, no trade, killed, filled across two levels, market FOK, sell side, cancelling an IOC), bad time-in-force words, and MODIFY (lower quantity keeps its place, higher quantity or new price loses it, crossing and fully filling, emptying the best level, unknown ids, malformed lines, modify then cancel). `run_tests.py` compares them automatically. `.gitattributes` marks `tests/crlf_blank.txt` as `-text`, so Git stores its CRLF bytes unchanged and the Linux CI run really tests CRLF input.
2. **Brute-force reference engine (`brute.cpp`).** Same input and output format, but the simplest possible method: one vector of all resting orders, scanned in full for every incoming order, cancel and modify. Time priority comes from an arrival counter: every order gets the next number when it enters the book, and at the same price the smallest number wins. It used to be the smallest id, which worked while ids increased with arrival, but a modified order keeps its id and can lose its place, so its id no longer says when it joined the queue. It shares no matching, cancel or modify code with `main.cpp`; otherwise both would share the same bugs.
3. **Random stress test.** `gen.cpp` produces seeded random inputs: prices in a narrow range (99.00 to 101.00) so orders cross and tie often, about 10% of orders are market orders, about 5% of order lines carry IOC and about 5% FOK, about 18% cancels (half targeting recent orders so they usually succeed), about 5% MODIFY lines, and about 5% invalid lines. MODIFY lines mostly target recent ids and mix lower, higher and unchanged quantities, new prices and prices likely to cross; about 10% of them are malformed. `stress.py` runs 1000 seeds of 300 lines each through both engines and stops at the first difference, saving the failing input.
4. **Checking the stress test can fail.** I planted a bug in the brute-force engine (newest order wins ties instead of oldest) and confirmed the stress test reported a mismatch. Each new feature since then got the same check: a planted bug for that feature, which the stress test caught.
5. **Asserts** check `parse_price` on valid, malformed, sub-tick and overflowing inputs. Both engines use the same copied parsing code, so the stress test cannot catch parsing bugs.
6. **A bug the stress test originally missed.** The stress test first used 1-30 line inputs. After the cancel redesign, `addOrder` inserted every resting order twice. I found it when two versions of the engine disagreed on the benchmark input, then used the brute-force engine as the referee on the first 200 lines. The inputs are now 300 lines, so the book gets deep enough to exercise these paths.

## Replaying a real trading day

To check the engine against a real exchange, I replayed real Nasdaq order flow through it and compared its trades with the trades that actually happened.

**Data.** The free LOBSTER sample for Apple (AAPL) on 2012-06-21, traded on Nasdaq: `AAPL_2012-06-21_34200000_37800000_message_50.csv`, the first hour of trading (9:30-10:30), 91,997 events. Only the message file is used; the order book file is not needed. The data is not included in the repo: download the sample from lobsterdata.com and put the message file in `data\lobster\` (`data/` is in `.gitignore`). Each row is: time, event type, order id, size, price (dollars × 10,000) and direction (1 = buy, -1 = sell). For an execution, the direction is the side of the resting order that was executed. I confirmed this from the file itself: all 4,055 executions of orders placed inside the file have the same direction as the order they executed.

**How events are converted.** `convert_lobster.py` (Python standard library only) writes `real.txt` in the engine's input format, and `real_expected.csv` with one row per real trade. It keeps a map from LOBSTER order id to engine id (the engine gives every BUY/SELL line the next id) and each order's remaining size.

| LOBSTER event | In this file | Engine line | Why |
|---|---|---|---|
| 1 new limit order | 44,256 | `BUY`/`SELL <size> <price>` | The price is divided by 100 to get ticks (0.01) |
| 2 partial cancel | 469 | `MODIFY <id> <remaining> <price>` (`CANCEL` if nothing remains) | Same price and a lower quantity keeps the queue position, as on the exchange |
| 3 full delete | 41,004 | `CANCEL <id>` | |
| 4 visible execution | 4,067 | IOC on the opposite side, with the executed size and price | The file records the resting order that was hit, not the incoming order that hit it. An IOC of exactly that size and price stands in for the incoming order, and it never rests, so it cannot leave anything behind in the book |
| 5 hidden execution | 2,201 | skipped | Hidden orders never appear in the file, so they are not in the book |
| 6 cross trade, 7 halt | 0 | skipped | |

Each type 4 event becomes one expected trade: the resting order's engine id, the IOC's engine id, the size and the price.

**What was skipped and why.** The 2,201 hidden executions (above); 72 deletes and 12 executions of orders placed before 9:30, which the engine never saw; and prices that are not a whole cent (19 rows, all of them hidden executions, so already skipped). The result is 89,712 engine lines (44,256 limit orders, 4,055 IOCs, 40,932 cancels, 469 modifies) and 4,055 expected trades.

**Result.** `check_real.py` runs `build\ob.exe` on `real.txt`, groups the engine's trades by the IOC that took part, and compares each IOC with its expected trade:

| Outcome per IOC | Count | Share |
|---|---|---|
| Exact: same resting order, quantity and price | 3,989 | 98.4% |
| Same price and quantity, different resting order | 36 | 0.9% |
| Different price | 28 | 0.7% |
| No fill | 2 | <0.1% |

The engine made 4,104 trades in all. 70 of them (in 50 IOCs) hit an order that had already been fully executed in the real data, and one was between two limit orders, with no IOC involved.

**Why some trades differ.** All three causes start where the exchange did something a strict price-time engine cannot do; the other two are knock-on effects of the first.

1. **The exchange sometimes filled a newer order first (36 IOCs).** Two sell orders rested at 585.01: #1434 (100 shares) arrived before #1435 (100 shares). The real buyer was filled by #1435, while #1434 stayed in the book until it was deleted 9 ms later. Strict price-time priority must fill #1434 first, so the engine does. The message file does not say why; the likely reason is Nasdaq order types whose place in the queue is not their arrival time.
2. **Orders that traded in reality stay in the engine's book (28 IOCs at a different price).** When the engine fills a different order than the real one, the order that really traded is left in the engine's book. In the real data it was fully executed, so no cancel ever comes for it. Later IOCs trade with it, usually at a better price than the real trade. Once, an incoming limit order crossed such an order and traded, which never happened in reality.
3. **Orders still resting in reality are already used up in the engine (2 IOCs with no fill).** The reverse case: real IOC #4271 took all 100 shares from #342, but the engine first took 10 shares from the older #171 at the same price. When the real executions of #171 (7 and 3 shares) arrived, the engine had nothing left at that price.

The effect stays small: over the whole hour, 98.4% of IOCs still match the real trade exactly.

### Five stocks

**Data.** Five LOBSTER message files, all from 2012-06-21 on Nasdaq, in `data\lobster\`. As with AAPL, they are not in the repo (`data/` is in `.gitignore`): download the free sample files from lobsterdata.com and put the message files (not the order book files) in `data\lobster\`. The two numbers in each file name are the start and end in milliseconds after midnight, and the last number is how many price levels per side LOBSTER recorded.

| File | Covers | Levels |
|---|---|---|
| `AAPL_2012-06-21_34200000_37800000_message_50.csv` | 9:30-10:30 | 50 |
| `MSFT_2012-06-21_34200000_37800000_message_50.csv` | 9:30-10:30 | 50 |
| `SPY_2012-06-21_34200000_37800000_message_50.csv` | 9:30-10:30 | 50 |
| `GOOG_2012-06-21_34200000_57600000_message_10.csv` | 9:30-16:00 | 10 |
| `INTC_2012-06-21_34200000_57600000_message_10.csv` | 9:30-16:00 | 10 |

`replay_all.py` checks that every price fits the engine (1 to 1,000,000 ticks; all do), runs `convert_lobster.py` and `check_real.py` on each file, and prints one table. Measures marked "real data" are computed from the message file alone, without the engine.

| | AAPL | GOOG | INTC | MSFT | SPY |
|---|---|---|---|---|---|
| Levels in the file | 50 | 10 | 10 | 50 | 50 |
| Hours covered | 1 | 6.5 | 6.5 | 1 | 1 |
| Price range (dollars) | 477.00-698.95 | 563.49-580.94 | 26.52-27.68 | 22.53-2,000.00 | 125.12-161.42 |
| Events | 91,997 | 147,916 | 624,040 | 141,507 | 1,154,737 |
| Events per hour | 91,997 | 22,756 | 96,006 | 141,507 | 1,154,737 |
| Engine lines written | 89,712 | 140,640 | 618,605 | 140,837 | 1,153,282 |
| Cancel share of lines | 45.6% | 44.2% | 44.9% | 45.1% | 47.3% |
| Skipped: hidden executions | 2,201 | 3,913 | 3,559 | 606 | 1,203 |
| Skipped: unknown order id | 84 | 3,363 | 1,876 | 64 | 252 |
| Expected trades (one per IOC) | 4,055 | 7,233 | 28,401 | 6,549 | 33,140 |
| **Exact** | **98.4%** | **58.2%** | **72.5%** | **88.4%** | **80.1%** |
| Same price and qty, different resting order | 0.9% | 4.5% | 25.5% | 10.8% | 19.0% |
| Different price | 0.7% | 27.5% | <0.1% | 0.1% | 0.2% |
| No fill | <0.1% | 9.1% | 1.6% | 0.5% | 0.5% |
| Other | 0 | 0.8% | 0.3% | 0.2% | 0.3% |
| **Exact without the 10-level cause** (see below) | 98.4% | 98.1% | 87.0% | 88.4% | 80.1% |
| Hindsight cancels added for that | 0 | 2,786 | 1,570 | 8 | 19 |
| Real data: executions on the oldest live order at their price | 99.4% | 62.1% | 45.6% | 96.9% | 94.4% |
| Same, after the hindsight cancels | 99.4% | 99.9% | 97.6% | 96.9% | 94.4% |
| Real data: orders queued at the traded price, median / 90th percentile (after the hindsight cancels) | 1 / 2 | 1 / 3 | 11 / 37 | 6 / 17 | 5 / 16 |
| Most resting orders at once | 413 | 3,944 | 5,036 | 1,325 | 705 |
| Most price levels in use at once | 240 | 1,632 | 193 | 158 | 163 |
| Widest best bid to best ask (ticks) | 92 | 235 | 5 | 16 | 16 |

The last three rows follow the real events as converted. For GOOG and INTC they are inflated by the leftover orders described below. MSFT's 22.53 and 2,000.00 are quotes far from the market (it traded near 31); they still fit the engine.

Only AAPL reaches 95%. There are two root causes, and almost every other mismatch is a knock-on effect of one of them.

**Root cause 1: missing cancels in 10-level files (GOOG, INTC).** A 10-level file only records events within 10 price levels of the best price. An order placed near the best price, which is cancelled after the price has moved more than 10 levels away, never gets its cancel in the file. It stays in the engine's book forever, and when the price comes back the engine trades with it. For example, GOOG #1157 (BUY 100 @ 575.76) is added at 9:36 and never appears in the file again. Later, a real execution at 575.75 becomes a SELL IOC at 575.75 that hits #1157 in the engine, because a sell must take the higher bid first, so the IOC trades at a different price than in reality. New limit orders also cross these leftover orders as they arrive: GOOG #3522 (SELL 100 @ 575.36) traded with an old bid at 575.36 the moment it arrived, so when its real execution came, the engine had nothing left (no fill). The engine made 4,394 trades between two limit orders on GOOG, against 1 on AAPL. The real data shows the same thing without the engine: only 62.1% (GOOG) and 45.6% (INTC) of real executions hit the oldest live order at their price, because the file still shows the leftover orders as live.

**Root cause 2: the exchange does not always fill the oldest displayed order.** In the 50-level files, nothing is missing, yet the real data alone shows that 0.6% of AAPL's executions, 3.1% of MSFT's and 5.6% of SPY's hit an order that was not the oldest live order at that price. For example, SPY #1 (SELL 1,300 @ 135.65) was the first order of the hour. 37 ms later, three executions at 135.65 took newer orders (#28, #29, #39) while #1 stayed in the book; it was deleted 9 ms after that without ever trading. INTC #64 arrives in the file after #57 at the same price but was filled first. Nasdaq order ids rise during the day, and #64's id (13,820,460) is far below #57's (16,207,016), so #64 was entered earlier, before the open. Other skipped orders have no such sign. **The reason the exchange skipped an older order is not in the data.** The message file records what happened, not why. Strict price-time priority fills the oldest order, so every such case is a guaranteed mismatch.

**The cascade.** One skipped order causes several mismatches. The engine fills the older order instead of the real one, so the real one stays in the engine's book, with no cancel ever coming for it, because in reality it traded. The older order is gone from the engine's book, but in reality it is still there. Later IOCs at that price then hit the wrong order, hit orders that were already used up in reality (shown as "stale" by `check_real.py`: 3,551 engine trades in SPY), or find nothing (no fill). On the 50-level files, each skipped order became about 3 to 4 non-exact IOCs: SPY has 1,872 skips and 6,610 non-exact IOCs, MSFT 203 and 762, AAPL 24 and 66.

**How the 10-level data was corrected.** `replay_all.py` writes a corrected copy of each message file. Just before each real execution, it adds a cancel for every live order on that side that never appears again in the file and is ahead of the executed order (a better price, or the same price and earlier). In a 10-level file, such an order must have been cancelled out of view. This uses hindsight, so it is a way to measure the cause, not a way to convert data. The corrected replay gives the "exact without the 10-level cause" row.

**How the correction was checked.** `check_10level.py` cuts each 50-level file down to 10 levels the way LOBSTER does. It keeps an event only when its price is within the best 10 price levels on its side, counting levels from the orders known in the file: after the event for a new order, before it for a cancel or execution. Halts are always kept. This drops 20.7%, 5.9% and 2.9% of the events of AAPL, MSFT and SPY. Exact fell from 98.4/88.4/80.1% (AAPL/MSFT/SPY) to 63.7/67.5/68.7%, with the same mismatch types as the real 10-level files: mostly "different price" for AAPL, like GOOG, and mostly "different resting order" for MSFT and SPY, like INTC. The script then applies the same hindsight cancels as `replay_all.py` (1,042, 547 and 2,223 cancels added), which brought them back to 98.3/88.4/80.0%. On the original 50-level files, the correction adds only 0, 8 and 19 cancels and changes nothing.

So for GOOG, about 40 of the 42 missing points are due to having only 10 levels (98.1% exact after the correction). For INTC, about 14.5 of the 27.5 missing points are (87.0% after the correction); the other 13 come from root cause 2, which hits 2.4% of INTC's executions. For MSFT and SPY, none of the gap is due to levels.

**Why the price level decides whether queue order matters.** AAPL and GOOG traded near $580, where one cent is a tiny step. Just before 96% of their executions, the best bid and best ask were 3 or more cents apart (measured once on the corrected files), and the median number of orders resting at the traded price is 1. Usually there is only one order to fill, so priority rarely decides anything, and both match about 98%. MSFT, INTC and SPY traded at $27-135, where one cent is a large step. Just before 88% (SPY), 95% (MSFT) and 97% (INTC) of their executions, the spread was exactly one cent, so orders pile up at the same few prices: a median of 5-11 orders at the traded price, and 16-37 at the 90th percentile. Which order trades then depends entirely on the queue, so every departure from strict time order shows up as a mismatch and starts a cascade through a long queue. How often the exchange departs from time order still differs between these three stocks: 2.4% of INTC's executions (after the correction), 3.1% of MSFT's and 5.6% of SPY's. That is why SPY is lowest at 80.1%.

Run it:

```powershell
cmake --build build
python convert_lobster.py   # reads data\lobster\*_message_50.csv (or a path given as the first argument), writes real.txt and real_expected.csv
python check_real.py        # per-IOC report; always exits with 0
cmd /c "build\ob.exe < real.txt > out_real.txt"   # timings print to stderr

python convert_lobster.py data\lobster\SPY_2012-06-21_34200000_37800000_message_50.csv data\spy   # writes data\spy.txt and data\spy_expected.csv
python check_real.py data\spy
python replay_all.py        # every *_message_*.csv in data\lobster\: the table above, plus the first 3 examples of each mismatch type for stocks below 95%; about a minute
python check_10level.py     # every *_message_50.csv: exact as given, cut to 10 levels, and cut then corrected; files in data\check_10level\
```

`replay_all.py` writes its files to `data\`: `replay_<stock>_<date>_<levels>.txt` and `_expected.csv`, the corrected message file `corrected_<name>.csv` and its replay.

## Market simulator

`sim.cpp` is an agent-based market simulator that drives the `OrderBook` class with random order flow calibrated to one real hour: MSFT on 2012-06-21, 9:30-10:30 (the LOBSTER file from "Five stocks"). It answers two questions: how close a small model with measured parameters gets to the real book and price, and whether the engine's trades on a realistic workload can be checked exactly.

**How it works.** Time is continuous, and orders arrive as Poisson event streams whose rates `calibrate.py` measures from the real hour:

- New limit orders: the side, the distance from the best price on the order's own side, and the size are drawn from measured histograms. Each order also gets a lifetime, and its cancel is put in a priority queue; if the order has traded by then, the cancel simply fails. A new order never crosses the opposite best on arrival (the real data has none): if the drawn distance would cross, the order joins its own best instead.
- Aggressive orders: market orders, with sizes drawn from real aggressive orders (executions grouped by timestamp and side).

`calibrate.py` writes the parameters to `data\calib\<TICKER>.params`, a plain text file that the C++ code reads with `>>`: one `name value` per line, and histograms as `name count v1 w1 v2 w2 ...`. The simulation starts from an empty book, runs 300 simulated seconds of warm-up that are not recorded, then records the requested time. It writes three files: every command in the engine's input format (`_orders.txt`, from the first warm-up command, so the order ids match `ob`), the trades in the format `ob` prints (`_trades.txt`), and the recorded period as a LOBSTER message file (`_message.csv`), so the simulated hour is measured with exactly the same code as the real one. The random generator is `std::mt19937_64` and the same seed gives byte-identical files. The book is sized from the expected number of orders with a safety factor of 2.5; a run that would exceed it stops with a message instead of overrunning the book. A simulated hour plus the warm-up takes about 0.5-0.9 s (see `benchmarks.md`).

**Correctness check.** `sim_check.py` runs the simulator (seed 1, 600 s, with each of the tracked parameter files `tests\sim_MSFT_v4.params` to `tests\sim_MSFT_v8.params`, without and with the market maker: ten runs, because `data\` is not in the repo), feeds its `_orders.txt` to `build\ob.exe` and `build\brute.exe`, and compares their TRADE lines, in order, with the trades the simulator received from the `OrderBook` class. Any difference, or a program that crashes or exits non-zero, fails the check. It runs in both CI jobs, including the one with AddressSanitizer and UndefinedBehaviorSanitizer. In the latest check all ten runs passed; the v6 run without the market maker had 32,509 commands and 1,114 trades, and the v8 run 28,253 commands and 1,436 trades, identical in all three. So the simulator's trades are the engine's own trades, reproduced exactly by the independent brute-force engine; this checks one seeded run on every push, not every possible input.

**Eight versions.** Each version added one thing that the previous validation showed was missing, and every new parameter was measured from the real hour:

1. **v1: constant rates.** Three streams at the hour's average rates (19.4 new orders and 0.61 aggressive orders per second), placement and sizes from histograms, and one lifetime histogram for all orders. About 55 orders queued at the best, against 15-17 in reality, and the mid price hardly moved (10-second std 0.098 ticks against 1.266). The cause: orders that join the best live much shorter lives than orders placed further back (median 0.8 ms against 6-8 s), and v1 gave every order the pooled lifetime.
2. **v2: lifetimes by placement.** Each order's lifetime comes from the histogram of its placement (improves, joins, 1-2, 3-5, 6-20 or more than 20 ticks behind the best), and the no-crossing rule was added. Depth at the best now matched, but the spread was at 1 tick only 71% of the time (real 98%): when a level emptied, nothing refilled the gap quickly.
3. **v3: rates that depend on the book (a queue-reactive model).** New orders arrive at 12.8 per second when the spread is 1 tick and at 336 per second when it is wider, each state with its own placement histogram. Excluding orders that share a timestamp with an execution changes the wide-spread rate only from 336 to 335 per second, so the refill is real and not an artifact of how trades are recorded. Aggressive orders arrive faster, and are smaller, when the queue they hit is short: 1.8 per second per side below 1,000 shares, 0.085 above 8,000, with mean sizes from 294 to 1,912 shares. After every event that changes the book, the waiting times of both streams are redrawn from the new rates, which is valid because exponential waiting times are memoryless; scheduled cancels keep their times. The spread went back to 95% at 1 tick, but gaps opened about three times too often and closed in a random direction.
4. **v4: lifetimes by spread state, and the side that refills a gap.** Lifetimes come from a cell of placement and spread at arrival: an order that joins the best at a 1-tick spread lives a median 628 ms, during a wide spread 0.1 ms. During a wide spread, 91% of new orders come from the side opposite the level that just emptied, and 93% of those join their own best. The spread matched (98.4% at 1 tick) and gaps kept the move as often as in reality (77% against 79%), but the price bounced between two levels: 92% of moves reversed the previous one, against 46%.
5. **v5: orders pulled after price moves.** After each mid-price move at a 1-tick spread, resting orders get extra cancels measured from the real hour: the cancel rate after a move minus the rate of comparable orders at moments with no move for 1 s, in windows of 0-10 ms, 10-100 ms and 100 ms-1 s, by side and distance from the new best. The effect is strong and fast: within a second, 37% of the orders at the best the price moved toward are pulled, and 25% of the old best queue, now 1-2 ticks behind, most of them within 10 ms. In the simulator, each resting order gets one draw per window at every move.
6. **v6: aggressive orders as sliced parent orders.** Real aggressive orders come in bursts on one side: 80% are followed by another on the same side, and 94% of those that follow within 1 ms are on the same side, against 59% and 69% in v5 (`adverse.py`; AAPL and SPY show the same). A burst is a run of same-side aggressive orders less than 100 ms apart, and everything v6 adds was measured from the real hour: burst starts per second of time in each queue bucket at the opposite best (0.54 per side below 1,000 shares down to 0.061 above 8,000), the number of pieces (mean 2.07; 61% single, 1.3% eleven or more, longest 25), the gaps between pieces (median 0.7 ms, p90 22 ms), and the sizes of first and later pieces, which differ clearly (mean 1,192 against 702 shares; KS distance 0.147 with about 1,000 of each). As a check, these numbers imply 0.572 aggressive orders per second, equal to the measured 0.572. The 100 ms threshold was tested with 50 and 200 ms: burst counts and mean lengths change by 4-7% (1,021 / 980 / 915 bursts, mean length 1.98 / 2.07 / 2.21), so the choice matters little. In the simulator a parent order arrives at its state-dependent rate, draws its number of pieces and fires them as market orders on the same side after the drawn gaps, even if the book has changed; a piece is skipped if the opposite side is empty. Burst lengths now match the real ones within their errors, and the move against a resting order 1 s after it trades rose from 0.34 to 0.65 ticks (real 0.89). But the book became quiet: with aggression in clumps the best level empties less often, so there are fewer wide spreads (where new orders arrive at 336 per second) and fewer pulls after moves, and the price moved 245 times per hour against 480.
7. **v7: first-piece size by queue, and re-placement of pulled orders (a negative result).** First pieces draw their size from the queue bucket they hit (mean 347 shares below 1,000 up to 1,844 above 8,000). Re-placement had to be inferred, because LOBSTER does not link a cancel to a later new order: after a full cancel 0-2 ticks behind the best, look for the first new order on the same side with the same size, and compare with the same search after 5 random moments per cancel. The effect is large and fast: 43% of cancels within 1 s after a price move and 57% of other cancels are followed by such an order within 1 ms, against about 0.1% by chance (55.5% and 63.9% within 1 s), and 73% and 88% of the re-placed orders join the best. AAPL and SPY show the same. Many matches have the same timestamp or follow within microseconds, which fits how LOBSTER records an exchange's order replace (a delete plus an add). In the simulator, after such a cancel, the order comes back with the measured probability, delay and placement. The price froze: 1.6 moves per hour, a 10-second std of 0.05 ticks, 92 orders at the best against 17. The cause is double counting. The re-placed orders are already part of the measured new-order stream (about 30,000 of the hour's 70,000 new orders), and v7 kept that stream and added about 50,000 re-placements per hour on top. With about 60% of pulled orders back at the best within a millisecond, the queue at the best grew about fivefold, aggressive orders (which are rarer when queues are deep) could no longer empty it, and the price stopped moving. The lesson: a mechanism inferred from the same data that calibrated an existing stream has to be taken out of that stream before it is added as a process of its own. The v7 code stays in `sim.cpp`; parameter files without its lines behave exactly as before.
8. **v8: an order replace is one order moving.** In LOBSTER a Nasdaq order replace appears as a full delete (type 3) followed by a new order (type 1) with a new id, and nothing links the two. v7 found these pairs and added them on top of the streams that already contained them; v8 takes them out first. A replace pair is a full delete followed by a new order on the same side with the same size within a pairing window, matched first in, first out for each side and size. The window rule was fixed before any v8 simulation: v7's windows from the first one onward, as long as the random-moment baseline explains at most 10% of the matches in both groups of cancels. That gives 10 ms for MSFT and AAPL and 1 ms for SPY. Every message then falls into exactly one category (genuine new order, move, partial cancel, final cancel or execution), and a flow budget checks the split: raw new orders = genuine new orders + moves, and raw full deletes = final cancels + moves. The budget adds up exactly on all three stocks. MSFT has 34,014 pairs, 48.6% of its new orders and 53.5% of its full deletes: 19.43 new orders per second = 9.98 genuine + 9.45 moves, and 17.65 full deletes per second = 8.20 final cancels + 9.45 moves. The delete-to-add delay has a median of 0.1 ms (p90 1.7 ms); 47.8% of moves keep their price and 64% go to the best; of the orders that move, 51% move more than once (longest chain 173). AAPL has 18,598 pairs (42.0% of new orders, window 10 ms), SPY 343,458 (59.9%, window 1 ms).

   Everything is then recalibrated on the cleaned stream. Genuine new orders keep v4's structure (rates by spread state, placement with the gap-refill side rule, sizes) at about half the old rate: 7.6 per second at a 1-tick spread and 113 at a wider one, against 12.8 and 336. A resting order's life is a sequence of segments, each ending in a move, a final cancel or an execution; the move and the final cancel are competing risks, measured per segment by placement and spread state at the segment start as the probability that the next event is a move and a time-to-event histogram for each. For example, an order that joins the best at a 1-tick spread moves next with probability 28.9% (median 429 ms), otherwise it is cancelled (median 704 ms); during a wide spread a joining order moves with probability 79.6% after a median 0.1 ms. A move draws its new place from a histogram by spread state and distance from the best, and starts a new segment. v5's pulls after price moves are measured again, against the same no-move baseline, as extra moves and extra final cancels: at the best the price moved toward, 11.1% extra moves and 28.6% extra final cancels within 1 s, against 36.6% extra cancels when every full delete counted as a cancel. v6's bursts and v7's first-piece size by queue are kept. In the simulator a move is a `MODIFY` to the drawn price with the remaining size; a move that would cross goes to its own best instead. It is written to `_message.csv` as LOBSTER records it: a delete and an add with a new id at the same timestamp, and `calibrate.py` tracks the book through it.

   *Queue priority.* The engine's `MODIFY` keeps an order's place when the price is unchanged and the size does not grow, but a Nasdaq replace is a delete plus a new add, so the order goes to the back of the queue. The first v8 validation used `MODIFY` as it is, so moves to the same price (58% (24,509 of 42,138) of the simulated moves in seed 1, 47.8% of the real ones) kept their place. The fix writes a same-price move as two `MODIFY` commands: first to the size plus 1, which puts the order at the back of its level, then back to its size, which keeps that place. `ob` and `brute` apply both, so `sim_check.py` stays exact, and v4-v7 give byte-identical output. Before / after the fix (20 seeds): spread at 1 tick 98.69% / 98.56%, 10-second std 0.815 / 0.848, 1-second move against resting orders 0.523 / 0.566, price moves per hour 275 / 303, reversals 68.09% / 68.72%, orders at the best bid 15.3 / 14.35. The tables below are after the fix.

   *A change made after one trial run.* The first v8 code merged sparse segment cells until each had at least 100 moves and 100 final cancels. One trial (seed 1) gave 941 price moves per hour and 94% reversals. The rule had merged the 396 segments that improve the best during a wide spread into the 20,939 that join it, which are dominated by re-pegging (move probability 79.6%, median 0.1 ms), so orders that closed a gap moved away within 0.1 ms and reopened it. It was replaced by the rule v4-v6 use for lifetime cells (at least 100 segments in total), which keeps the improve cell on its own (move probability 21.5%, median time to cancel 774 ms). No other run was made before the validation. It is a choice of cell structure, not a fit to a target, but it was made after seeing one simulated result.

   *Results.* Removing the double counting fixes the book more than the price. Depth at the best is now close to real (14.35 orders and 7,716 shares at the best bid, against 17 and 7,300; v6 20.2 and 9,876), the move at the moment of a trade falls from 0.421 to 0.275 ticks (real 0.218), the best quote is emptied by a cancel or move 201 times per hour against v6's 236 (real 80), reversals fall from 73.5% to 68.7%, and the price moves 303 times per hour against 245. But the 1-second move against a resting order falls from 0.651 to 0.566 (real 0.888): v6's larger value came largely from its too-large jump at 0 s, which v8 removes, while the move in the following second is still less than half the real one (0.291 ticks from 0 s to 1 s, v6 0.230, real 0.670).

**Main version: v6. The simulator is frozen.** `data\calib\MSFT.params`, which `calibrate.py` writes, is v6, and it stays the main version. v8 is kept as the robustness market for the market-maker experiments: a second market, built differently from v6, on which every market-maker result is repeated, so that a result that holds on v6 but not on v8 is known to depend on how the market is modelled. Every version stays reproducible from its own file, selected by name: `data\calib\MSFT_v4.params`, `MSFT_v5.params`, `MSFT_v6.params` (the same as `MSFT.params`), `MSFT_v7.params` and `MSFT_v8.params` (`calibrate.py` also writes `<TICKER>_v7.params` and `<TICKER>_v8.params`), with tracked copies in `tests\`.

**Acceptance rule.** The first two parts were fixed before the v3 run and not changed afterwards; v1 and v2 are scored against them in hindsight. (1) The spread must be at 1 tick at least 90% of the time, and (2) the 10-second mid-price std must be within a factor of 2 of the real value. Two parts were added later, each fixed before the run it judged: (3) before v6, the move of the mid against a resting order 1 s after it trades must be between 0.59 and 1.34 ticks (real 0.89); (4) before v7, the price must move between 236 and 944 times per hour. Part 4's bounds were set around 472, the real number of moves in the 3,540 s after `calibrate.py`'s 60 s warm-up; `validate.py` reports moves per hour, 472 × 3,600 / 3,540 = 480. Only v5's verdict depends on this detail. v8 was judged by the same four parts, fixed before its run, with part 4 stated as 240-960 moves per hour (the same band around the per-hour value, 480), and by a decision rule: v8 becomes the main version only if it passes all four parts and is closer to real than v6 on at least two of the share of moves that reverse, the price moves per hour and the 1-second move against resting orders. No parameter was tuned to hit a target: everything a version added is a measured quantity, and bucket edges and time windows were chosen for sample size before the run that used them.

**Validation.** `validate.py` runs 20 simulated hours (seeds 1-20, 3,600 s each after the warm-up), measures each one with `calibrate.py`'s code, and compares them with the real hour (after the 60 s that `calibrate.py` skips at the start). Mean ± standard error across the 20 seeds:

| Statistic | Real | v1 | v2 | v3 | v4 | v5 | v6 | v7 | v8 |
|---|---|---|---|---|---|---|---|---|---|
| Spread at 1 tick (share of time) | 98.02% | 98.04% ± 0.35% | 70.56% ± 1.54% | 94.59% ± 0.10% | 98.38% ± 0.07% | 95.48% ± 0.22% | 98.47% ± 0.14% | 99.99% ± 0.00% | 98.56% ± 0.07% |
| Spread mean (ticks) | 1.020 | 1.042 ± 0.011 | 1.571 ± 0.050 | 1.054 ± 0.001 | 1.017 ± 0.001 | 1.053 ± 0.003 | 1.028 ± 0.003 | 1.000 ± 0.000 | 1.020 ± 0.001 |
| Mid-price std over 1 s (ticks) | 0.387 | 0.033 ± 0.005 | 0.131 ± 0.003 | 0.322 ± 0.003 | 0.205 ± 0.004 | 0.364 ± 0.010 | 0.294 ± 0.018 | 0.016 ± 0.004 | 0.295 ± 0.009 |
| Mid-price std over 10 s (ticks) | 1.266 | 0.098 ± 0.014 | 0.364 ± 0.009 | 0.570 ± 0.004 | 0.457 ± 0.009 | 0.961 ± 0.028 | 0.809 ± 0.060 | 0.051 ± 0.011 | 0.848 ± 0.026 |
| Ratio of 10 s to 1 s std | 3.270 | 2.991 ± 0.065 | - | 1.770 ± 0.010 | 2.234 ± 0.031 | 2.637 ± 0.023 | 2.719 ± 0.054 | 3.175 ± 0.017 | 2.881 ± 0.039 |
| Orders at the best bid, median | 17 | 55.65 ± 0.84 | 15.05 ± 0.15 | 22.40 ± 1.16 | 20.05 ± 0.29 | 11.40 ± 0.42 | 20.20 ± 0.52 | 91.60 ± 1.37 | 14.35 ± 0.37 |
| Quantity at the best bid, median | 7,300 | 27,143 ± 393 | 7,177 ± 79 | 11,100 ± 443 | 10,027 ± 157 | 5,812 ± 238 | 9,876 ± 302 | 45,157 ± 700 | 7,716 ± 191 |
| Orders queued at the traded price, median | 6 | 52.35 ± 0.50 | 13.00 ± 0.15 | 4.25 ± 0.10 | 9.25 ± 0.23 | 4.20 ± 0.09 | 9.70 ± 0.46 | 83.70 ± 1.13 | 7.05 ± 0.19 |
| Gaps opened by an execution where the price keeps the move | 78.81% | 60.71% ± 6.65% | - | 50.44% ± 0.41% | 77.14% ± 0.56% | 77.58% ± 0.39% | 80.47% ± 0.78% | 78.21% ± 8.31% | 81.97% ± 0.60% |
| Price moves per hour (at a 1-tick spread) | 480 | - | - | - | - | 952 ± 47 | 245 ± 21 | 1.6 ± 0.5 | 303 ± 13 |
| Price moves that reverse the previous move | 46.28% | 68.85% ± 8.91% | - | 99.14% ± 0.09% | 91.54% ± 0.43% | 77.21% ± 0.27% | 73.51% ± 0.57% | 64.38% ± 11.36% | 68.72% ± 0.69% |
| Quantity at the opposite best right after a move, median | 5,900 | 14,339 ± 1,830 | - | 34,389 ± 637 | 9,729 ± 215 | 2,090 ± 29 | 2,218 ± 82 | 8,305 ± 1,287 | 3,251 ± 83 |
| Mid move against a resting order 1 s after it trades (ticks) | 0.888 | - | - | - | 0.282 ± 0.012 | 0.344 ± 0.012 | 0.651 ± 0.057 | 0.034 ± 0.009 | 0.566 ± 0.026 |
| New limit orders per second | 19.43 | 19.26 ± 0.02 | 19.43 ± 0.02 | 30.25 ± 0.30 | 18.01 ± 0.21 | 27.32 ± 0.70 | 17.75 ± 0.47 | 26.66 ± 0.05 | 18.58 ± 0.27 |
| Executions per second | 1.822 | 2.029 ± 0.009 | 1.682 ± 0.010 | 1.959 ± 0.021 | 1.418 ± 0.027 | 1.970 ± 0.050 | 1.283 ± 0.052 | 0.888 ± 0.016 | 1.524 ± 0.032 |
| **Passes parts 1-2 of the rule** | | no: 10 s std 12.9x too small | no: spread 71%, 10 s std 3.5x too small | no: 10 s std 2.2x too small | no: 10 s std 2.8x too small | **yes**: 95.5%, 10 s std within 1.32x | **yes**: 98.5%, 10 s std within 1.56x | no: 10 s std 25x too small | **yes**: 98.6%, 10 s std within 1.49x |

The full four-part rule, for the versions it was written for (the 1-second move is the real hour's 0.888 ± 0.065, with a jackknife standard error over 300 s blocks):

| Rule part | Real | v5 | v6 | v7 | v8 |
|---|---|---|---|---|---|
| (1) Spread at 1 tick at least 90% of the time | 98.0% | yes: 95.5% | yes: 98.5% | yes: 99.99% | yes: 98.6% |
| (2) 10-second mid std within a factor of 2 of real (0.633-2.532) | 1.266 | yes: 0.961 | yes: 0.809 | no: 0.051 | yes: 0.848 |
| (3) Move against a resting order 1 s after it trades, 0.59-1.34 ticks | 0.888 | no: 0.344 | yes: 0.651 | no: 0.034 | **no: 0.566** |
| (4) Price moves per hour, 236-944 | 480 (472 in 3,540 s) | borderline: 952 per hour fails, 936 in 3,540 s would pass | yes: 245 | no: 1.6 | yes: 303 |
| **All four parts** | | no | **yes** | no | no |

The rows with "-" were added to `validate.py` after the versions with "-" were measured (v4's 1-second move was measured later with the same code; v1-v3 were not re-run). v2 is not in the git history on its own (it was committed together with v3), so they could not be measured for it; v1 and v3 were rebuilt from their commits, reproduced all their earlier numbers exactly, and were measured then. v1's values in those rows have large errors because its price rarely moves. The full tables, with every statistic, are in `benchmarks.md`.

**Verdict on v8.** v8 passes parts 1, 2 and 4 and fails part 3 (0.566 against a lower bound of 0.59). It is closer to real than v6 on two of the three decision statistics, the share of moves that reverse (68.7% against 73.5%, real 46.3%) and the price moves per hour (303 against 245, real 480), and further on the third (the 1-second move, 0.566 against 0.651, real 0.888). It fails part 3, so v6 stays the main version, as the rule fixed before the run says.

**What v5 does not show.** v5 passes the rule, but partly because two errors offset each other. Its price moves about twice as often as the real one (946-1,062 moves per hour in seeds 1-3, against 472) and reverses the previous move 77% of the time, against 46%: a price that moves too often but keeps undoing its moves happens to end up with roughly the right 10-second std. The likely missing mechanism is re-placement. A real trader who pulls an order after a move usually puts it back at the new price, so liquidity follows the price; in the simulator, a pulled order is simply gone. That thins the levels next to the best (the opposite best right after a move holds 2,090 shares against 5,900), cancels empty the best level far more often than in reality (876 times in seed 1's hour, against 79), and each extra gap brings a burst of refill orders (27 new orders per second against 19.4). v7 measured re-placement and showed how not to add it (see above).

**What v6 does not show.** v6 passes all four parts, but parts 2-4 narrowly (10-second std 0.809 against a lower bound of 0.633; 1-second move 0.651 ± 0.057 against 0.59; 245 moves per hour against 236). Its price now moves too rarely, about half as often as the real one, and still reverses 73.5% of its moves against 46%, so the missing re-placement still shows. The book is deeper than the real one (9,876 shares at the best bid against 7,300). Pieces' sizes do not depend on the queue they hit, so large first pieces sweep small queues at once: the move at the moment of a trade is 0.42 ticks against 0.22, and the move in the following second, after an execution that another same-side order follows, is less than half the real one (0.38 against 0.88 ticks), so part 3 passes partly for the wrong reason. Within a burst the pieces are too one-sided (99% of next orders within 10 ms on the same side, against 92-94%), and same-side clustering from 100 ms to 1 s is missing (54.5% against 74.6%). The model is also calibrated and validated on one stock and one hour of 2012 (MSFT); `calibrate.py` writes parameter files for AAPL and SPY too, but they have not been validated.

**What v8 does not show.** The largest remaining gap is the drift after a trade. After an execution that no other same-side aggressive order follows within 1 s, the real mid still moves 0.29 ticks against the resting order in the next second; v8 moves 0.06 (0.05 before the priority fix) (v6 0.02). Neither version has a mechanism for it: in both, the price moves after a trade only when more aggressive orders or cancels empty the level, and the real hour suggests that quotes also follow information that is not in this book. The price still moves too rarely (303 times per hour against 480), mainly because executions open too few moves (174 per hour against 431; 1.52 executions per second against 1.82), while cancels and moves still open too many (129 against 49). Reversals are 68.7% against 46.3%, and the mid is unchanged over 10 s 77% of the time against 49%. Moves happen at once in the simulator, while real ones take a median 0.1 ms. And during wide spreads, when many orders of the same size are re-pegged within microseconds, first-in-first-out pairing may match a delete with the wrong add; this changes which order moved, not the counts.

Run it:

```powershell
cmake --build build
python calibrate.py              # reads data\lobster\*_message_50.csv; writes data\calib\<TICKER>.json (statistics), <TICKER>.params (simulator input, main version v6), <TICKER>_v7.params and <TICKER>_v8.params
# every version is kept by name: data\calib\MSFT_v4.params, MSFT_v5.params, MSFT_v6.params (= MSFT.params), MSFT_v7.params, MSFT_v8.params (tracked copies in tests\)
mkdir data\sim                   # once; the simulator does not create folders
.\build\sim.exe data\calib\MSFT_v6.params 1 3600 data\sim\run   # <params file> <seed> <seconds> <out prefix>: writes run_orders.txt, run_trades.txt, run_message.csv
python validate.py MSFT 20 --params data\calib\MSFT_v6.params   # 20 seeds against the real hour; writes data\sim\validation_MSFT_v6.txt
python validate.py MSFT 20 --params data\calib\MSFT_v8.params   # the same for another version (without --params: data\calib\MSFT.params, v6)
python adverse.py MSFT --sim v5=data\calib\MSFT_v5.params --sim v6=data\calib\MSFT_v6.params --sim v8=data\calib\MSFT_v8.params   # mid move against resting orders after trades, its causes, and clustering of aggressive orders; writes data\sim\adverse_MSFT.txt
python adverse.py AAPL           # real hour only
python sim_check.py              # ob and brute must reproduce the simulator's trades exactly; exits with 1 otherwise
```

## Performance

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

**Finding 9: on real order flow, the engine works through an hour of AAPL in about 11 ms.** `real.txt` (the replay in "Replaying a real trading day") and `big.txt` were run interleaved in one session, 5 rounds of each, after `cmake --build build`:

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

**Finding 10: an hour of SPY, 1.15 million real events, matches in 0.14 s (~8.3M ops/sec).** The replay files of all five stocks from "Five stocks" (written by `replay_all.py`) and `big.txt` were run interleaved in one session, 5 rounds of all six, after `cmake --build build` (up to date):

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

**Lessons from measurement bugs.** Two bugs affected earlier numbers and are corrected above. (1) Cancel percentiles were indexed with the order count instead of the cancel count, so they read unwritten memory and showed 0 µs. (2) The duplicate-insertion bug in Testing item 6 made one version's P99.9 look like 6.3 µs; with the bug fixed it is 2.3 µs. Both were found by distrusting numbers that looked too good or unexplained, and checking them against the reference engine.

## Limitations and next steps

- Single-threaded, mostly synthetic random data (Findings 9 and 10 use real order flow), one machine. The numbers show relative improvements, not exchange-grade guarantees.
- The real-data replay covers five stocks on one day in 2012: one hour each of AAPL, MSFT and SPY, and the full day of GOOG and INTC, the last two with only 10 levels. It is a small sample of real order flow, not a general result.
- The 10-level correction in "Five stocks" uses hindsight (an order never seen again must have been cancelled out of view). It measures how much the missing levels cost, but it is not a way to convert data. Its check (`check_10level.py`) counts price levels only from orders known in the file, so orders placed before 9:30 are left out of the level count.
- The replay ignores timestamps: lines are processed back to back, so it measures how fast the engine works through the events, not its behaviour under real arrival times and bursts.
- Hidden orders are not modelled: hidden executions (2,201 in the AAPL hour; the other stocks are in "Five stocks") are skipped, and the engine has no hidden or reserve order type, so hidden liquidity never takes part in matching.
- Prices are limited to 0.01-10,000.00, because each side is an array of 1,000,001 levels (8 MB per side). Moving the best price past empty levels costs one step per empty level, which is cheap here but would hurt with sparse, wide books.
- Clock resolution is about 100 ns, so sub-microsecond latencies are approximate.
- All trades are kept in memory and printed at the end. A real engine would stream them out.
- A FOK order counts the available quantity before trading, walking one price slot at a time from the best opposite price toward its limit, including empty slots, and visiting every resting order on the way. On a wide or sparse book this costs O(price levels + orders) per FOK, even for a FOK that is then killed.
- Capacity is reserved from the known input size: the trades vector, the node pool (one slot per valid order) and `loc` (one entry per order id). A live system would pre-allocate for expected peak load at startup. `loc` also grows by 4 bytes for every id ever assigned, resting or not, so a long-running system would need to reuse ids or map them into a bounded range.
- Few generated MODIFYs hit a resting order: in one sample, only about 21% of valid MODIFY lines targeted an order still in the book, and the rest took the "Modify failed" path. The stress test therefore exercises the keep-place and re-entry paths less than the line mix suggests; the fixed tests cover each of them directly.
- The synthetic benchmark inputs contain no IOC, FOK or MODIFY lines. The real-data replay in Finding 9 measures MODIFY latency (469 modifies, all lowering the quantity at the same price, so all on the keep-place path) and includes its 4,055 IOC lines in the order latencies. IOC latency on its own, FOK, and modifies that re-enter the book have not been measured.
- Market simulator: frozen, with v6 as the main version and v8 as the robustness market for the market-maker experiments. The largest gap left: after an execution that no other same-side aggressive order follows within 1 s, the real mid still drifts 0.29 ticks against the resting order in the next second, against 0.06 (0.05 before the priority fix) in v8 and 0.02 in v6, and neither version has a mechanism for it. Both also move the price too rarely (v6 245 and v8 303 times per hour, against 480) and reverse too many moves (73.5% and 68.7%, against 46%), and the simulator is calibrated and validated on one stock and one hour only.
- Known quirk: the engine is now the `OrderBook` class, but `main.cpp` still keeps its parsed commands and output messages in global vectors (`commands`, `msgs`), and `brute.cpp` keeps its whole book in globals.
- Next: a bitmap to skip empty price levels quickly (it would also speed up the FOK count); a cycle-counter timer for sub-100 ns resolution; a benchmark workload with IOC, FOK and MODIFY lines; market-maker experiments on the frozen simulator, run on v6 and repeated on v8 (see "Market simulator").