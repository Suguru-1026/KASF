# KPM ↔ MRA Integration Contract 1.0.0

Status: **proposed stable adapter surface for the KPM Rev.0.1.9 Alpha package**.
MRA source code is not changed by this package.

## Responsibility boundary

KPM emits diagnostic features. MRA remains the only decision authority. The
adapter deliberately emits `kpm_verdict: null` and `confidence: null`; it does
not classify an encoding as improved, degraded, neutral, acceptable, or failed.

The adapter currently exposes:

1. Per-channel sample-domain MSE, NMSE, SNR, peak absolute error, and RMS.
2. Multi-resolution STFT magnitude difference for configured frame sizes.
3. Optional per-channel/per-band response comparisons through the experimental
   dcGC filterbank, but only when acoustic calibration is provided.

The band-response features are not validated auditory excitation patterns,
masking thresholds, loudness values, or perceptual-quality scores. There is no
cross-band masking, cross-channel auditory interaction, or stereo-spatial model.

## Python API

```python
from kpm import (
    Audio,
    AcousticCalibration,
    KPMIntegrationConfig,
    KPMMRAAdapter,
)

reference = Audio(reference_samples, sample_rate=48000, layout="stereo")
reconstructed = Audio(reader_output, sample_rate=48000, layout="stereo")

adapter = KPMMRAAdapter(KPMIntegrationConfig(
    threads=2,
    max_chunk_samples=4096,
    analysis_chunk_samples=16384,
))

# Without calibration, signal-domain and STFT features are returned;
# the dcGC stage is explicitly skipped.
result = adapter.analyze_pair(reference, reconstructed)

# Only supply this when the capture/playback chain has actually been
# calibrated. It means: one numeric sample unit corresponds to 2.0e-5 Pa.
calibration = AcousticCalibration(
    pascal_per_unit=2.0e-5,
    description="Measured capture-chain calibration identifier or notes",
)
result = adapter.analyze_pair(
    reference,
    reconstructed,
    calibration=calibration,
)

# JSON-compatible dict or string for an MRA IPC boundary / logging.
record = result.to_dict()
json_text = result.to_json()
```

`Audio.samples` are sample-major: `(samples, channels)`, or a 1-D vector for
mono. Reference and reconstruction must have exactly matching sample rate,
channel count, and sample shape. There is no implicit resampling, alignment,
normalization, or downmixing.

## Acoustic calibration and units

`AcousticCalibration.pascal_per_unit` maps the numeric input sample unit to Pa:

`pressure_ratio = sample_value * pascal_per_input_unit / 20e-6`

The same calibration is applied to both signals. It must be supplied from the
actual acquisition/reproduction calibration; KPM does not infer it from peak
values or a nominal digital full-scale value. When it is absent, dcGC is not
run and the result records `skipped_missing_acoustic_calibration`.

This is important because the current dcGC control path uses calibrated
pressure-amplitude units and a 30–70 dB SPL parameter-fitting interval. Raw
PCM or dBFS must not be passed as though it were dB SPL.

## JSON result schema

- Schema ID: `org.openai.kpm.mra-result`
- Version: `1.0.0`
- JSON Schema: [`schemas/mra-result.schema.json`](../schemas/mra-result.schema.json)

Consumers should dispatch on both schema ID and version. Unknown versions
should be rejected or handled by an explicit compatibility layer. Optional
stages are represented with a `null` metric block plus a capability/status
entry; missing stages must not be interpreted as a zero score.

Core fields:

- `engine`: producer identity and KPM revision.
- `execution`: processing status and explicit MRA decision authority.
- `input`: sample rate, dimensions, layouts, and calibration metadata.
- `metrics.signal_domain`: source-domain per-channel metrics.
- `metrics.multi_resolution_spectral_difference`: relative STFT magnitude
  differences; a `null` means the input was too short for that frame size.
- `metrics.dcgc`: optional experimental band-response diagnostics.
- `capabilities`: implemented / experimental / unavailable stage map.
- `interpretation`: explicit statement that KPM provides features only.
- `warnings`: machine-readable caveats as strings.

## MRA integration sequence

1. Obtain original and KASF Reader reconstruction arrays and their sample-rate
   and channel metadata.
2. Wrap them in `kpm.Audio` without modifying alignment, gain, or channels.
3. Call `KPMMRAAdapter.analyze_pair(...)`.
4. Convert `KPMAnalysisResult.to_dict()` or `.to_json()` into MRA's internal
   feature-ingestion boundary.
5. Let MRA combine these diagnostics with its own checks and make the final
   decision. Preserve the engine revision, schema version, and warnings in logs.

## Compatibility and limitations

- The adapter has no dependency on MRA internals and changes no MRA code.
- The current implementation is a synchronous, one-shot pair analysis API;
  it processes the dcGC bank in bounded chunks but does not expose a job queue.
- KPM Rev.0.1.9 Alpha is still a research prototype, not a complete KPM model.
- No ISO/IEC/ITU conformity or listener-independent perceptual validity is
  claimed. Subjective validation remains outstanding.
- The JSON schema is the integration boundary; Python object internals and
  native checkpoint layouts are not part of the MRA contract.