"""Minimal, versioned KPM-to-MRA adapter surface.

This module deliberately does not implement an MRA decision.  It returns
machine-readable diagnostic features and leaves all pass/fail or improved /
degraded decisions to the caller.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from typing import Any, Sequence

import numpy as np

from . import (
    Audio,
    KPMInputError,
    erb_centers,
    multiresolution_spectral_difference,
    signal_metrics,
    validate_pair,
)
from .dcgc import DCGCChannel
from .dcgc_stream import DCGCStreamBank


MRA_RESULT_SCHEMA_VERSION = "1.0.0"
KPM_ENGINE_ID = "kpm-research-core"
KPM_ENGINE_REVISION = "0.1.9-alpha"
PRESSURE_REFERENCE_PA = 20e-6


class KPMIntegrationError(RuntimeError):
    """Raised when a configured KPM integration stage cannot be completed."""


@dataclass(frozen=True)
class AcousticCalibration:
    """Map the numeric sample unit to acoustic pressure.

    ``pascal_per_unit`` means that a sample value of +1.0 represents this many
    pascals. The same calibration is applied to reference and reconstruction.
    It must come from the capture/playback chain; it is never inferred from
    peak level or normalized automatically.
    """

    pascal_per_unit: float
    description: str = ""

    def __post_init__(self) -> None:
        value = float(self.pascal_per_unit)
        if not math.isfinite(value) or value <= 0.0:
            raise ValueError("pascal_per_unit must be finite and positive")
        if not isinstance(self.description, str):
            raise TypeError("description must be a string")
        object.__setattr__(self, "pascal_per_unit", value)

    @property
    def pressure_ratio_per_unit(self) -> float:
        """Convert numeric input units to pressure ratios relative to 20 µPa."""
        return self.pascal_per_unit / PRESSURE_REFERENCE_PA

    def to_dict(self) -> dict[str, Any]:
        return {
            "pascal_per_input_unit": self.pascal_per_unit,
            "reference_pressure_pa": PRESSURE_REFERENCE_PA,
            "description": self.description,
        }


@dataclass(frozen=True)
class KPMIntegrationConfig:
    """Execution settings for the minimum MRA-facing analysis adapter."""

    band_centers_hz: tuple[float, ...] | None = None
    threads: int = 1
    max_chunk_samples: int = 4096
    analysis_chunk_samples: int = 16384
    frame_sizes: tuple[int, ...] = (256, 512, 1024, 2048)
    dcgc_enabled: bool = True

    def __post_init__(self) -> None:
        for name in ("threads", "max_chunk_samples", "analysis_chunk_samples"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, np.integer)) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if self.threads > 256:
            raise ValueError("threads must not exceed 256")
        if not isinstance(self.dcgc_enabled, bool):
            raise TypeError("dcgc_enabled must be bool")

        frames = tuple(self.frame_sizes)
        if not frames:
            raise ValueError("frame_sizes must not be empty")
        if any(isinstance(n, bool) or not isinstance(n, (int, np.integer)) or n < 16 for n in frames):
            raise ValueError("frame_sizes must contain integers >= 16")
        if len(set(int(n) for n in frames)) != len(frames):
            raise ValueError("frame_sizes must be unique")
        object.__setattr__(self, "frame_sizes", tuple(int(n) for n in frames))

        if self.band_centers_hz is not None:
            centers = tuple(float(f) for f in self.band_centers_hz)
            if not centers:
                raise ValueError("band_centers_hz must not be empty")
            values = np.asarray(centers, dtype=np.float64)
            if np.any(~np.isfinite(values)) or np.any(values <= 0.0):
                raise ValueError("band centers must be finite and positive")
            if np.any(np.diff(values) <= 0.0):
                raise ValueError("band_centers_hz must be strictly increasing")
            object.__setattr__(self, "band_centers_hz", centers)


@dataclass(frozen=True)
class KPMAnalysisResult:
    """JSON-serializable diagnostic result intended for MRA ingestion."""

    payload: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        # All values are constructed as JSON-native values by the adapter.
        return json.loads(json.dumps(self.payload, allow_nan=False))

    def to_json(self, *, indent: int | None = 2) -> str:
        return json.dumps(self.payload, ensure_ascii=False, allow_nan=False, indent=indent)


class KPMMRAAdapter:
    """Run available KPM diagnostics and return an MRA-facing feature record.

    MRA remains the decision authority. This adapter does not generate a
    perceptual verdict, score, pass/fail result, or confidence estimate.
    """

    def __init__(self, config: KPMIntegrationConfig | None = None) -> None:
        self.config = config or KPMIntegrationConfig()

    def analyze_pair(
        self,
        reference: Audio,
        reconstructed: Audio,
        *,
        calibration: AcousticCalibration | None = None,
    ) -> KPMAnalysisResult:
        if not isinstance(reference, Audio) or not isinstance(reconstructed, Audio):
            raise TypeError("reference and reconstructed must be kpm.Audio instances")
        validate_pair(reference, reconstructed)

        raw_metrics = signal_metrics(reference, reconstructed)
        spectral_metrics = multiresolution_spectral_difference(
            reference,
            reconstructed,
            frame_sizes=self.config.frame_sizes,
            hop_fraction=0.5,
        )
        per_channel = []
        for channel in range(reference.channels):
            per_channel.append({
                "channel_index": channel,
                "mse": float(raw_metrics["mse_per_channel"][channel]),
                "nmse": _finite_or_none(raw_metrics["nmse_per_channel"][channel]),
                "snr_db": _finite_or_none(raw_metrics["snr_db_per_channel"][channel]),
                "peak_absolute_error": float(raw_metrics["peak_error_per_channel"][channel]),
                "reference_rms": float(raw_metrics["rms_reference_per_channel"][channel]),
                "reconstruction_rms": float(raw_metrics["rms_reconstructed_per_channel"][channel]),
            })

        spectral_by_frame = {}
        for frame_size, channel_values in spectral_metrics.items():
            spectral_by_frame[str(frame_size)] = [
                _finite_or_none(value) for value in channel_values
            ]

        warnings: list[str] = [
            "No automatic time alignment, gain normalization, resampling, or channel downmix is applied.",
            "Signal-domain metrics describe numeric sample differences, not perceived quality by themselves.",
        ]
        dcgc_record: dict[str, Any] | None = None
        if not self.config.dcgc_enabled:
            dcgc_status = "disabled_by_configuration"
        elif calibration is None:
            dcgc_status = "skipped_missing_acoustic_calibration"
            warnings.append(
                "dcGC analysis was skipped: calibrated pascal-per-input-unit metadata was not supplied. "
                "Uncalibrated PCM/dBFS is not treated as dB SPL."
            )
        else:
            if not isinstance(calibration, AcousticCalibration):
                raise TypeError("calibration must be an AcousticCalibration instance")
            dcgc_record = self._analyze_dcgc(reference, reconstructed, calibration)
            dcgc_status = "experimental_response_features_available"
            warnings.append(
                "dcGC band responses are outputs of an experimental research filterbank; "
                "they are not validated excitation patterns, masking thresholds, loudness scores, or perceptual verdicts."
            )

        capabilities = {
            "signal_domain_error": "implemented",
            "multi_resolution_spectral_difference": "implemented_research_metric",
            "dcgc_band_response": dcgc_status,
            "loudness": "not_implemented",
            "tonality": "not_implemented",
            "masking": "not_implemented",
            "temporal_perceptual_model": "not_implemented",
            "transient": "not_implemented",
            "noise_perception": "not_implemented",
            "stereo_spatial_perception": "not_implemented",
            "subjective_validation": "not_performed",
        }

        payload = {
            "schema": {
                "id": "org.openai.kpm.mra-result",
                "version": MRA_RESULT_SCHEMA_VERSION,
            },
            "engine": {
                "id": KPM_ENGINE_ID,
                "revision": KPM_ENGINE_REVISION,
                "status": "research_alpha_partial",
            },
            "execution": {
                "status": "completed",
                "analysis_mode": "reference_vs_reconstruction",
                "decision_authority": "MRA",
                "kpm_verdict": None,
                "confidence": None,
            },
            "input": {
                "sample_rate_hz": int(reference.sample_rate),
                "sample_count": int(reference.samples.shape[0]),
                "channel_count": int(reference.channels),
                "duration_seconds": float(reference.duration),
                "reference_layout": reference.layout,
                "reconstruction_layout": reconstructed.layout,
                "numeric_units": "caller_defined_sample_units",
                "calibration": calibration.to_dict() if calibration is not None else None,
                "calibration_applied_to_dcgc": dcgc_record is not None,
            },
            "metrics": {
                "signal_domain": {
                    "units": "input_sample_units",
                    "per_channel": per_channel,
                },
                "multi_resolution_spectral_difference": {
                    "definition": "||STFT(reference)-STFT(reconstruction)||_F / ||STFT(reference)||_F",
                    "window": "periodic_hann",
                    "hop_fraction": 0.5,
                    "relative_difference_by_frame_size": spectral_by_frame,
                },
                "dcgc": dcgc_record,
            },
            "capabilities": capabilities,
            "interpretation": {
                "role": "diagnostic_features_only",
                "perceptual_verdict_provided": False,
                "mra_must_make_final_decision": True,
                "unsupported_claims": [
                    "ISO/IEC/ITU conformity",
                    "complete psychoacoustic evaluation",
                    "listener-independent perceived-quality prediction",
                ],
            },
            "warnings": warnings,
        }
        return KPMAnalysisResult(payload)

    def _analyze_dcgc(
        self,
        reference: Audio,
        reconstructed: Audio,
        calibration: AcousticCalibration,
    ) -> dict[str, Any]:
        sample_rate = reference.sample_rate
        centers, models, skipped_centers = self._build_models(sample_rate)
        if not models:
            raise KPMIntegrationError(
                f"No usable dcGC center frequencies for sample rate {sample_rate} Hz"
            )
        stream_specs = [
            (channel, model)
            for channel in range(reference.channels)
            for model in models
        ]
        scale = calibration.pressure_ratio_per_unit
        stream_count = len(stream_specs)
        sum_ref_sq = np.zeros(stream_count, dtype=np.float64)
        sum_rec_sq = np.zeros(stream_count, dtype=np.float64)
        sum_diff_sq = np.zeros(stream_count, dtype=np.float64)
        peak_diff = np.zeros(stream_count, dtype=np.float64)

        with DCGCStreamBank(
            stream_specs,
            input_channels=reference.channels,
            max_chunk_samples=self.config.max_chunk_samples,
            threads=self.config.threads,
        ) as ref_bank, DCGCStreamBank(
            stream_specs,
            input_channels=reference.channels,
            max_chunk_samples=self.config.max_chunk_samples,
            threads=self.config.threads,
        ) as rec_bank:
            for start in range(0, reference.samples.shape[0], self.config.analysis_chunk_samples):
                stop = min(start + self.config.analysis_chunk_samples, reference.samples.shape[0])
                ref_chunk = np.ascontiguousarray(reference.samples[start:stop] * scale, dtype=np.float64)
                rec_chunk = np.ascontiguousarray(reconstructed.samples[start:stop] * scale, dtype=np.float64)
                ref_out = ref_bank.process(ref_chunk)
                rec_out = rec_bank.process(rec_chunk)
                if np.any(~np.isfinite(ref_out)) or np.any(~np.isfinite(rec_out)):
                    raise KPMIntegrationError("dcGC backend produced a non-finite response")
                difference = rec_out - ref_out
                sum_ref_sq += np.sum(ref_out * ref_out, axis=0)
                sum_rec_sq += np.sum(rec_out * rec_out, axis=0)
                sum_diff_sq += np.sum(difference * difference, axis=0)
                peak_diff = np.maximum(peak_diff, np.max(np.abs(difference), axis=0))

        band_records = []
        band_count = len(models)
        for stream_index, (input_channel, model) in enumerate(stream_specs):
            ref_energy = float(sum_ref_sq[stream_index])
            rec_energy = float(sum_rec_sq[stream_index])
            diff_energy = float(sum_diff_sq[stream_index])
            ref_rms = math.sqrt(ref_energy / reference.samples.shape[0])
            rec_rms = math.sqrt(rec_energy / reconstructed.samples.shape[0])
            relative_error = math.sqrt(diff_energy / ref_energy) if ref_energy > 0.0 else None
            energy_delta_db = (
                10.0 * math.log10(rec_energy / ref_energy)
                if ref_energy > 0.0 and rec_energy > 0.0
                else (0.0 if ref_energy == 0.0 and rec_energy == 0.0 else None)
            )
            band_records.append({
                "stream_index": stream_index,
                "input_channel_index": int(input_channel),
                "band_index": stream_index % band_count,
                "center_frequency_hz": float(model.asymptotic_hz),
                "reference_response_rms": ref_rms,
                "reconstruction_response_rms": rec_rms,
                "response_energy_delta_db": energy_delta_db,
                "relative_response_error": relative_error,
                "peak_absolute_response_difference": float(peak_diff[stream_index]),
                "reference_energy_is_zero": ref_energy == 0.0,
            })

        return {
            "method": "experimental_dcgc_filterbank_response_comparison",
            "input_conversion": {
                "equation": "pressure_ratio = sample_value * pascal_per_input_unit / 20e-6",
                "pressure_reference_pa": PRESSURE_REFERENCE_PA,
                "same_calibration_for_both_signals": True,
            },
            "filterbank": {
                "sample_rate_hz": int(sample_rate),
                "input_channels": int(reference.channels),
                "band_count_per_channel": band_count,
                "stream_count": stream_count,
                "center_frequencies_hz": [float(model.asymptotic_hz) for model in models],
                "skipped_candidate_centers_hz": skipped_centers,
                "chunked_without_retaining_full_response_matrix": True,
                "threads": self.config.threads,
                "max_chunk_samples": self.config.max_chunk_samples,
                "analysis_chunk_samples": self.config.analysis_chunk_samples,
            },
            "comparison": {
                "reference_and_reconstruction_processed_independently": True,
                "cross_band_masking_or_interaction_computed": False,
                "stereo_interaction_computed": False,
                "bands": band_records,
            },
        }

    def _build_models(self, sample_rate: int) -> tuple[list[float], list[DCGCChannel], list[float]]:
        if self.config.band_centers_hz is None:
            upper = min(20000.0, sample_rate / 2.0 - 100.0)
            if upper <= 50.0:
                raise KPMIntegrationError(
                    f"Sample rate {sample_rate} Hz is too low for the default dcGC band range"
                )
            candidates = [float(f) for f in erb_centers(sample_rate, 50.0, upper)]
        else:
            candidates = list(self.config.band_centers_hz)

        centers: list[float] = []
        models: list[DCGCChannel] = []
        skipped: list[float] = []
        for center in candidates:
            try:
                model = DCGCChannel(sample_rate, center)
            except (ValueError, FloatingPointError):
                if self.config.band_centers_hz is not None:
                    raise KPMIntegrationError(
                        f"Configured dcGC center {center:g} Hz is not supported at {sample_rate} Hz"
                    )
                skipped.append(float(center))
                continue
            centers.append(float(center))
            models.append(model)
        return centers, models, skipped


def analyze_pair(
    reference: Audio,
    reconstructed: Audio,
    *,
    calibration: AcousticCalibration | None = None,
    config: KPMIntegrationConfig | None = None,
) -> KPMAnalysisResult:
    """Convenience function for one-shot MRA-facing KPM analysis."""
    return KPMMRAAdapter(config).analyze_pair(
        reference,
        reconstructed,
        calibration=calibration,
    )


def _finite_or_none(value: Any) -> float | None:
    result = float(value)
    return result if math.isfinite(result) else None
