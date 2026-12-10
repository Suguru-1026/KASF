# KASF WASM source build pipeline

## Recovered source

- C++ source: `kasf_wasm.cpp`
- Project HTML: `../../KASF-v3.0-Rev0.2.16.html`
- Embedded payload marker: `<script id="kasf-wasm-binary" type="text/plain">`
- Preserved reference binary: `../kasf-kernel-original.wasm`
- Clang validation build: `build/kasf-kernel-rebuilt.wasm`

The source file was recovered from the retained KASF Rev.0.9.20 source package. Its compiled WebAssembly payload matches the embedded Rev.0.9.20, Rev.0.9.21 and Rev.0.2.16 payloads byte-for-byte.

## Clang validation build

From the Rev.0.2.16 project root:

```bash
bash wasm/recovered-source/build-validate.sh
```

The default script targets this package's HTML and runs the embed tool in both write and `--check` modes. `CLANGXX`, `KASF_HTML`, and `KASF_WASM_OUT` can be overridden.

## Build flags

The validated Clang invocation targets `wasm32-unknown-unknown` and uses:

- `-O3 -msimd128 -ffp-contract=off`
- `-fno-exceptions -fno-rtti -nostdlib`
- no entry point; exported linear memory and the 13 kernel functions
- initial memory 16 MiB; maximum memory 256 MiB; stripped output

The exact export list is in `build-validate.sh`.

## Emscripten production build

```bash
bash wasm/recovered-source/build-emscripten.sh
```

The script uses standalone WASM, SIMD128, memory growth, 16 MiB initial memory and a 256 MiB maximum. The Emscripten script was recovered, but an Emscripten build has not been executed in the validation environment because `em++` was unavailable.

## Reproduced result

- Output size: 17,706 bytes.
- SHA-256: `2a7724def5d3026d08d03a5c0fc0e958d9c627e1266f60e62e35dd06431d4bd4`.
- Exact byte comparison with `wasm/kasf-kernel-original.wasm`: PASS.
- Embedded HTML payload check: PASS.


## Original recovery archive

The full original recovery source package is preserved at `wasm/recovered-source/provenance/KASF-Rev0.9.20-Temporal-Guards-SourcePackage-WASM-BuildFix.zip`.
It retains the original source-package directory layout, the source archive's build scripts, WASM-focused tests, and historical comparison artifacts. The directly runnable Rev.0.2.16 build script remains the one in this directory.
See `wasm/recovered-source/SOURCE-PROVENANCE-ja.md` for archive and source hashes.
