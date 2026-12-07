# Replaying a real trading day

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

## Five stocks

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

![Exact replays and executions on the oldest live order, five stocks](figures/fig2_replay.png)

Compare the two bars of each stock: where fewer real executions hit the oldest live order (MSFT, SPY, INTC after the correction), fewer IOCs replay exactly, because each skipped order starts a cascade of mismatches through the queue (below).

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

## Limitations

- The real-data replay covers five stocks on one day in 2012: one hour each of AAPL, MSFT and SPY, and the full day of GOOG and INTC, the last two with only 10 levels. It is a small sample of real order flow, not a general result.
- The 10-level correction in "Five stocks" uses hindsight (an order never seen again must have been cancelled out of view). It measures how much the missing levels cost, but it is not a way to convert data. Its check (`check_10level.py`) counts price levels only from orders known in the file, so orders placed before 9:30 are left out of the level count.
- The replay ignores timestamps: lines are processed back to back, so it measures how fast the engine works through the events, not its behaviour under real arrival times and bursts.
- Hidden orders are not modelled: hidden executions (2,201 in the AAPL hour; the other stocks are in "Five stocks") are skipped, and the engine has no hidden or reserve order type, so hidden liquidity never takes part in matching.
