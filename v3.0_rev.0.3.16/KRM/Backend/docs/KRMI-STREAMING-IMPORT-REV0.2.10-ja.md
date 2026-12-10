# KRM-IF v0.1/v0.2 Browser Stream Import — Rev.0.2.10

## Purpose

Remove the former browser external-import ceiling of 65,536 samples per channel without retaining complete Source, Base, and Residual arrays in JavaScript memory. The new route applies only to integer PCM KRM-IF v0.1/v0.2 and a matching classic RIFF/WAVE integer PCM file.

## Read sequence

1. Read the 16-byte KRM-IF header using `File.slice(0, 16)`.
2. Read the bounded UTF-8 JSON Manifest (maximum 16 MiB), validate format revision and metadata, then compute exact expected container length.
3. Read each 40-byte `BLK1` header in index order. Check start sample, count, channel count, flags, and payload lengths.
4. Read Base and Residual payloads for one block only. Check each CRC-32C before decoding.
5. Read the corresponding interleaved original WAV sample range. Reconstruct `Source = Base + Residual`, validate signed PCM bounds, and compare its canonical little-endian PCM bytes to the WAV bytes.
6. Update incremental SHA-256 states for Source and Base PCM; for v0.2 also update Base and Residual payload SHA-256 states. Finalize and compare each digest to the Manifest.
7. Retain the file handle, Manifest, and compact block offsets. Do not retain all decoded PCM arrays.

## Lazy residual ranges

`readResidualRange(channel, start, end)` jumps to the first intersecting block and reads only the chosen channel's interleaved-by-block planar int64 subrange. Stage11 segmented processing uses this provider, normalizes the selected channel's integer Residual by `2^(bits-1)`, and processes one 5/10/15-second analysis segment at a time.

## Integrity semantics

- v0.1: Base/Residual block CRC-32C; reconstructed Source PCM and Base PCM SHA-256; source sample-by-sample comparison with original WAV.
- v0.2: all v0.1 checks plus SHA-256 over Base and Residual payload streams.
- The Source PCM SHA is calculated over canonical interleaved signed PCM bytes in little-endian order; raw WAV file SHA-256 is not used. For PCM8 WAV, bytes are unsigned on disk and are centered to signed PCM for KRM-IF arithmetic, then converted back for the exact byte comparison.
- A WAV may contain samples beyond the KRM-IF captured range. Only the captured range participates in Source PCM equality; if Manifest provenance declares the full original WAV sample count, it must equal the WAV's count.

## Limits

- WAV support: classic RIFF/WAVE integer PCM 8/16/24/32-bit, 1–8 channels, one `data` chunk, either standard PCM or PCM WAVE_FORMAT_EXTENSIBLE. RF64, IEEE Float32 WAV, multiple `data` chunks, and compressed WAV are rejected.
- The parser caps the Manifest at 16 MiB, chunk size at 131,072 samples/channel, and channels at 8. The total container sample count is represented by a safe JavaScript integer and must match exact file geometry.
- This is bounded input validation, not a hard browser-memory guarantee. A block still requires Base, Residual, original WAV and reconstruction working buffers. Stage11's gzip output Blob and Workbench's parsed normalized JSON can be large and remain browser-managed memory.
- Canonical Stage11 mode remains a first-65,536-sample prefix. Full captured-range analysis is available through the segment-local median experimental profile, which is not numerically equivalent to the whole-recording Stage11 median and can split candidate regions at segment boundaries.
