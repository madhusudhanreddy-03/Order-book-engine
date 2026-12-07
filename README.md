# Limit Order Book Matching Engine (C++)
![CI](https://github.com/madhusudhanreddy-03/Order-book-engine/actions/workflows/ci.yml/badge.svg)

A single-threaded limit order book and matching engine written in C++17. It supports limit and market orders (optionally IOC or FOK), cancels and modifies with price-time priority, and it is checked against an independently written brute-force engine on thousands of random inputs. It is also replayed against real Nasdaq order flow (LOBSTER data for five stocks on 2012-06-21) and compared with the trades that actually happened, and it drives an agent-based market simulator calibrated to one real hour of MSFT.

## Headline numbers

Measured on one laptop (AMD Ryzen 7 7435HS, g++ `-O2`, Windows), single-threaded, median of 5 runs. Setup and method: [docs/design.md](docs/design.md#performance).

| Measure | Result | Details |
|---|---|---|
| Throughput, synthetic 1M-line workload (`big.txt`) | ~5.42M orders/sec (~6.6M ops/sec), matching 0.152 s | [Results](docs/design.md#results) |
| Throughput, real SPY hour (1,153,282 lines) | ~4.38M orders/sec (~8.33M ops/sec), matching 0.1385 s | [Finding 10](docs/design.md#results) |
| Order latency P50 / P99 / P99.9 (`big.txt`) | 0.1 / 0.3 / 0.6 µs | [Results](docs/design.md#results) |
| Cancel latency P50 / P99 / P99.9 (`big.txt`) | 0.1 / 0.5 / 1.0 µs | [Results](docs/design.md#results) |
| Cancel latency P50 / P99 / P99.9, 10,000-deep price levels | 0.1 / 0.5 / 0.9 µs | [Results](docs/design.md#results) |
| Real data: IOCs matching the real trade exactly | AAPL 98.4%, MSFT 88.4%, SPY 80.1%, INTC 72.5%, GOOG 58.2% | [Five stocks](docs/real-data.md#five-stocks) |
| Same, after correcting the 10-level files | GOOG 98.1%, INTC 87.0% | [Five stocks](docs/real-data.md#five-stocks) |
| Fixed tests | 31 hand-written inputs, each with a verified expected output | [Testing](docs/testing.md#testing) |
| Random stress test | 1000 seeded 300-line inputs, output compared with the brute-force engine | [Testing](docs/testing.md#testing) |
| Sanitizers | AddressSanitizer + UndefinedBehaviorSanitizer on the fixed tests, 200 stress seeds and the simulator check | [Testing](docs/testing.md#testing) |
| CI | GitHub Actions on Linux, every push: build, fixed tests, stress test, and a check that `ob` and `brute` reproduce the simulator's trades exactly (ten runs) | [Testing](docs/testing.md#testing), [simulator check](docs/simulator.md#market-simulator) |

## Key findings

- Saving each order's position instead of searching its price level made deep-book cancels ~88x faster at P50 (43.9 → 0.5 µs). [Finding 2](docs/design.md#results)
- A preallocated node pool and an array indexed by order id made matching ~1.70x faster on the normal workload and ~3.08x on the deep book. [Findings 6-7](docs/design.md#results)
- Printing inside the timed loop caused the cancel tail: printing after matching cut cancel P99.9 from 36.4 to 2.0 µs. [Finding 5](docs/design.md#results)
- One `int` field grew the hot-path `Command` record from 40 to 48 bytes and slowed matching by about 5%; moving it into existing padding brought it back to 40. [The padding lesson](docs/design.md#results)
- On the real AAPL hour, 98.4% of IOCs match the real trade exactly; the rest start where the exchange filled a newer order before an older one. [Real data](docs/real-data.md#replaying-a-real-trading-day)
- 10-level LOBSTER files lose cancels that happen out of view; a hindsight correction lifts GOOG from 58.2% to 98.1% exact. [Five stocks](docs/real-data.md#five-stocks)
- Queue order decides the match only when one cent is a large step: at $27-135 the spread is one cent and queues are long, which is why SPY is lowest at 80.1%. [Five stocks](docs/real-data.md#five-stocks)
- Simulator: v6 is the only version that passes all four parts of an acceptance rule fixed before its runs; v7 is a documented negative result (double counting froze the price at 1.6 moves per hour). [Market simulator](docs/simulator.md#market-simulator)

![Matching throughput after each optimization step](docs/figures/fig1_throughput.png)

Matching throughput on `big.txt` after each optimization; the × is each step's same-session speed-up.

![Real-data replay: exact matches and executions on the oldest order](docs/figures/fig2_replay.png)

Where fewer real executions hit the oldest order, fewer replayed IOCs match the real trade.

![Market maker: net profit against quote offset under informed flow](docs/figures/fig5_offset_informed.png)

Market maker: the best quote offset widens as informed flow grows, on both simulator versions.

![Two market makers: speed race](docs/figures/fig6_speed_race.png)

Two competing market makers: the faster one wins every race, by more on v8.

## Architecture

- **Engine**: `orderbook.h` / `orderbook.cpp` (the `OrderBook` class: one array slot per price, a preallocated node pool, cancel lookup by order id) and `main.cpp` (reads commands, times matching, prints trades and the book). [Design](docs/design.md#design)
- **Brute-force reference**: `brute.cpp`, same input and output format, scans every resting order for every command and shares no matching code with the engine. [Testing](docs/testing.md#testing)
- **Generators**: `gen.cpp` writes seeded random inputs for the stress test and benchmarks; `gen_deep.cpp` writes the deep-book cancel workload. [Testing](docs/testing.md#testing)
- **Real-data replay**: `convert_lobster.py`, `check_real.py`, `replay_all.py` and `check_10level.py` turn LOBSTER message files into engine input and compare the engine's trades with the real ones. [Real data](docs/real-data.md)
- **Market simulator**: `sim.cpp` with `calibrate.py`, `validate.py`, `adverse.py` and `sim_check.py`: random order flow calibrated to the real MSFT hour, driving the `OrderBook` class. [Simulator](docs/simulator.md)
- **Market maker**: an optional agent inside `sim.cpp`, turned on with `mm=1` and `key=value` settings (offset, size, skew, skew_mode, limit, policy, tol, latency, and 2012 Nasdaq fees with rebate and take_fee), and a second, competing one with `mm2=1` and the same settings prefixed `mm2_`; `sim_check.py` checks their fills and accounting. [Market maker](docs/market-maker.md)

## Build and run

Requires g++ with C++17, CMake 3.16 or newer, and Python 3 (standard library only).

```powershell
cmake -S . -B build -G "MinGW Makefiles"   # on Linux, leave out -G "MinGW Makefiles"
cmake --build build
Get-Content tests\orders.txt | .\build\ob.exe

python run_tests.py         # fixed test files vs expected outputs
python stress.py            # 1000 random 300-line inputs vs brute-force engine
python sim_check.py         # ob and brute must reproduce the simulator's trades exactly
```

On Windows, use `py` if `python` is not found. Benchmarks, the real-data replay and the simulator have their own commands in [Build and run](docs/testing.md#build-and-run), [Real data](docs/real-data.md#five-stocks) and [Market simulator](docs/simulator.md#market-simulator).

## Documentation

- [docs/design.md](docs/design.md): features, input and output format, design, performance (Findings 1-10)
- [docs/testing.md](docs/testing.md): build and run, fixed tests, brute-force engine, stress test, sanitizers and CI
- [docs/real-data.md](docs/real-data.md): replaying real Nasdaq order flow for AAPL and five stocks, and why some trades differ
- [docs/simulator.md](docs/simulator.md): the market simulator, its eight versions, acceptance rule and validation
- [docs/market-maker.md](docs/market-maker.md): the market maker in the simulator, and its fees and rebates
- [benchmarks.md](benchmarks.md): every benchmark run, with dates and raw numbers
- [docs/figures/](docs/figures/): the figures, redrawn from saved results by `py make_figures.py` (needs matplotlib)

## Limitations

- Single-threaded, one machine, mostly synthetic benchmark data; the real-data books are small (at most 705 resting orders for SPY), so everything stays in cache, and the replay ignores timestamps. [Details](docs/design.md#limitations-and-next-steps)
- The real data is five stocks on one day in 2012, two of them with only 10 levels, and hidden orders are not modelled. [Details](docs/real-data.md#limitations)
- Prices are limited to 0.01-10,000.00, and capacity is reserved from the known input size rather than for a live system's peak load. [Details](docs/design.md#limitations-and-next-steps)
- The simulator is calibrated and validated on one stock and one hour, and still moves the price too rarely (v6 245 and v8 303 times per hour, against 480). [Details](docs/simulator.md#limitations)
