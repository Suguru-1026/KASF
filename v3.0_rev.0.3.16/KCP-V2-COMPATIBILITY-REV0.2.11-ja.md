# KCP1 compatibility — KASF v3.0 Rev.0.2.11

## Purpose

The visible 02-B feature-policy panel was removed without deleting its engine controls. Its controls remain hidden internal inputs initialized to AUTO. This keeps the quality-based feature resolver deterministic while preventing user changes from silently changing checkpoint policy.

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

Old v2 KCP files do not contain `engineConfigKey`. The v3 importer maps the legacy values into hidden AUTO policy inputs (HPSS/Kalman/JARS, QRP, SBD, MRA, KASE, PPR/GPO, Dual-Window) and restores the shared engine settings. v3 then compares the legacy key; if no v3 extension exists, it does not invent one.

### v3 reading a v3 KCP

The importer restores the full `engineConfigKey` snapshot. Resume requires both the legacy projection and the v3 engine snapshot to match.

## Validation

The release test compares the projected legacy key order against the exact v2 Rev.0.9.21 config builder and executes its actual `structuralCheck()` against a KCP1 metadata fixture containing `engineConfigKey`. The test also verifies the strict v2 `configKey` comparison and KCP1 marker.

This validates metadata interoperability and config matching, not a complete real-world cross-version interrupted audio render on a Chromebook. Full end-to-end v2/v3 resume under real audio workloads has not been certified.
