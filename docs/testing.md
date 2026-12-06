# Building and testing

## Build and run

Requires g++ with C++17, CMake 3.16 or newer, and Python 3 (standard library only). The same steps work on Windows and Linux.

Build all six programs (`ob`, `brute`, `gen`, `gen_deep`, `sim`, `book_test`) into `build\`. Every target compiles with `-std=c++17 -O2 -Wall` in every configuration (no `-O3`, no `NDEBUG`, so asserts stay on):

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

## Testing

After building with CMake (see Build and run), run:

```powershell
python run_tests.py   # fixed tests
python stress.py      # random stress test
```

Both scripts also run automatically on every push: GitHub Actions builds the project on Linux and runs them (see `.github/workflows/ci.yml`). A second CI job builds with AddressSanitizer and UndefinedBehaviorSanitizer and runs the fixed tests and 200 stress-test seeds under them, so memory errors, leaks and undefined behaviour fail the build. Both jobs then run `sim_check.py`, which checks that `ob` and `brute` reproduce the market simulator's trades exactly (see ["Market simulator"](simulator.md)).

On Windows, `run_tests.ps1` and `stress.ps1` are an alternative that compiles with g++ directly and runs the same tests.

1. **Fixed tests.** 31 hand-written inputs in `tests\`, each with a verified `.expected` output: exact fills, partial fills, multi-level sweeps, market orders on an empty book, cancels of resting, filled and unknown orders, invalid and out-of-range input, malformed lines, CRLF line endings and blank lines, IOC and FOK orders (partial fill, no trade, killed, filled across two levels, market FOK, sell side, cancelling an IOC), bad time-in-force words, and MODIFY (lower quantity keeps its place, higher quantity or new price loses it, crossing and fully filling, emptying the best level, unknown ids, malformed lines, modify then cancel). `run_tests.py` compares them automatically. `.gitattributes` marks `tests/crlf_blank.txt` as `-text`, so Git stores its CRLF bytes unchanged and the Linux CI run really tests CRLF input.
2. **Brute-force reference engine (`brute.cpp`).** Same input and output format, but the simplest possible method: one vector of all resting orders, scanned in full for every incoming order, cancel and modify. Time priority comes from an arrival counter: every order gets the next number when it enters the book, and at the same price the smallest number wins. It used to be the smallest id, which worked while ids increased with arrival, but a modified order keeps its id and can lose its place, so its id no longer says when it joined the queue. It shares no matching, cancel or modify code with `main.cpp`; otherwise both would share the same bugs.
3. **Random stress test.** `gen.cpp` produces seeded random inputs: prices in a narrow range (99.00 to 101.00) so orders cross and tie often, about 10% of orders are market orders, about 5% of order lines carry IOC and about 5% FOK, about 18% cancels (half targeting recent orders so they usually succeed), about 5% MODIFY lines, and about 5% invalid lines. MODIFY lines mostly target recent ids and mix lower, higher and unchanged quantities, new prices and prices likely to cross; about 10% of them are malformed. `stress.py` runs 1000 seeds of 300 lines each through both engines and stops at the first difference, saving the failing input.
4. **Checking the stress test can fail.** I planted a bug in the brute-force engine (newest order wins ties instead of oldest) and confirmed the stress test reported a mismatch. Each new feature since then got the same check: a planted bug for that feature, which the stress test caught.
5. **Asserts** check `parse_price` on valid, malformed, sub-tick and overflowing inputs. Both engines use the same copied parsing code, so the stress test cannot catch parsing bugs.
6. **A bug the stress test originally missed.** The stress test first used 1-30 line inputs. After the cancel redesign, `addOrder` inserted every resting order twice. I found it when two versions of the engine disagreed on the benchmark input, then used the brute-force engine as the referee on the first 200 lines. The inputs are now 300 lines, so the book gets deep enough to exercise these paths.

## Limitations

- Few generated MODIFYs hit a resting order: in one sample, only about 21% of valid MODIFY lines targeted an order still in the book, and the rest took the "Modify failed" path. The stress test therefore exercises the keep-place and re-entry paths less than the line mix suggests; the fixed tests cover each of them directly.
