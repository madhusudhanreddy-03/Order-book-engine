# Limit Order Book Matching Engine (C++)
![CI](https://github.com/madhusudhanreddy-03/Order-book-engine/actions/workflows/ci.yml/badge.svg)

A single-threaded limit order book and matching engine in C++17 with price-time priority, limit and market orders (optionally IOC or FOK), cancels and modifies. It matches about 6.6 million operations per second on a synthetic workload and an hour of real SPY order flow (1.15 million events) in 0.14 s. It is checked against an independently written brute-force engine, replayed against real Nasdaq order flow for five stocks and compared with the trades that actually happened. It also drives an agent-based market simulator calibrated to one real hour of MSFT, which is used to study a market maker under exact accounting and real 2012 Nasdaq fees.

## What makes this project different

- **Verified, not just tested.** `brute.cpp` is a second engine that scans every resting order for every command and shares no matching code with the engine. Randomized differential tests compare the two on 1000 seeded 300-line inputs, and a planted bug for each feature confirmed that the test catches it. [Testing](docs/testing.md#testing)
- **Replayed against real exchange data.** LOBSTER message files for AAPL, MSFT, SPY, GOOG and INTC (Nasdaq, 2012-06-21) are turned into engine input, and every execution is compared with the real trade. Where they differ, the cause is traced in the data. [Real data](docs/real-data.md)
- **A simulator judged by rules fixed in advance.** Every parameter of the market simulator is measured from the real MSFT hour. Each version is judged by an acceptance rule written before its runs, and the negative results stay documented: v7 froze the price through double counting, and v8 failed the rule, so v6 stayed the main version. [Simulator](docs/simulator.md#market-simulator)
- **Market-making research with exact accounting and real fees.** Money is counted in integer units of $0.0001, and `sim_check.py` checks that cash + inventory × mid = profit in every row. Fees and rebates are Nasdaq's 2012 levels from its SEC fee filings. [Market maker](docs/market-maker.md#fees-and-rebates)
- **Every result over 60 seeds, with standard errors.** Market-maker results are means of 60 one-hour seeds with standard errors and paired differences, and each is repeated on a second, differently built market (v8) to show which conclusions depend on the model. [Results](docs/market-maker.md#results)
- **CI with sanitizers.** Every push builds on Linux and runs the fixed tests, the stress test and a check that `ob` and `brute` reproduce the simulator's trades exactly, once plainly and once under AddressSanitizer and UndefinedBehaviorSanitizer. [Testing](docs/testing.md#testing)
- **Reproducible from scripts.** Seeded runs give byte-identical output, every table comes from a script, and every figure is redrawn from saved results by `make_figures.py`, which can also check each plotted number against the docs. [Build, test and reproduce](#build-test-and-reproduce)

## Headline numbers

Engine timings: one laptop (AMD Ryzen 7 7435HS, g++ `-O2`, Windows), single-threaded, median of 5 runs ([setup and method](docs/design.md#performance)). Market-maker profits are dollars per simulated hour, mean ± standard error over 60 seeds.

| Measure | Result | Details |
|---|---|---|
| Throughput, synthetic 1M-line workload (`big.txt`) | ~5.42M orders/sec (~6.6M ops/sec), matching 0.152 s | [Results](docs/design.md#results) |
| Throughput, real SPY hour (1,153,282 lines) | ~4.38M orders/sec (~8.33M ops/sec), matching 0.1385 s | [Finding 10](docs/design.md#results) |
| Order latency P50 / P99 / P99.9 | 0.1 / 0.3 / 0.6 µs (`big.txt`), 0.1 / 0.1 / 0.3 µs (SPY hour) | [Finding 10](docs/design.md#results) |
| Cancel from 10,000-deep price levels, P50 | 43.9 µs with a linear search, 0.5 µs with a saved position (~88x); 0.1 µs in the current engine | [Finding 2](docs/design.md#results) |
| Real IOCs replayed exactly (same resting order, quantity and price) | AAPL 98.4%, MSFT 88.4%, SPY 80.1%, INTC 72.5%, GOOG 58.2% | [Five stocks](docs/real-data.md#five-stocks) |
| Same, after correcting the 10-level files | GOOG 98.1%, INTC 87.0% | [Five stocks](docs/real-data.md#five-stocks) |
| Correctness checks | 31 fixed tests; 1000 random inputs against the brute-force engine; 17 simulator runs reproduced exactly by `ob` and `brute`; sanitizers in CI | [Testing](docs/testing.md#testing) |
| Market simulator | 8 versions; v6 passes all four parts of the acceptance rule (20 seeds) | [Simulator](docs/simulator.md#market-simulator) |
| Market maker, baseline net profit | $91.29 ± 3.07 (v6), $39.09 ± 5.90 (v8); the rebate is $65.98 of v6's profit | [Main findings](docs/market-maker.md#main-findings) |
| Speed race, 0 ms against 1 ms | the faster market maker earns $4.54 ± 1.17 (v6) and $8.08 ± 1.59 (v8) more | [Competition](docs/market-maker.md#results-in-plain-words-retreat-mode) |

## Architecture

```mermaid
flowchart LR
    GEN["gen.cpp, gen_deep.cpp<br/>seeded random workloads"]
    LOB["LOBSTER message files<br/>AAPL, MSFT, SPY, GOOG, INTC"]
    CONV["Real-data replay<br/>convert_lobster.py, check_real.py,<br/>replay_all.py, check_10level.py"]
    CAL["calibrate.py<br/>parameter files v4-v8"]
    BOOK["OrderBook class<br/>orderbook.h, orderbook.cpp"]
    MAIN["main.cpp<br/>file replay and timing"]
    BRUTE["brute.cpp<br/>brute-force reference engine"]
    SIM["sim.cpp<br/>background traders and<br/>up to two market makers"]
    CHECKS["Checks<br/>run_tests.py, stress.py, sim_check.py,<br/>CI with ASan and UBSan"]
    STUDY["Validation and experiments<br/>validate.py, adverse.py, informed.py,<br/>mm_experiments.py, mm_ablation.py, mm_compete.py"]
    FIGS["make_figures.py<br/>docs/figures"]

    GEN --> MAIN
    GEN --> BRUTE
    LOB --> CONV
    CONV --> MAIN
    LOB --> CAL
    CAL --> SIM
    BOOK --> MAIN
    BOOK --> SIM
    MAIN --> CHECKS
    BRUTE --> CHECKS
    SIM -->|orders and trades| CHECKS
    SIM --> STUDY
    STUDY --> FIGS
```

- **Engine** (`orderbook.h`, `orderbook.cpp`): the `OrderBook` class, with one array slot per price, a preallocated node pool, and cancel lookup by an array indexed by order id. [Design](docs/design.md#design)
- **File replay** (`main.cpp`): reads commands, times matching per operation, prints trades and the book. [Input and output format](docs/design.md#input-and-output-format)
- **Brute-force reference** (`brute.cpp`): the same input and output format, the simplest possible method, no shared matching code. [Testing](docs/testing.md#testing)
- **Generators** (`gen.cpp`, `gen_deep.cpp`): seeded random inputs for the stress test and benchmarks, and the deep-book cancel workload. [Testing](docs/testing.md#testing)
- **Real-data replay** (`convert_lobster.py`, `check_real.py`, `replay_all.py`, `check_10level.py`): LOBSTER message files to engine input, then the engine's trades against the real ones. [Real data](docs/real-data.md)
- **Calibration** (`calibrate.py`): measures the real hour's order flow and writes the simulator's parameter files, one per version. [Simulator](docs/simulator.md#market-simulator)
- **Market simulator** (`sim.cpp`): Poisson order flow driving the `OrderBook` class, with an optional market maker (`mm=1`) and a second, competing one (`mm2=1`). [Simulator](docs/simulator.md), [Market maker](docs/market-maker.md)
- **Checks** (`run_tests.py`, `stress.py`, `sim_check.py`, `.github/workflows/ci.yml`): fixed tests, the randomized differential test, exact reproduction of the simulator's trades and accounting, and CI with sanitizers. [Testing](docs/testing.md#testing)
- **Experiments and figures** (`validate.py`, `adverse.py`, `informed.py`, `mm_experiments.py`, `mm_ablation.py`, `mm_compete.py`, `make_figures.py`): simulator validation, market-maker experiments and the figures below.

## Key findings

### Engine

**Removing allocation and hashing from the hot path gave the largest gains.** A preallocated node pool and an array indexed by order id made matching ~1.70x faster on the normal workload and ~3.08x on the deep book. [Findings 6-7](docs/design.md#results)

![Matching throughput after each optimization step](docs/figures/fig1_throughput.png)

**Saving each order's position made deep-book cancels ~88x faster** at P50 (43.9 → 0.5 µs). [Finding 2](docs/design.md#results)

**Printing inside the timed loop caused the cancel tail.** Printing after matching cut cancel P99.9 from 36.4 to 2.0 µs. [Finding 5](docs/design.md#results)

**One field can cost 5%.** An `int` grew the hot-path `Command` record from 40 to 48 bytes and slowed matching by about 5%; moving it into existing padding brought it back to 40. [The padding lesson](docs/design.md#results)

**Real order flow is no harder than synthetic.** The SPY hour's 1.15 million events match in 0.14 s, and throughput is about 8M ops/sec on all five stocks. [Finding 10](docs/design.md#results)

### Real data

**On the real AAPL hour, 98.4% of IOCs match the real trade exactly.** The rest start where the exchange filled a newer order before an older one, which strict price-time priority cannot do. [Real data](docs/real-data.md#replaying-a-real-trading-day)

**10-level files lose cancels that happen out of view.** A hindsight correction lifts GOOG from 58.2% to 98.1% exact and INTC from 72.5% to 87.0%. [Five stocks](docs/real-data.md#five-stocks)

**Queue order decides the match only when one cent is a large step.** At $27-135 the spread was one cent before 88-97% of executions, and a median of 5-11 orders waited at the traded price, so every departure from time order shows up. That is why SPY is lowest at 80.1%. [Five stocks](docs/real-data.md#five-stocks)

![Real-data replay: exact matches and executions on the oldest order](docs/figures/fig2_replay.png)

### Simulator

**Only v6 passes all four parts of the acceptance rule.** Each of eight versions added one measured mechanism. v7 is a documented negative result (double counting froze the price at 1.6 moves per hour), and v8 is closer to real on reversals and price moves but fails part 3 (0.566 against 0.59), so v6 stays the main version. [Market simulator](docs/simulator.md#market-simulator)

![Simulator versions v1-v8: key statistics as a ratio to the real hour](docs/figures/fig9_versions.png)

**Real aggressive orders come in same-side bursts.** 80% are followed by another on the same side, and 94% of those that follow within 1 ms are on the same side. v6 models them as sliced parent orders and matches the burst lengths, but it clusters too strongly below 100 ms and too little from 100 ms to 1 s (54.5% against 74.6%). [Market simulator](docs/simulator.md#market-simulator)

![Probability that the next aggressive order is on the same side, real MSFT vs v5 and v6](docs/figures/fig10_clustering.png)

**The largest gap left is the drift after a trade.** 1 s after an execution the real mid has moved 0.888 ticks against the resting order, v6 0.651 and v8 0.566. After executions that no same-side order follows, the real mid still drifts 0.29 ticks, against 0.06 on v8 and 0.02 on v6, and neither version has a mechanism for it. [What v8 does not show](docs/simulator.md#market-simulator)

![Mid move against resting orders after an execution: real MSFT vs v5, v6 and v8](docs/figures/fig3_adverse.png)

**Informed flow is a bounded stress test, not a fit.** No setting could reach the unexplained drift (by construction), so the informed share was bounded instead, at f_max = 0.8. [Stress test](docs/simulator.md#stress-test-layer-informed-flow)

### Market making

**Most of the profit is the rebate.** At the baseline the rebate is $65.98 of v6's $91.29. On v8 the trading itself loses $50.12 an hour, and the $89.22 rebate turns that into a $39.09 profit. [Main findings](docs/market-maker.md#main-findings)

**Quote at the touch, unless the flow is informed.** Offset 0 beats offsets 1-3 on both markets; as informed flow grows the best offset widens to 2-3 ticks at f = 0.8. [Main findings](docs/market-maker.md#main-findings)

![Market maker: net profit against quote offset under informed flow](docs/figures/fig5_offset_informed.png)

**Eager vs patient depends on the market model.** On v6 eager quoting wins by $47-50 an hour; on v8 patient tol 2 wins by $18.10 ± 7.29. Switching v8's parts off one at a time traces this mainly to v8's pulls after price moves. [Ablation](docs/market-maker.md#eager-vs-patient-what-drives-the-difference)

**The faster market maker wins every speed race**, by about twice as much on v8, while alone, latency costs nothing detectable in retreat mode. [Competition](docs/market-maker.md#results-in-plain-words-retreat-mode)

![Two market makers: speed race](docs/figures/fig6_speed_race.png)

**A second market maker splits the profit rather than destroying it.** Each of two makes $37.50 ± 6.77 (v6) and $43.71 ± 3.54 (v8), against $71.62 and $71.84 alone, and the two together make about what one makes alone. [Competition](docs/market-maker.md#results-in-plain-words-retreat-mode)

![One vs two market makers: profit per market maker and in total](docs/figures/fig13_one_vs_two.png)

**Two market makers with improve-mode skew can drive the price away.** In 14 of 1,200 hours the price ran up to 1,177 ticks as each outbid the other; retreat mode, where inventory never makes a quote more aggressive, removes the loop. [The runaway](docs/market-maker.md#the-runaway-in-improve-mode)

## Deeper results

<details>
<summary><b>Simulator versions v1-v8</b>: what each added and how it scored (20 seeds)</summary>

| Version | What it added | Spread at 1 tick | 10 s mid std (ticks) | Price moves per hour | Moves that reverse | 1 s move against resting order (ticks) | Verdict |
|---|---|---|---|---|---|---|---|
| Real MSFT hour | | 98.02% | 1.266 | 480 | 46.28% | 0.888 | |
| v1 | constant rates | 98.04% | 0.098 | - | 68.85% | - | fails part 2 (12.9x too small) |
| v2 | lifetimes by placement | 70.56% | 0.364 | - | - | - | fails parts 1 and 2 |
| v3 | rates that depend on the book | 94.59% | 0.570 | - | 99.14% | - | fails part 2 |
| v4 | lifetimes by spread state, gap-refill side | 98.38% | 0.457 | - | 91.54% | 0.282 | fails part 2 |
| v5 | orders pulled after price moves | 95.48% | 0.961 | 952 | 77.21% | 0.344 | fails part 3 |
| **v6** | aggressive orders as sliced parent orders | 98.47% | 0.809 | 245 | 73.51% | 0.651 | **passes all four parts: main version** |
| v7 | first piece by queue, re-placement | 99.99% | 0.051 | 1.6 | 64.38% | 0.034 | negative result: double counting froze the price |
| v8 | an order replace is one order moving | 98.56% | 0.848 | 303 | 68.72% | 0.566 | fails part 3: robustness market |

The rule: (1) spread at 1 tick at least 90% of the time; (2) 10-second mid std within a factor of 2 of real; (3) move against a resting order 1 s after it trades between 0.59 and 1.34 ticks; (4) 236-944 price moves per hour. "-" = not measured for that version. Full tables with standard errors: [Market simulator](docs/simulator.md#market-simulator).

</details>

<details>
<summary><b>Market-maker experiments A-G</b>: best setting per experiment (60 seeds, $ per hour)</summary>

| Experiment | v6 | v8 | Verdict |
|---|---|---|---|
| A. Quote offset | offset 0: $91.29; offsets 1-3: $5.72-28.20 | offset 0: $39.09; offsets 1-3: -$1.22 to $24.58 | quote at the touch, on both markets |
| B. Policy | eager $91.29; patient tol 1-3 $40.93-44.58 | patient tol 2 $57.20; eager $39.09 | the markets disagree |
| C. Inventory skew | skew 0.25 best ($101.10) | skew 0 highest mean ($84.61) but at the inventory limit; 0.25 $69.16 | 0.25 beats 0.5 on both; 1 and 2 hurt |
| D. Latency | falls from $91.29 at 0 ms to -$6.69 at 200 ms | 1-20 ms within noise of 0 ms; 50 and 200 ms worse | 50 ms and above hurts on both |
| E. Informed flow | f = 0.8 costs $120.00 ± 5.34 | f = 0.8 costs $121.90 ± 8.20 | at f = 0.8 both lose money |
| F. Rebate tier | no rebate: $25.30; high tier: $120.98 | no rebate: -$50.12; high tier: $79.24 | v8 is profitable only with the rebate |
| G. Offset × informed flow | best at f = 0.8: offset 3 ($15.14) | best at f = 0.8: offset 2 ($7.53) | the best offset widens with informed flow |

Baseline: offset 0, eager, skew 0.5, inventory limit 1,000, latency 0, base rebate $0.0020, take fee $0.0030. Every table, with medians, 5th percentiles, markouts and drawdowns: [Results](docs/market-maker.md#results). Queue position, market impact and the profit decomposition (figures 4 and 11) are in the same document.

</details>

<details>
<summary><b>Ablation</b>: which part of v8 makes patient quoting win</summary>

Patient tol 2 minus eager, net profit ($ per hour, 60 seeds, paired by seed):

| Market | Patient tol 2 - eager |
|---|---|
| v8 (all four parts) | +18.10 ± 7.29 |
| v8, no pulls after price moves (`move_react=off`) | -53.57 ± 2.46 |
| v8, a replace as cancel plus new order (`move_mode=split`) | -37.77 ± 6.02 |
| v8, first piece not sized by queue (`first_piece=v6`) | -6.46 ± 4.83 |
| v8, same-price move keeps priority (`same_price=keep`) | -2.59 ± 6.06 |
| v6 | -47.98 ± 4.78 |
| v6 with queue-sized first piece (`first_piece=queue`) | -36.30 ± 5.76 |

Every part of v8 is needed for the patient lead; the pulls after price moves matter most, because they make the price keep going after a level is swept, just after an eager quote at the touch is filled. The switches are diagnostics, not simulator versions. Details and figure 14: [Eager vs patient](docs/market-maker.md#eager-vs-patient-what-drives-the-difference).

</details>

<details>
<summary><b>Competing market makers</b>: retreat-mode results (60 seeds, $ per hour)</summary>

| Comparison | v6 | v8 |
|---|---|---|
| One alone, net | 71.62 ± 2.83 | 71.84 ± 2.87 |
| Each of two identical, net | 37.50 ± 6.77 | 43.71 ± 3.54 |
| Total of two identical - one alone | 3.38 ± 14.02 | 15.57 ± 7.95 |
| Faster - slower, 0 vs 1 ms | 4.54 ± 1.17 | 8.08 ± 1.59 |
| Faster - slower, 0 vs 5 ms | 7.14 ± 2.00 | 15.03 ± 3.66 |
| Eager - patient tol 2, head to head | 12.60 ± 3.12 | 19.17 ± 3.82 |
| Offset 0 - offset 1, head to head | 58.03 ± 12.78 | 62.02 ± 3.15 |
| f = 0.4: each of two identical - alone | -5.49 ± 4.62 | -34.25 ± 4.98 |

Improve-mode skew lets two market makers chase each other's quotes (figure 7), so these runs use retreat mode for every market maker. Both modes side by side, market statistics and the skew comparison (figure 12): [Competing market makers](docs/market-maker.md#competing-market-makers).

</details>

## Build, test and reproduce

Requires g++ with C++17, CMake 3.16 or newer and Python 3 (standard library only; `make_figures.py` also needs matplotlib). On Windows, use `py` if `python` is not found.

**Build and test.**

```powershell
cmake -S . -B build -G "MinGW Makefiles"   # on Linux, leave out -G "MinGW Makefiles"
cmake --build build                        # ob, brute, gen, gen_deep, sim, book_test
Get-Content tests\orders.txt | .\build\ob.exe

python run_tests.py         # 31 fixed test files vs expected outputs
python stress.py            # 1000 random 300-line inputs vs the brute-force engine
python sim_check.py         # ob and brute must reproduce the simulator's trades and accounting exactly
```

**Benchmarks.** Generate the workloads and time the engine (timings go to stderr); details in [Build and run](docs/testing.md#build-and-run).

```powershell
cmd /c "build\gen.exe 1 1000000 > big.txt"     # normal workload, 1M lines
cmd /c "build\gen_deep.exe 1 > deep.txt"       # deep-book cancel workload
cmd /c "build\ob.exe < big.txt > out.txt"
```

**Real-data replay.** The data is not in the repo. Download the free LOBSTER sample files for 2012-06-21 (AAPL, MSFT and SPY 9:30-10:30 with 50 levels, GOOG and INTC the full day with 10 levels) from [lobsterdata.com](https://lobsterdata.com) and put the message files in `data\lobster\` ([file list](docs/real-data.md#five-stocks)).

```powershell
python convert_lobster.py   # AAPL hour: writes real.txt and real_expected.csv
python check_real.py        # per-IOC comparison with the real trades
python replay_all.py        # all five stocks, plus the 10-level correction; about a minute
python check_10level.py     # cuts the 50-level files to 10 levels to check the correction
```

**Simulator.** Needs the MSFT message file above.

```powershell
python calibrate.py                                             # writes data\calib\MSFT.params (v6), MSFT_v7.params, MSFT_v8.params
python validate.py MSFT 20 v6 --params tests\sim_MSFT_v6.params # 20 seeds against the real hour; writes data\sim\validation_MSFT_v6.txt
python validate.py MSFT 20 v8 --params tests\sim_MSFT_v8.params
python adverse.py MSFT --sim v5=tests\sim_MSFT_v5.params --sim v6=tests\sim_MSFT_v6.params --sim v8=tests\sim_MSFT_v8.params
python informed.py --seeds 20                                   # informed-flow stress test, about 12 minutes
```

`calibrate.py` writes v6, v7 and v8; the tracked files `tests\sim_MSFT_v4.params` to `tests\sim_MSFT_v8.params` keep every version from v4 on. A single run: `.\build\sim.exe tests\sim_MSFT_v6.params 1 3600 data\sim\run` (params file, seed, seconds, output prefix; create `data\sim` first). More in [Market simulator](docs/simulator.md#market-simulator).

**Market-maker experiments.** Times are on a 16-process pool.

```powershell
python mm_experiments.py --seeds 60          # experiments A-G, 3,240 one-hour runs, 4 min 24 s
python mm_ablation.py                        # eager vs patient with each diagnostic switch, 5 min 6 s
python mm_compete.py                         # competing market makers in retreat mode, 2,640 runs, 19 min 22 s
python mm_compete.py --skew-mode improve     # the same in improve mode (needed for figure 7)
```

**Figures.** Redrawn from the saved results above; nothing is rerun.

```powershell
py make_figures.py            # writes docs\figures\*.png and prints every plotted number
py make_figures.py --check    # also looks for each plotted number in the docs
```

## Limitations and open questions

- **One machine, small real books.** Single-threaded on one laptop, with a clock that ticks about every 100 ns. The real-data books are small (at most 705 resting orders for SPY), so everything stays in cache, and the replay ignores timestamps. [Details](docs/design.md#limitations-and-next-steps)
- **A small sample of real data.** Five stocks on one day in 2012, two of them with only 10 levels; hidden orders are not modelled, and the 10-level correction uses hindsight. [Details](docs/real-data.md#limitations)
- **One stock, one hour.** The simulator is calibrated and validated on MSFT 9:30-10:30 only. It moves the price too rarely (v6 245 and v8 303 times per hour, against 480) and reverses too many moves (73.5% and 68.7%, against 46%). [Details](docs/simulator.md#limitations)
- **Market-maker results are simulator results.** They hold for v6 and v8 as modelled; where the two disagree (eager vs patient in improve mode, small latency), the answer depends on the model. Informed flow is a stress test, and competing market makers do not react to each other's quote changes. [Details](docs/market-maker.md#competing-market-makers)
- **Open: small latency.** 1-20 ms costs $15-45 an hour on v6 and has no detectable effect on v8. [Open question](docs/market-maker.md#main-findings)
- **Open: what moves real quotes without trades.** The real mid drifts after executions that no same-side order follows; the likely cause, quotes moving on information while no trades happen, is not modelled. [Details](docs/simulator.md#stress-test-layer-informed-flow)
- **Open: why two market makers at different speeds earn more together than one alone** (+$23-44 an hour on the two markets); it was not isolated. [Competition](docs/market-maker.md#results-in-plain-words-retreat-mode)

## Documentation

- [docs/design.md](docs/design.md): features, input and output format, design, performance (Findings 1-10, figures 1 and 8)
- [docs/testing.md](docs/testing.md): build and run, fixed tests, brute-force engine, stress test, sanitizers and CI
- [docs/real-data.md](docs/real-data.md): replaying real Nasdaq order flow for AAPL and five stocks, and why some trades differ (figure 2)
- [docs/simulator.md](docs/simulator.md): the market simulator, its eight versions, the acceptance rule, validation and the informed-flow stress test (figure 3)
- [docs/market-maker.md](docs/market-maker.md): the market maker, fees and rebates, experiments, ablation and competition (figures 4-7 and 11-14)
- [benchmarks.md](benchmarks.md): every benchmark and experiment run, with dates and raw numbers
- [docs/figures/](docs/figures/): all figures, redrawn by `py make_figures.py`
