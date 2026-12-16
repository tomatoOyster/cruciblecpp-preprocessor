# Performance changes

## 1. Include path / canonical path caching

## Change

`IncludeHandler` now caches:

- canonical spelling of a path (`weakly_canonical` result)
- successful include resolution keyed by
  `(current file, header name, quote/angle, include_next)`
- canonical keys of user/system search directories
- canonical path of the current file

The merged search-directory list is built once instead of once per include.

## Measurement

- Windows x64, MinGW-w64 UCRT64, GCC 15.2.0
- `-O2`, single-threaded CLI
- 2 warm-up runs, then 9 interleaved baseline/optimized runs
- median wall-clock time per case
- baseline and optimized output SHA-256 compared

| workload | baseline | optimized | speedup | change |
|---|---:|---:|---:|---:|
| fmt 11.0.2 | 2.9300 s | 2.8292 s | 1.04x | -3.4% |
| spdlog 1.15.3 | 8.0368 s | 7.3317 s | 1.10x | -8.8% |
| Eigen 3.4.0 | 5.5579 s | 5.4193 s | 1.03x | -2.5% |
| synthetic: 4000 guarded includes | 2.9405 s | 1.9235 s | 1.53x | -34.6% |

All four workloads produced byte-identical `.i` output before and after the
change.

## Correctness

The change was validated with:

- full CTest: 74/74 passed
- differential corpus: 28/28 passed
- real-project corpus: 6/6 passed on GCC 13.1, 14.3 and 15.2

The benchmark driver and raw JSON are local-only and are not part of the
repository.

## 2. Transparent macro lookup

`MacroRegistry` now uses a transparent hash/equality for its macro, used-macro
and push/pop maps. Identifier lookups accept `std::string_view` directly, so
`find`, `contains`, `undef` and `isUsed` no longer allocate a temporary
`std::string` for every lookup.

Measurement method is the same as above (2 warm-ups, 9 interleaved runs,
median wall time, byte-identical output):

| workload | baseline | optimized | speedup | change |
|---|---:|---:|---:|---:|
| fmt 11.0.2 | 2.6642 s | 2.5945 s | 1.03x | -2.6% |
| spdlog 1.15.3 | 6.2182 s | 6.2215 s | 1.00x | +0.1% |
| Eigen 3.4.0 | 4.7076 s | 4.7088 s | 1.00x | +0.0% |
| synthetic: 20,000 macro uses | 2.4918 s | 2.4603 s | 1.01x | -1.3% |

The gain is modest, but there is no regression and the change removes
unnecessary allocations from a very hot lookup path. Full CTest (74/74) and
real-project tests on GCC 13.1, 14.3 and 15.2 passed after the change.

## 3. Multi-input parallel processing

The CLI now accepts `--jobs N` (default `1`) and processes independent input
files concurrently. Diagnostics are captured per file and replayed in input
order, so parallel and sequential modes produce the same stderr ordering.

Measurement: 8 independent copies of the fmt workload, same machine, 5
interleaved runs, byte-identical outputs.

| workload | sequential | `--jobs 4` | speedup |
|---|---:|---:|---:|
| 8 × fmt | 19.260 s | 7.560 s | **2.55x** |

`--jobs` is opt-in; single-input and default invocations keep the original
sequential behavior. `--verbose` forces sequential mode to avoid interleaved
discovery/progress output.
