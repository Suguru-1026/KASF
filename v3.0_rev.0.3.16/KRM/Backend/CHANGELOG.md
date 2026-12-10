# Changelog — KRM Complete / KASF Browser Integration

## KASF v3.0 Rev.0.2.10 — streamed legacy KRM-IF import and Stage11 viewer

- Added browser-side `Blob.slice()` streaming validation for KRM-IF v0.1/v0.2 and corresponding integer-PCM WAV. Removes the former 65,536-sample/channel import cap for these two formats.
- Validates each block's sequence, lengths and CRC-32C; checks PCM numeric ranges; streams canonical Source/Base SHA-256 and v0.2 payload SHA-256; compares reconstructed Source samples to the original WAV block-by-block.
- Exposes lazy `readResidualRange()` backed by block offsets, so Stage11 segmented processing materializes only the selected channel/range for the current segment.
- Added Stage11 normalized JSON viewer panel to KRM Workbench, with a first 160-frame × 96-bin cell map, S0–S3 counts and Manifest preview immediately after JSON or JSON.GZ load.
- Root streamed reader test covers v0.1/v0.2 100,000-sample inputs, full-range residual reads, prefix and segmented Stage11 generation, mismatched WAV rejection, and CRC corruption.
- Standard Stage11 prefix remains capped at 65,536 samples by design; full captured-range processing uses the explicitly experimental segment-local median profile. v0.3/KASF inputs remain existing in-memory 128 MiB paths.

## KASF v3.0 Rev.0.2.7 — Stage12 browser memory optimization

- Stage12 browser JS port v0.1.1: typed-array B1 traversal for bounded dense grids, numeric sparse fallback, numeric owner indices, and lower-allocation feature extraction.
- Added large sparse-grid fallback test. Stage12 browser acceptance 19/19 PASS.
- Three-run synthetic 150k-cell medians show 13.0–14.7% lower peak RSS and 25.1–34.3% lower elapsed time in two tested patterns. Results are container-only and not Chromebook guarantees.
- Streaming continuation and hard RAM governor remain unimplemented.

# Changelog — KRM Complete

## Rev.0.2.6 — Stage11 short-clip bridge and channel memory reduction

- Added deterministic noncanonical Stage11 profiles for short KRM-IF clips: >=2048 samples uses canonical 2048/512; >=1536 uses 1024/256; >=768 uses 512/128; >=384 uses 256/64; shorter clips are rejected.
- Added explicit resolution profile, FFT/hop geometry, and comparability note to normalized input metadata.
- KRM-IF bridge now converts only the requested residual channel to float64, avoiding an unnecessary full multichannel allocation.
- Added short-clip profile and minimum-length rejection tests. KRM backend suite: 120/120 PASS.

## v1.1.0 — 2026-11-17

- Recovered and preserved the original Stage11 silence-based typing source, output summaries, per-channel region CSVs, figures, report and checksum manifest.
- Added a deterministic Stage11 replay adapter to Stage12 using the canonical shared residual NPZ; verified both channels against the archived Stage11 summary.
- Added normalized Stage11 schema 1.1 with complete-grid / implicit-state semantics; S0 omission is distinct from INVALID.
- Updated Stage12 to use sparse cell-field views, stream deterministic component generation, and avoid repeated O(N²)-like lookup patterns on sparse real data.
- Ran Stage12 on both real channels with default S1 bridging; observed-cell conservation and RLE round-trip passed.
- Added real-data output bundles, integration report and adapter test coverage.

## v1.0.0 — 2026-11-17

- Consolidated the Draft 0.8 integrated source tree and TEA 0.2 research overlay.
- Added the Stage12 package based on Design Specification Draft 0.5.
- Added Stage12 CLI, canonical result hashing, deterministic replay entry point, full rollback and active-region partial rollback views.
- Hardened Stage12 config and normalized input numeric validation.
- Corrected Stage12 B2→B3 chained-merge bounding-box propagation.
- Replaced the Stage12 bridge pass all-pairs scan with bounded-gap buckets.
- Corrected B2 support dilation to preserve internal support holes.
- Corrected classifier behavior so undefined temporal continuity is not silently imputed for Tonal scoring.
- Added TEA WAV CLI with bounded chunk processing per channel.
- Added an offline interactive browser workbench for synthetic/normalized-map preview.
- Preserved Stage08 code, input arrays, reports and original Draft 0.8 archive for provenance.
- Added explicit integration gates and limitations; did not fabricate missing MTA, Spectral Novelty or native Stage11 adapters.

## Rev.0.2.5 — Stage12 input bridge and Worker execution

- Added `krm_stage12.krmi_adapter` / `krm-stage12-from-krmi` to validate KRM-IF v0.1/v0.2 residual blocks and run the preserved Stage11 implementation into normalized Stage12 JSON.
- Added strict Stage11 sample-rate contract (44.1 kHz), one-channel-per-run behavior, and a default 4,000-frame memory guard.
- Added source-container and residual-payload provenance to normalized input manifests.
- Added `stage12-worker.js` and Worker-aware run/replay/rollback in the Workbench; `file://` retains Main-thread fallback.
- Added KRM-IF bridge and Worker wrapper tests. No KASF Rev.0.1.3 storage code or original WASM was changed.
