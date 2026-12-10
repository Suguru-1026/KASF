# WASM build pipeline — verification record

Date: 2026-12-10

## Recovered inputs

- Original source: `kasf_wasm.cpp`, recovered from the retained Rev.0.9.20 source package.
- Validation build: Clang 17, `wasm32-unknown-unknown`.
- Embedded comparison target: `KASF-v3.0-Rev0.2.16.html`.

## Results

- `bash wasm/recovered-source/build-validate.sh`: PASS.
- Output size: 17,706 bytes.
- Output SHA-256: `2a7724def5d3026d08d03a5c0fc0e958d9c627e1266f60e62e35dd06431d4bd4`.
- Exact byte comparison with the preserved WASM: PASS.
- HTML embed verification with `embed_wasm.py --check`: PASS.
- The same hash was independently measured from the Rev.0.9.20 and Rev.0.9.21 HTML payloads.

## Not run

The Emscripten production build was not run because `em++` was not available in the validation environment. The recovered Emscripten script is retained for a later toolchain-specific check.

## Source archive preservation

- Original source package archive SHA-256: `966d6f6ba93470b10d82954e2c88faf82f8f36e12d8aff4d092041d3db61ebd9`.
- Recovered C++ source SHA-256: `19a7801fd363051fa6edb3c165e7a90b1c9cc5c8edfec4cf2bb5b6c188930f4d`.
- The complete original source package is included under `wasm/recovered-source/provenance/`.
