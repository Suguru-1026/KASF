# KCP1 compatibility — KASF v3.0 Rev.0.2.12

## Purpose

Rev.0.2.12 exposes the Rev.0.2.2-style controls inside the existing 02 — Encode Settings panel. The newer AUTO/ON/OFF feature-policy inputs remain hidden internal state. A per-control adapter maps only the edited legacy control into internal state, so editing one visible setting cannot overwrite unrelated v3-only state restored from KCP.

## KCP1 wire format

No binary format change was made:

- KCP1 magic and version remain unchanged.
- Partial KASF payload and record layout remain unchanged.
- Metadata `format` remains `KASF-KCP-1`.
- `metaCRC32C` still covers the complete JSON metadata object except the `metaCRC32C` field itself.

## Metadata config fields

`configKey` is a JSON string containing exactly the KASF v2 Rev.0.9.21 field set, in its original insertion order. This is necessary because v2 resume uses strict string equality (`resumeMeta.configKey === configKey`).

`engineConfigKey` is an additive JSON string containing the full v3 engine snapshot, including nested feature policy and v3-only settings. v2 Rev.0.9.21 does not inspect this property, but its structural metadata validator accepts unknown additional properties and validates the full metadata CRC. v3 checks `engineConfigKey` when it exists; old v2 checkpoints without it remain eligible for legacy-key resume matching.

## Cross-version behavior

### v2 Rev.0.9.21 reading a v3 KCP

The v2 importer can structurally read the KCP1 file and validate its metadata CRC. Its UI does not automatically restore saved configuration: the user must select the same source audio and manually match the legacy settings before resume. Resume also requires matching source fingerprint and plan key.

The v3 `experimentMode='both'` mode means independent HPSS + Kalman with JARS disabled. v2 exposes only `off`, `hpss`, `kalman`, and `jars`, where `jars` is a combined algorithm rather than the independent mode. The v3 legacy `configKey` therefore uses `__v3_independent_hpss_kalman__` for this case. The KCP file remains importable, but the v2 strict config comparison cannot accidentally pass by choosing JARS. Resume is intentionally blocked for this unrepresentable mode.

For representable modes, the legacy projection preserves the v2 field order and mapped values so that v2 can resume when its source, plan, and settings really match.

### v3 reading a v2 KCP

Old v2 KCP files do not contain `engineConfigKey`. The v3 importer maps the legacy values into hidden feature-policy inputs (HPSS/Kalman/JARS, QRP, SBD, MRA, KASE, PPR/GPO, Dual-Window), restores the shared engine settings, then reflects representable values into the Rev.0.2.2-style controls. The legacy KASE checkbox remains checked for AUTO because it means "allow at Precision/Extreme", not force KASE at Optimized. v3 then compares the legacy key; if no v3 extension exists, it does not invent one.

### v3 reading a v3 KCP

The importer restores the full `engineConfigKey` snapshot. Resume requires both the legacy projection and the v3 engine snapshot to match.

## Validation

The release test compares the projected legacy key order against the exact v2 Rev.0.9.21 config builder and executes its actual `structuralCheck()` against a KCP1 metadata fixture containing `engineConfigKey`. The test also verifies the strict v2 `configKey` comparison and KCP1 marker.

This validates metadata interoperability and config matching, not a complete real-world cross-version interrupted audio render on a Chromebook. Full end-to-end v2/v3 resume under real audio workloads has not been certified.


## Rev.0.2.12 UI adapter note
KCP import restores the internal engine snapshot first and reflects representable settings into the Rev.0.2.2-style UI. A v3-only independent HPSS+Kalman state is shown using a restore-only hidden option; the KCP legacy config projection keeps the `__v3_independent_hpss_kalman__` sentinel so v2 cannot resume it as JARS. Visible control edits update only the corresponding internal policy fields, preserving unrelated restored v3 state.


## Rev.0.2.13 — physical checkpoint folder settings restoration

The physical-disk folder path now follows the v2 legacy-settings restoration pattern:

1. The user selects the parent folder containing `KASF_Rev099/`.
2. The application reads `checkpoint.a.json` and `checkpoint.b.json`, validates their journal structure and orders structurally valid candidates by `generation`.
3. `configKey` is parsed and mapped to the v3 internal Feature Policy and shared controls. If `engineConfigKey` exists, the full v3 snapshot is preferred. Old v2 metadata without it remains supported. Folder selection does not change or truncate payload files.
4. The original audio must still be selected before resume. At that point the application verifies the committed `header.bin` / `chunk-*.bin` payload CRCs, source fingerprint, legacy config projection, optional v3 engine snapshot and saved plan. If the newest generation's payload is invalid, it falls back to the previous valid generation.

### Physical JSON size versus KCP1 metadata size

Standalone physical-disk journal files are ordinary `checkpoint.a.json` / `checkpoint.b.json` files. They are not the metadata section of a portable `.kcp` file. Their size is not restricted to 8 MiB; old v2 folders with large reports and chunk statistics remain readable. Missing `metaCRC32C` is accepted for legacy metadata after structural validation; newly written physical journals include `metaCRC32C`. Payload CRC is checked on resume or KCP export, not during settings-only folder selection.

The 8 MiB limit remains on OPFS journal metadata and on the portable KCP1 metadata section. A physical checkpoint folder and a `.kcp` container therefore have different metadata-size constraints.

### Settings restoration versus resume validation

Restoring settings into the controls is not an unconditional resume. Actual continuation still requires the original source audio and must pass the source fingerprint, configKey / engineConfigKey, saved plan and committed chunk CRC checks.
