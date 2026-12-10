# KASF v3.0 Rev.0.2.7 — KRM Stage12 Browser Validation

Date: 2026-11-21

## Implemented

- Stage12 browser engine advanced from JS port v0.1.0 to v0.1.1.
- B1 connected-component traversal uses numeric grid indices and a reusable `Uint32Array` queue. When `frame_count * bin_count <= 4,000,000`, bounded typed-array active/visited masks are used; larger grids use numeric-key sparse Sets.
- B1 owner mapping uses numeric region indices, backed by an `Int32Array` for bounded dense grids or a numeric-key `Map` for larger sparse grids.
- Feature extraction no longer materializes per-cell frequency and weight arrays; centroid and peak are accumulated directly.
- Stage12 algorithm semantics, output region IDs, RLE, lineage, event structure, and classification formulas are intended to remain unchanged.

## Automated validation

- `RUN_TESTS.sh`: PASS (all KASF / storage / Worker / KRM browser / Stage12 browser / WASM checks).
- Stage12 browser acceptance: 19/19 PASS, including large sparse-grid fallback.
- Stage12 Worker wrapper: PASS.
- KRM browser PCM 8/16/24/32 roundtrip, geometry mismatch rejection, CRC corruption rejection: PASS.
- Targeted Python Stage11/Stage12 tests: 21/21 PASS.
- Full `RUN_KRM_TESTS.sh` was attempted but exceeded the execution time limit during the existing long-running native PCM-width integration test. This is a timeout, not a reported assertion failure; the full backend suite is not claimed as rerun for this revision.

## Synthetic memory benchmark

150,000 active cells, Node.js in the Linux build container:

| Pattern | Baseline peak RSS | v0.1.1 peak RSS | Baseline time | v0.1.1 time |
|---|---:|---:|---:|---:|
| Contiguous, one region | 208,808 KiB | 178,120 KiB | 2,000 ms | 1,499 ms |
| Fragmented, 3,000 regions | 214,984 KiB | 186,976 KiB | 2,338 ms | 1,535 ms |

The median peak RSS reductions are approximately 14.7% and 13.0%; median elapsed-time reductions are approximately 25.1% and 34.3%. Each value is the median of three fresh-process runs. The baseline was the unmodified Rev.0.2.6 `stage12-engine.js` from the Rev.0.2.6 archive. These are synthetic Linux-container measurements and are not Chromebook measurements, real-audio measurements, or a hard memory guarantee. Raw samples are in `KRM/Backend/benchmarks/stage12-browser-memory-0.1.1.json`.

Reproduce the optimized run with:

```bash
node KRM/Backend/benchmarks/benchmark_stage12_browser_memory.cjs KRM/Backend/stage12-engine.js contiguous
node KRM/Backend/benchmarks/benchmark_stage12_browser_memory.cjs KRM/Backend/stage12-engine.js fragmented
```

Run each pattern in a fresh process when comparing peak RSS. No Stage12 streaming, chunk-boundary continuation, or hard RAM governor is implemented by this revision. Python Stage12 remains the research reference implementation.
