"""Small MRA-side example; replace arrays and calibration with real metadata."""
from __future__ import annotations

import json
import numpy as np

from kpm import Audio, AcousticCalibration, KPMIntegrationConfig, KPMMRAAdapter


def main() -> None:
    sample_rate = 48_000
    time = np.arange(sample_rate // 4, dtype=np.float64) / sample_rate
    reference_samples = 0.2 * np.sin(2.0 * np.pi * 440.0 * time)
    reconstruction_samples = reference_samples.copy()
    reconstruction_samples[1200:] *= 0.999

    reference = Audio(reference_samples, sample_rate, layout="mono")
    reconstructed = Audio(reconstruction_samples, sample_rate, layout="mono")

    adapter = KPMMRAAdapter(KPMIntegrationConfig(
        band_centers_hz=(100.0, 440.0, 1000.0, 4000.0),
        threads=1,
        analysis_chunk_samples=8192,
    ))

    # Demonstration value only. Real deployments must use an actual
    # measurement-derived calibration, not this arbitrary example.
    result = adapter.analyze_pair(
        reference,
        reconstructed,
        calibration=AcousticCalibration(
            pascal_per_unit=2.0e-5,
            description="example-only calibration; not a real measurement",
        ),
    )
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
