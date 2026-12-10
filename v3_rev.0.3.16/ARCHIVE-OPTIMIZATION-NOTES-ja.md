# KASF v3.0 Rev.0.2.5 — Archive Optimization Notes

This ZIP is a size-optimized repack of the Rev.0.2.5 source archive. The KASF/KRM
source versions and runtime behavior are not intentionally changed.

## Removed
- 55 Python `.pyc` files and their empty `__pycache__` directories. They are
  interpreter/version-specific caches and are regenerated from the retained
  `.py` sources.
- One duplicate 20,769,776-byte Stage08 NPZ. Its SHA-256 was identical to the
  shared canonical file at `KRM/Backend/research_archive/stage08_reader_v12_aligned_arrays.npz`.

## Compatibility adjustment
- The bundled Stage08 analysis script now falls back to the shared canonical
  NPZ when its former local `inputs/` copy is absent.
- Stage08 README, build report, and Stage11/Stage12 integration report now
  describe the single shared input.
- Root, KRM Backend, and Stage08 SHA-256 manifests were regenerated.

## Retained intentionally
- Main KASF HTML, embedded/runtime JavaScript, Worker, WASM and provenance data.
- KRM Python source, browser Stage12 engine, Stage11 source and adapters.
- Tests, test fixtures, real-data validation outputs, reports, research notes,
  original nested prototype archive, license and manifests.
- Historical draft documents, including identical-name-content pairs, were
  retained to avoid silently discarding research history or references.

## Validation scope
The archive integrity and checksum manifests are checked during packaging.
The project test scripts should still be run in an environment with the
declared Python/Node dependencies. This repack does not claim new Chromebook
performance validation or additional algorithmic correctness.


## Rev.0.2.7 development update

- This package continues from the Rev.0.2.6 size-optimized package. No historical research archive, validation output, source module, or license file was removed for this revision.
- Stage12 JS port v0.1.1 adds typed-array/numeric-grid B1 traversal and lower-allocation feature extraction. See `KRM/Backend/docs/REV0.2.7-VALIDATION.md`.
- The browser benchmark harness and raw three-run measurements are retained under `KRM/Backend/benchmarks/`.
- Python bytecode caches are excluded from the distributed archive.


## Rev.0.2.8 development update

- Added the external KRM-IF/KASF Stage11 bridge under `KASF/Browser/`.
- Added `.krmi` + original WAV validation and `.kasf` + original WAV Reader reconstruction paths.
- The KASF path explicitly records `canonical_kasf_export=false`; Stage11 remains capped to a 65,536-sample prefix in this browser port.
- Existing KASF storage, Reader, WASM and Stage12 engine baselines were retained.


## Rev.0.2.10 development update

- Added segmented experimental Stage11 for KRM-IF v0.1/v0.2/v0.3 and KASF + matching WAV inputs (5/10/15s, segment-local temporal median). For v0.1/v0.2 the complete captured input is now block-streamed; the canonical 65,536-sample prefix mode itself remains unchanged.
- Added a `Blob.slice()` import/validation path for legacy integer PCM KRM-IF v0.1/v0.2 with streaming CRC-32C/SHA-256 and sample-by-sample WAV comparison.
- Added the Stage11 Normalized JSON Viewer to Workbench: immediate 160×96 grid preview, class counts and Manifest inspection after JSON/gzip load.
- Retained KASF Reader full-vs-segmented fixture parity (max absolute difference 0). Input verification is block-bounded for v0.1/v0.2, but Stage11 JSON/gzip Blob and Workbench data remain memory-managed; no hard RAM governor or Chromebook performance certification.
