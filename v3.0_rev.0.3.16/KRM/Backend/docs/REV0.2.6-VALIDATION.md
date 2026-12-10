# KASF v3.0 Rev.0.2.6 — KRM validation addendum

Date: 2026-11-21

## Changes

- KRM-IF Stage11 bridge: deterministic short-clip profiles, explicitly noncanonical.
- KRM-IF bridge: allocate/normalize only the selected residual channel.
- Launcher scripts `RUN_KRM_TESTS.sh` and `RUN_TESTS.sh` have executable mode.

## Tests

- `bash RUN_KRM_TESTS.sh`: **120/120 Python tests PASS**, KRM Browser Trial PASS, Stage12 JavaScript 18/18 PASS, Stage12 Worker PASS, KRM-IF verify/restore PASS, compileall and CLI smoke checks PASS.
- `bash RUN_TESTS.sh`: **ALL TESTS PASSED**, including OPFS, physical-folder, direct-file, Blob, KCP, worker merge, WASM provenance, KRM browser, Stage12 and Worker checks.
- Added 880-sample short-clip test: 512/128 profile, 3 frames.
- Added 383-sample rejection test.

## Scope limits

- No non-44.1-kHz resampling was added.
- No Chromebook performance certification was performed.
- Stage12 remains bounded by its existing active-cell cap and in-memory processing design.
- Reduced-resolution short-clip results are marked noncanonical and are not claimed equivalent to 2048/512 results.
- KASF v1 storage, Reader v1.2, preserved WASM and the Rev.0.1.3 storage baseline were not modified.
