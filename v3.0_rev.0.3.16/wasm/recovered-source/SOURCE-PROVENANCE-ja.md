# WASM Source Provenance — KASF v3.0 Rev.0.2.16

## Recovered source archive

The complete retained source package used for recovery is included at:

`wasm/recovered-source/provenance/KASF-Rev0.9.20-Temporal-Guards-SourcePackage-WASM-BuildFix.zip`

Original archive filename: `KASF-Rev0.9.20-Temporal-Guards-SourcePackage-WASM-BuildFix.zip`

- Archive size: 1,442,984 bytes
- Archive SHA-256: `966d6f6ba93470b10d82954e2c88faf82f8f36e12d8aff4d092041d3db61ebd9`
- Original source path inside that archive: `KASF-Rev0.9.19-Three-Worker/src/kasf_wasm.cpp`
- Recovered C++ file size: 24,255 bytes
- Recovered C++ SHA-256: `19a7801fd363051fa6edb3c165e7a90b1c9cc5c8edfec4cf2bb5b6c188930f4d`

The directly usable source and build tools are also provided in `wasm/recovered-source/`.
The nested archive preserves the original package layout, historical build/test scripts,
comparison materials, and their surrounding provenance.

## Binary reproduction

- Preserved WASM: 17,706 bytes
- Preserved WASM SHA-256: `2a7724def5d3026d08d03a5c0fc0e958d9c627e1266f60e62e35dd06431d4bd4`
- Compiler used for the reproduction: Clang 17.0.0
- Target: `wasm32-unknown-unknown`
- Reproduction command: `bash wasm/recovered-source/build-validate.sh`

The recovered C++ source was rebuilt and the resulting binary matched the preserved
WASM byte-for-byte. The HTML embed check also passed.

## Scope

This repackaging does not change the KASF v3.0 Rev.0.2.16 application logic,
embedded WASM payload, KRM implementation, or serialization formats. It adds
the recovered source archive and provenance material so the binary can be
audited and rebuilt from the package.

The Emscripten script is retained, but an Emscripten build was not executed in
the validation environment because `em++` was unavailable.
