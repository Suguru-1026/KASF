from __future__ import annotations

import json
import numpy as np
import pytest

from kpm import (
    AcousticCalibration,
    Audio,
    KPMIntegrationConfig,
    KPMIntegrationError,
    KPMMRAAdapter,
    MRA_RESULT_SCHEMA_VERSION,
)


def _pair(sample_rate: int = 48000, channels: int = 1, length: int = 4096):
    t = np.arange(length, dtype=np.float64) / sample_rate
    base = np.stack([
        0.2 * np.sin(2 * np.pi * (440.0 + 220.0 * ch) * t)
        for ch in range(channels)
    ], axis=1)
    rebuilt = base.copy()
    rebuilt[length // 3:, :] *= 0.99
    return (
        Audio(base, sample_rate, layout="test-layout"),
        Audio(rebuilt, sample_rate, layout="test-layout"),
    )


def test_uncalibrated_adapter_returns_signal_and_spectral_features_only():
    reference, reconstructed = _pair()
    result = KPMMRAAdapter(KPMIntegrationConfig(frame_sizes=(256, 512))).analyze_pair(
        reference, reconstructed
    )
    payload = result.to_dict()
    assert payload["schema"]["version"] == MRA_RESULT_SCHEMA_VERSION
    assert payload["execution"]["decision_authority"] == "MRA"
    assert payload["execution"]["kpm_verdict"] is None
    assert payload["metrics"]["dcgc"] is None
    assert payload["capabilities"]["dcgc_band_response"] == "skipped_missing_acoustic_calibration"
    assert len(payload["metrics"]["signal_domain"]["per_channel"]) == 1
    assert payload["metrics"]["signal_domain"]["per_channel"][0]["mse"] > 0
    json.loads(result.to_json())


def test_calibrated_adapter_produces_per_channel_band_records():
    reference, reconstructed = _pair(channels=2, length=4096)
    adapter = KPMMRAAdapter(KPMIntegrationConfig(
        band_centers_hz=(100.0, 440.0, 2000.0),
        threads=1,
        max_chunk_samples=257,
        analysis_chunk_samples=1024,
        frame_sizes=(256, 512),
    ))
    result = adapter.analyze_pair(
        reference,
        reconstructed,
        calibration=AcousticCalibration(2.0e-5, "test calibration"),
    )
    payload = result.to_dict()
    dcgc = payload["metrics"]["dcgc"]
    assert dcgc is not None
    assert dcgc["filterbank"]["stream_count"] == 6
    assert len(dcgc["comparison"]["bands"]) == 6
    assert [x["input_channel_index"] for x in dcgc["comparison"]["bands"]] == [0, 0, 0, 1, 1, 1]
    assert payload["input"]["calibration_applied_to_dcgc"] is True
    assert payload["execution"]["kpm_verdict"] is None
    assert all(np.isfinite(b["relative_response_error"]) for b in dcgc["comparison"]["bands"])
    json.loads(result.to_json())


def test_identical_signal_has_zero_source_domain_and_band_error():
    t = np.arange(2048, dtype=np.float64) / 48000
    x = 0.15 * np.sin(2 * np.pi * 1000 * t)
    audio = Audio(x, 48000, layout="mono")
    result = KPMMRAAdapter(KPMIntegrationConfig(
        band_centers_hz=(440.0, 1000.0),
        frame_sizes=(256,),
    )).analyze_pair(audio, audio, calibration=AcousticCalibration(1e-5))
    payload = result.to_dict()
    assert payload["metrics"]["signal_domain"]["per_channel"][0]["mse"] == 0.0
    for band in payload["metrics"]["dcgc"]["comparison"]["bands"]:
        assert band["relative_response_error"] == pytest.approx(0.0, abs=1e-12)
        assert band["response_energy_delta_db"] == pytest.approx(0.0, abs=1e-12)


def test_no_implicit_rate_channel_or_length_reconciliation():
    reference, reconstructed = _pair()
    adapter = KPMMRAAdapter()
    with pytest.raises(ValueError, match="Sample-rate mismatch"):
        adapter.analyze_pair(reference, Audio(reconstructed.samples, 44100))
    with pytest.raises(ValueError, match="Channel-count mismatch"):
        adapter.analyze_pair(reference, Audio(np.column_stack([reconstructed.samples[:, 0]] * 2), 48000))
    with pytest.raises(ValueError, match="Length/shape mismatch"):
        adapter.analyze_pair(reference, Audio(reconstructed.samples[:-1], 48000))


def test_dcgc_can_be_disabled_without_calibration():
    reference, reconstructed = _pair()
    result = KPMMRAAdapter(KPMIntegrationConfig(dcgc_enabled=False)).analyze_pair(
        reference, reconstructed
    )
    payload = result.to_dict()
    assert payload["metrics"]["dcgc"] is None
    assert payload["capabilities"]["dcgc_band_response"] == "disabled_by_configuration"


def test_calibration_rejects_non_positive_or_non_finite_values():
    for value in (0.0, -1.0, np.nan, np.inf):
        with pytest.raises(ValueError):
            AcousticCalibration(value)


def test_config_rejects_unsorted_or_invalid_bands():
    with pytest.raises(ValueError, match="strictly increasing"):
        KPMIntegrationConfig(band_centers_hz=(1000.0, 440.0))
    with pytest.raises(ValueError, match="positive"):
        KPMIntegrationConfig(threads=0)


def test_invalid_configured_dcgc_center_is_reported_as_integration_error():
    reference, reconstructed = _pair()
    adapter = KPMMRAAdapter(KPMIntegrationConfig(band_centers_hz=(24000.0,)))
    with pytest.raises(KPMIntegrationError, match="not supported"):
        adapter.analyze_pair(reference, reconstructed, calibration=AcousticCalibration(1e-5))


def test_short_signal_reports_unavailable_stft_frames_as_null_not_nan():
    reference, reconstructed = _pair(length=128)
    payload = KPMMRAAdapter(KPMIntegrationConfig(frame_sizes=(256, 512))).analyze_pair(
        reference, reconstructed
    ).to_dict()
    values = payload["metrics"]["multi_resolution_spectral_difference"]["relative_difference_by_frame_size"]
    assert values == {"256": [None], "512": [None]}
    json.dumps(payload, allow_nan=False)
