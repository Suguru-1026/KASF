# KASF v3.0 — Rev.0.2.16 (2026-11-29)

## KRM-IF Float32 browser generation and release-integrity fixes

- KRM Browser Tools now route matching IEEE Float32 Source/Base WAV pairs to KRM-IF v0.3, preserving Float32 sample-data bit patterns with the existing Base/XOR-residual container.
- Integer PCM Source/Base pairs continue to use KRM-IF v0.2. Mixed integer/Float32 pairs are rejected explicitly.
- Existing KRM-IF verification and Source WAV restore now branch by container revision; v0.3 restores the exact sample-data bytes (WAV headers/ancillary chunks are regenerated, as specified by v0.3).
- Added Float32 v0.3 capture/verify/restore byte-identity regression coverage and UI route assertions.
- Fixed stale Rev.0.2.14/0.2.15 HTML references, KCP output-name expectations, README paths, and package manifest references.
- KASF v1 serialization, Reader v1.2, storage baseline Rev.0.1.3, embedded WASM, and KRM-IF v0.1/v0.2 formats remain unchanged.
- Full `RUN_TESTS.sh`: ALL TESTS PASSED. Browser/Chromebook execution remains unverified.

# KASF v3.0 — Rev.0.2.15 (2026-11-29)

## Internal KASF-to-Stage11 handoff

- After KASF generation, retain the exact Float32 channel arrays supplied to the encoder and pass them with generated KASF bytes to the internal KRM External Reader / Stage11 bridge.
- No external WAV file selection is required for this internal handoff. Original encoded WAV byte identity is not claimed; manifest provenance identifies the decoded/resampled Float32 PCM.
- Stage11 automatic handoff is skipped when the generated rate is not 44.1 kHz; no implicit resampling is performed.
- The handoff is best-effort and does not fail the completed KASF generation.

# KASF v3.0 — Rev.0.2.14 (2026-11-22)

## KCP physical-disk restart continuation regression coverage

- Added a fresh-instance restart test for the physical-disk checkpoint store. The test creates a committed chunk, discards the original in-memory store object, opens the same persisted directory through a new store instance, runs `readMeta({verifyPayload:true})`, and verifies that the recovered append cursor continues at the next chunk index.
- The resumed session commits the next chunk and verifies both chunk files and the resulting two-record checkpoint, proving that the prior committed chunk is preserved rather than overwritten in the mocked File System Access environment.
- Full `RUN_TESTS.sh` passes, including the new restart-continuation regression test. This is a Node.js mocked-filesystem test; it does not by itself certify a complete browser audio-processing resume on every device.
- No KASF v1 serialization, Reader, KRM, Stage11/Stage12, WASM, or UI behavior was changed. Rev.0.2.13 remains the immediately preceding implementation baseline; Rev.0.2.14 adds regression coverage for restart continuation.

# KASF v3.0 — Rev.0.2.13 (2026-11-22)

## v2-compatible checkpoint settings restoration and large physical-disk journals

- Rebuilt the physical-disk folder restore flow around the v2 legacy `configKey` migration pattern. Folder selection reads the A/B journal candidates, selects the newest structurally valid generation and restores its settings into v3 engine policy and the Rev.0.2.2-style UI. Full header/chunk payload verification is deferred until resume or KCP export; resume falls back to the previous payload-valid generation when required.
- Legacy v2 `configKey` snapshots without `engineConfigKey` are mapped into the v3 hidden AUTO/ON/OFF policy. Existing v3 checkpoints continue to prefer the full `engineConfigKey` snapshot.
- Restored the v2 meanings of legacy fields, including KASE checkbox = allow at Precision/Extreme (not forced ON), JARS, SBD, MRA, PPR/GPO and Dual-Window. Unmapped settings are reported rather than silently substituted.
- Removed the 8 MiB cap from standalone physical-disk `checkpoint.a.json` / `checkpoint.b.json` reading, writing and dependency-aware deletion. These JSON journal files can exceed 8 MiB and legacy files may omit `metaCRC32C`; structural checks and per-chunk CRC32C remain.
- Kept the 8 MiB limit on OPFS metadata and portable KCP1 import/export. Physical-disk checkpoint JSON is not the same thing as the metadata section inside a `.kcp` container.
- Expanded `test-disk-store.cjs` with >8 MiB legacy/new physical journal, missing metadata CRC, referenced-chunk deletion protection and retained KCP1 size-cap tests. Expanded `test-kcp-v2-compat.cjs` to verify real legacy settings map into engine policy and visible controls.
- Settings display restoration does not itself certify resumability. Folder selection intentionally matches the v2 behavior and does not modify payload files. After audio selection, resume rechecks source fingerprint, config keys, stored chunk plan and committed payload CRCs; a damaged newest generation falls back to the previous valid A/B generation.
- KASF v1 serialization, Reader v1.2, KRM/Stage11/Stage12 processing, embedded WASM and the Rev.0.1.3 storage baseline remain unchanged.

# KASF v3.0 — Rev.0.2.11 (2026-11-22)

## Hidden internal feature policy and KCP v2 compatibility

- Removed the visible `02-B — 正式機能設定` panel. Its AUTO policy controls remain only as hidden internal DOM inputs so quality-based resolution and legacy KCP migration continue without exposing duplicated feature switches.
- Kept the KCP1 binary header, payload, and `KASF-KCP-1` metadata format unchanged.
- `configKey` now serializes the KASF v2 Rev.0.9.21 legacy field set in the exact original insertion order. The full v3 engine snapshot is stored as the additive `engineConfigKey` metadata field.
- Verified the projection against the actual v2 Rev.0.9.21 config builder and verified the additive metadata with its actual `structuralCheck()` and CRC-32C contract.
- v3 imports old v2 KCP1 settings into the hidden internal policy inputs and compares the legacy config key. New v3 checkpoints additionally compare `engineConfigKey` on v3 resume.
- Independent HPSS + Kalman without JARS cannot be represented by v2's single `experimentMode`. Such checkpoints remain KCP1-readable in v2, but carry a non-selectable legacy config marker so v2 safely refuses to resume them as JARS.
- Added `test-kcp-v2-compat.cjs`; KASF v1, Reader v1.2, storage baseline Rev.0.1.3, and embedded WASM are otherwise unchanged.

# KASF v3.0 — Rev.0.2.10 (2026-11-22)

## KRM-IF v0.1/v0.2 streamed import and Stage11 JSON viewer

- Added a `Blob.slice()` block-streaming reader for KRM-IF v0.1/v0.2 and classic integer PCM WAV. The former 65,536-sample/channel **import cap** is removed on this path.
- Validates container geometry, sequential BLK1 metadata, Base/Residual CRC-32C, reconstructed PCM ranges, full Source/Base PCM SHA-256, v0.2 payload SHA-256, and sample-by-sample Source PCM equality against the corresponding original WAV range.
- Retains only block offsets after verification; `readResidualRange()` fetches selected channel samples from the required blocks. No whole-file Source/Base/Residual JS arrays are materialized.
- Standard Stage11 remains the canonical first-65,536-sample prefix profile. The full captured-range segmented profile reads residual ranges lazily per segment and preserves the existing `segment-local-median-experimental-v1` caveat.
- Added an immediate Stage11 Normalized JSON Viewer to `KRM_Workbench.html`: grid preview (first 160 frames × 96 bins), class counts, input Manifest, and metadata appear immediately after `.json` / `.json.gz` load, without running Stage12.
- Added streamed v0.1/v0.2 100,000-sample fixtures for both revisions, WAV mismatch and CRC corruption rejection, plus viewer tests.
- The v0.3 and KASF v1 browser import routes remain in-memory with their existing 128 MiB caps. Streamed parsing is not a hard RAM governor; Stage11 output/JSON and browser-side gzip Blob remain memory-managed.


# KASF v3.0 — Rev.0.2.8 (2026-11-22)

## External KRM-IF / KASF Reader import and Stage11 JSON generation

- Added browser-side external input flow for `.krmi` + matching original WAV and `.kasf` + matching original WAV.
- KRM-IF v0.1/v0.2/v0.3 are parsed and integrity-verified; original WAV prefix is checked against reconstructed Source PCM (integer modes) or exact Float32 Source bytes (v0.3).
- External KASF v1 files are validated using the 32-byte header and frame/channel body layout. Sample rate, sample count, and channel geometry are supplied/checked against the original WAV because KASF v1 does not store source sample rate or sample count.
- KASF path reconstructs Reader Base using the actual `KASF05_Reader.render()` API and builds the Stage11 residual as normalized Source WAV minus Float32 Reader Base. `canonical_kasf_export=false` is always recorded; full application export normalization/quantization parity is not certified.
- Reuses the existing Stage11 Browser Port 0.1.0 and emits `krm-stage11-normalized-1.1` JSON. Stage11 remains fixed at 44.1 kHz, Hann NFFT 2048 / hop 512, and analyzes up to the first 65,536 samples per channel per run. No resampling is implicit.
- Added import/Stage11 tests. These validate the bridge in Node fixtures; Chromium/Chromebook performance and full-length streaming are not certified.
- KASF v1 serialization, Reader v1.2 synthesis implementation, storage baseline Rev.0.1.3, and Stage12 engine v0.1.1 are otherwise unchanged.

# KASF v3.0 — Rev.0.2.7 (2026-11-21)

## KRM Stage12 browser memory optimization

- Stage12 JavaScript port advanced to v0.1.1. B1 connected-component traversal now uses numeric grid indices, bounded typed-array masks/queue for grids up to 4,000,000 cells, and numeric-key sparse fallback above that threshold.
- B1 owner mapping uses numeric region indices rather than string region IDs. Stage12 feature extraction no longer materializes per-cell frequency and weight arrays.
- Added large sparse-grid fallback coverage. Stage12 browser acceptance 19/19 PASS; Worker wrapper and KRM browser PCM/CRC tests PASS.
- Three-run synthetic 150,000-active-cell Node benchmark medians: peak RSS improved from 208,808 to 178,120 KiB (single-region case) and 214,984 to 186,976 KiB (3,000-region case). Median runtime improved from 2,000 to 1,499 ms and 2,338 to 1,535 ms respectively. Container-only synthetic measurements; not Chromebook validation or a hard RAM guarantee.
- No Stage12 streaming/checkpointed continuation yet. Python KRM remains the reference implementation. KASF storage/Reader/WASM baselines unchanged.

# KASF v3.0 — Rev.0.2.6 (2026-11-21)

## KRM Stage11 short-clip bridge and per-channel memory reduction

- KRM-IF → Stage11 → Stage12 now selects deterministic short-clip STFT profiles for 384–2047 sample inputs: 256/64, 512/128, or 1024/256 as appropriate. Inputs below 384 samples are rejected explicitly.
- Canonical inputs (2,048 samples or more) retain the original 2048/512 Stage11 profile. Noncanonical profiles are identified in the normalized manifest and are not represented as directly comparable to canonical results.
- The KRM-IF bridge now materializes only the requested residual channel as float64 instead of allocating a full multichannel float64 matrix.
- Added short-clip acceptance/rejection tests; KRM backend suite: 120/120 PASS. Full KASF/KRM integration suite: PASS.
- No changes to the KASF v1 storage/Reader/WASM baseline or Rev.0.1.3 storage baseline.

# KASF v3.0 — Rev.0.2.5 (2026-11-21)

## Stage12 KRM-IF input bridge and Worker execution

- Added `krm-stage12-from-krmi`: validates KRM-IF v0.1/v0.2 residual blocks, runs the preserved Stage11 implementation, and emits normalized Stage12 JSON 1.1.
- Enforced Stage11's 44.1 kHz / NFFT 2048 / hop 512 contract, one channel per run, and a default 4,000-frame memory guard.
- Added KRM-IF container and residual-payload provenance to normalized input manifests.
- Added Dedicated Worker run/replay/rollback for HTTP/HTTPS Workbench hosting; `file://` uses Main-thread fallback. Worker improves UI responsiveness but does not reduce algorithm RAM.
- Added KRM-IF bridge tests and Worker wrapper test. Existing Rev.0.1.3 storage baseline, KASF v1, Reader v1.2, and preserved WASM remain unchanged.

# KASF v3.0 — Rev.0.2.4 (2026-11-21)

## KRM Stage12 JavaScript Port v0.1.0

- Python KRM Stage12 v1.1.0 / Draft 0.5 coreを、オフラインブラウザーで動作するJavaScriptエンジンへ移植。
- Stage12-A/B1/B2/B3/B4/B5/C/D、RLE、セル保存・系譜検証、Rollback / Replay、JSON結果出力を実装。
- Workbenchを簡易プレビューから実処理エンジン利用UIへ更新。正規化Stage11 JSON 1.0/1.1を入力し、bridge設定、S1有効/無効、結果表示・保存が可能。
- JavaScript版Stage12 tests 18/18 PASS（Draft 0.5 acceptance 16件＋integration 2件）。Python版既存テスト116/116 PASS。
- Stage11実データCh0/Ch1をPython v1.1.0と照合。Original/Final region数、merged shape RLE、region IDs、event構造、分類ラベルが一致。分類スコア差は浮動小数点丸め誤差の範囲（最大約1.2e-14）。
- JS版のmanifest/config hash・run ID・canonical result hashはPython版と別名前空間。ハッシュ一致は主張しない。
- ブラウザー版はメインスレッド実行・メモリ内処理でactive cells 150,000件上限。Worker分割、ストリーミング、メモリ上限保証、KRM-IF / KASF Reader自動接続は未実装。Python版を研究参照実装として維持。
- Rev.0.1.3正本の保存層、KCP、KASF v1、Reader v1.2、保全WASMに変更なし。

## KASF v3.0 — Rev.0.2.3 (2026-11-20)


## KRM Browser Trial integration (canonical baseline: Rev.0.1.3)

- Rev.0.1.3を正本として直接継承。Rev.0.2.2のHTML/保存層はベースに使用していない。
- OPFS、物理ディスク・フォルダー、完成KASF直接逐次保存の3つの永続保存経路、KCP、KASF v1、Reader v1.2、保全WASMを変更せず維持。
- KRM Browser Trial v0.1.0を追加。整数PCM WAVのSource/Baseを厳密照合し、KRC残差`R = X - B`をKRM-IF v0.2へ格納。
- KRM-IFのブロックCRC-32C、Source/Base PCM SHA-256、Base/Residual payload SHA-256、検証、Source PCM WAV復元を追加。
- Browser Trialは入力WAV各12MiB・KRM-IF 48MiB上限、標準RIFF/WAVE PCM 8/16/24/32-bit対応。リサンプリング、Reader合成、正規化、量子化は行わず、Source/Baseの幾何が不一致なら拒否。
- Base provenanceは`canonical_kasf_export=false`を固定。正式KASF最終Reader/export同値性が未証明のため、KASF生成内部バッファを正準Baseとして扱わない。
- KRM Complete v1.1.0 Python研究バックエンド、Stage11/12、TEA、TD-CSC/CDL、Workbench、116件のテスト資産を`KRM/Backend/`へ追加。
- 既存KASF保存層・KASF v1・Reader v1.2の回帰試験に加え、KRMブラウザー試験を追加。

## Compatibility and known limits

- Browser KRM-IF capture is in-memory and size-limited; use Python KRM for streaming and large files.
- Stage12 browser Workbench is a simplified preview; Python Stage12 is authoritative.
- KRM Complete v1.1.0 does not claim every research roadmap module is implemented or empirically validated.
- KRM source package provenance should remain documented alongside its integration notes.

---

# Changelog

## KASF v3.0 — Rev.0.1.3 (2026-11-18)

### WASM provenance preservation and audit

- Extracted the exact 17,706-byte WebAssembly module from the user-provided Rev.0.9.20 HTML without modifying its bytes.
- Verified that the embedded WASM in Rev.0.1.2 has the same SHA-256 as the Rev.0.9.20 module.
- Added `wasm/kasf-kernel-original.wasm`, export/type manifest, ABI notes, LLVM disassembly, section listing, and source-recovery report.
- Added a Node.js audit tool and regression test for embedded/archive byte identity, SHA-256, module imports/exports, SIMD marker, memory, and allocator reset.
- Confirmed that the binary contains no custom sections and does not identify the original compiler or build flags.
- Original C/C++ sources and original build scripts remain unrecovered. No guessed build script or reconstructed source is presented as original.

### Runtime / compatibility

- No DSP, encoder, Reader, storage-backend, or checkpoint algorithm changes in this revision.
- ZIP single-root-folder layout and the three persistent save paths (`opfs`, `disk-folder`, `disk`) are unchanged.
- KASF v1 serialization and Reader v1.2 are unchanged.

## KASF v3.0 — Rev.0.1.2 (2026-11-18)

### Three-backend storage restoration

- Restored the Rev.0.9.20 physical-folder checkpoint backend (`disk-folder`) alongside the hardened Rev.0.9.21 OPFS backend.
- Retained direct sequential writing to a user-selected final `.kasf` file (`disk`); this mode remains non-resumable by design.
- Retained in-memory Blob assembly/download as a separate fallback (`blob`). It is not one of the three persistent save paths.
- Kept `.kcp` as a portable checkpoint container, not as a storage mode. KCP import/export works with OPFS and the physical-folder backend.
- Restored the physical-folder layout: `KASF_Rev099/header.bin`, `chunk-*.bin`, dual checkpoint journals, and final `active.kasf` assembly.
- Added physical-journal structural validation, optional metadata CRC32C validation, post-write read-back, newest-valid-generation fallback, uncommitted chunk-tail cleanup, orphan-data protection, and KCP payload validation.
- Added referenced-file deletion guards in the physical-folder manager.

### Checkpoint and runtime integrity

- Deep-sort nested configuration objects before comparing checkpoint configuration identity. Changes to nested Feature Policy requests now invalidate resume compatibility.
- Keep the WASM/JavaScript numerical mode immutable for each job and every recycled Worker instance.
- Clear stale in-memory checkpoint handles when a new source file or non-persistent output job is selected, without deleting persisted checkpoints.
- Update application, KASF, KCP, and diagnostic output names to Rev.0.1.2.

### Compatibility

- KASF v1 serialization and Reader v1.2 reconstruction remain unchanged.
- OPFS dual-bank / dual-journal hardening remains in place.
- Physical-folder KCP1 metadata without `metaCRC32C` remains readable when its structure and payload validate; new physical checkpoints include metadata CRC32C.
- In-progress jobs with incompatible configuration keys are rejected rather than resumed under different feature or numerical settings.

### Tests

- Added backend-routing and nested-configuration identity tests.
- Added a fake File System Access API integration test covering physical-folder reset, append, journal commit, CRC validation, previous-generation fallback, KCP export/import, reconstruction, and orphan protection.

## KASF v3.0 — Rev.0.1.1 (2026-11-17)

### Runtime Configuration Integrity

- Capture `wasmMode` in the immutable per-job processing configuration.
- Pass the captured WASM/JavaScript mode into every encoder/analyzer Worker instance, including recycled Workers across chunks.
- Include the numerical-engine selection in the checkpoint `configKey`; resuming a partial job with a different JS/WASM path is rejected rather than silently mixing execution paths.
- Disable the WASM selector while a job is active.
- Update KASF, KCP, and diagnostic export filename suggestions to identify the v3.0 generator revision.
- Add runtime-configuration regression tests.

## KASF v3.0 — Rev.0.1.0 (2026-11-17)

### Feature Policy Normalization

- Replace the legacy single `experimentMode` selector with independent HPSS / Kalman / JARS controls.
- Add centralized AUTO / ON / OFF policy resolution for QRP, HPSS, Kalman, JARS, KASE-2.1, PPR, GPO/GFRE, and Dual-Window ADMM.
- Add quality-linked AUTO profiles for SBD and MRA.
- Run HPSS and Kalman independently when both are enabled and JARS integration is OFF.
- Preserve explicit OFF choices when resolving JARS dependencies.
- Make PPR's final Reader-domain projection independently controllable from the phase-tracking preset.
- Decouple GPO/GFRE from PPR projection enablement.
- Allow manual KASE-2.1 activation at Optimized quality and above; keep Legacy unavailable because its VP/Hybrid stage is not active.
- Keep Dual-Window ADMM unavailable in Legacy because Worker C is not started in that profile.
- Include requested and resolved feature policy in the processing configuration so checkpoint resume validation cannot silently reuse an incompatible plan.
- Keep the single-file offline application and the existing ZIP top-level-folder packaging pattern.
- Add GitHub contribution guidance and package metadata. Public release review should retain the embedded-WASM source/build provenance record documented in the audit report.

## KASF 2.0 Evolution — Rev.0.9.21 (2026-11-15)

- Retained the Rev.0.9.19 encoder path and hardened OPFS storage transactions.
- Added alternating OPFS data banks, dual journals, metadata and chunk CRC validation, torn-tail recovery, previous-generation fallback, and safer KCP import/export.
- Preserved KASF v1 output and Reader v1.2 compatibility.

## KASF 2.0 Evolution — Rev.0.9.20 (2026-11-15)

- Physical-folder checkpoint backend: header + numbered chunks + dual checkpoint journals, with final `active.kasf` assembly.
- Direct sequential writing to a user-selected final KASF file, without resume.
- Portable KCP1 checkpoint export/import.


## KASF v3.0 Rev.0.2.12 — Rev.0.2.2 UI alignment
- Restored the Rev.0.2.2-style settings layout inside the main “02 — エンコード設定” panel: Detail, Hybrid Recovery, SBD, MRA, KASE, Dual-Window, and GPO/GFRE controls.
- Removed the separately presented 02-B feature-policy control panel. Engine policy fields remain internal hidden inputs.
- Added a per-control compatibility adapter mapping the legacy UI controls to the newer internal AUTO/ON/OFF feature engine; editing one legacy setting leaves unrelated restored v3 policy values untouched. KASE AUTO remains checked in the legacy UI because the old checkbox means “allow only at Precision/Extreme”, not force at Optimized.
- Reordered KRM and Stage11 panels to the Rev.0.2.2 flow (after 05 diagnostics, before 06 MRA report / 07 output). Moved storage management after the primary output panel.
- Kept KCP1 format and v2-compatible config projection. The v3-only independent HPSS+Kalman mode is preserved as a non-matching sentinel for v2 resume safety, not mislabeled as JARS.


## 2026-12-10 — Rev.0.2.16 source-recovery repackaging

- Added the complete recovered WASM source-package archive under `wasm/recovered-source/provenance/`.
- Retained the directly usable C++ source, Clang/Emscripten build scripts, HTML embed utility, and reproduction test in `wasm/recovered-source/`.
- Updated the WASM manifest and recovery documentation to record the recovered source and exact Clang 17 reproduction.
- No KASF runtime code, KRM code, embedded WASM bytes, or serialization format changed.
