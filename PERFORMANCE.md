# Include path performance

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
