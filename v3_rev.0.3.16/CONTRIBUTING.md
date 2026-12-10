# KASF Contribution Guide

## Development baseline

- Current development target: KASF v3.0 Rev.0.2.5.
- Keep the delivery archive shape: one top-level project folder containing the HTML app, `tests/`, release notes, audit report, patch, license, and checksums.
- Keep the application as a self-contained offline HTML file unless a separately approved design change explicitly authorizes a packaging change.
- Keep all three persistent storage routes (OPFS, physical-folder checkpoints, direct sequential file output) and the separate Blob fallback. Do not change KASF v1 serialization or Reader v1.2 behavior without a separately reviewed compatibility proposal.

## Branch model

- `main`: reviewed stable release snapshots.
- `develop`: integration branch for the next revision.
- `feature/qrp-policy`: QRP and residual-recovery behavior.
- `feature/jars-recovery`: HPSS, Kalman, and JARS integration.
- `feature/sbd-mra`: SBD / MRA changes.
- `feature/kase`: KASE-2.1 search and budget changes.
- `feature/phase-refine`: PPR and GPO/GFRE.
- `feature/krm-bridge`: KRM / Stage12 integration experiments.
- `fix/storage-*`: narrowly scoped storage / checkpoint fixes.

Create a focused branch from `develop`, make one coherent change, run `./RUN_TESTS.sh`, and open a Pull Request back to `develop`. Promote `develop` to `main` only after the release audit and regression suite pass.

## Parallel work rules

The HTML application is intentionally still a single file in this package. Parallel branches are useful, but two contributors editing the same HTML region will create merge conflicts. Assign non-overlapping feature sections where possible. Stage12 browser changes must keep the Python reference implementation and normalized input contract intact. Changes to shared worker orchestration, Reader, serializer, OPFS, physical-folder storage, direct-file streaming, KCP, or checkpoint-key semantics require an integration owner and a dedicated review.

Do not manually merge unrelated code by replacing large sections. Review the diff and retain neighboring changes. Never accept a merge that silently drops an existing control, Worker message, error path, storage invariant, or test.

## Runtime configuration invariant

Numerical execution settings such as WASM vs JavaScript and nested Feature Policy requests must be captured in the immutable job configuration, deep-compared for checkpoint compatibility, and passed explicitly to every Worker instance. A Worker recycled between chunks must not reread mutable UI settings.

## Required checks for a feature PR

1. State the feature's AUTO / ON / OFF behavior and its quality-profile defaults.
2. State dependencies and whether an explicit OFF overrides automatic integration.
3. Record processing-budget implications and fallback behavior.
4. Preserve exact KASF v1 Reader-domain final evaluation for candidate acceptance.
5. Add or update automated tests.
6. Run the full `./RUN_TESTS.sh` suite and include its output in the PR description.
7. Update `CHANGELOG.md` and `AUDIT_REPORT-ja.md` when behavior, compatibility, storage, or safety gates change.

## License

The repository is marked `GPL-3.0-only`. Contributions submitted through Pull Requests are intended to be distributed under that license. Contributors must only submit code they have the right to contribute. Do not copy external code or binaries without recording provenance and license compatibility.


## WASM changes

- Keep `wasm/kasf-kernel-original.wasm` immutable as the forensic baseline unless a separately reviewed replacement is approved.
- Run `node tools/audit-wasm.cjs` and `./RUN_TESTS.sh` before opening a pull request that touches the embedded WASM block or its adapter.
- Do not label LLVM disassembly or hand-written compatibility code as the original C/C++ source.
- A replacement kernel must include source files, pinned compiler/linker versions, exact build flags, dependency/license inventory, and differential tests against the preserved module.
- Do not switch the default runtime binary until every exported function used by the adapter has numerical and boundary-condition coverage.
- Any clean-room reimplementation must be clearly identified as a reimplementation, not recovered upstream source.
