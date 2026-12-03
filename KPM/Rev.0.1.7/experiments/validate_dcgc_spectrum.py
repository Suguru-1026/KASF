#!/usr/bin/env python3
"""Compare the discrete dcGC pGC+HP-AF path to the static cGC magnitude model."""
from __future__ import annotations
import csv
from pathlib import Path
import sys
import numpy as np
from scipy import signal

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from kpm.cgc import cgc_magnitude_response
from kpm.dcgc import DCGCChannel, asymmetric_compensation_sos


def main() -> None:
    fs, fr = 48000, 1000.0
    model = DCGCChannel(fs, fr)
    f = np.linspace(100.0, 5000.0, 50000)
    omega = 2.0 * np.pi * f / fs
    _, hp = signal.freqz(model.main_pgc_taps, worN=omega)
    rows = []
    for level in (30.0, 40.0, 50.0, 60.0, 70.0):
        ratio = model.params.fratio_intercept + model.params.fratio_slope_per_db * level
        center = ratio * model.main_peak_hz
        sos = asymmetric_compensation_sos(fs, center, model.params.b2,
                                          model.params.c2,
                                          model.params.compensation_sections)
        _, ha = signal.sosfreqz(sos, worN=omega)
        dynamic_path = np.abs(hp * ha)
        reference = cgc_magnitude_response(f, fr, level)
        active = reference > np.max(reference) * 10.0 ** (-30.0 / 20.0)
        delta_db = (20.0 * np.log10(np.maximum(dynamic_path[active], 1e-15))
                    - 20.0 * np.log10(np.maximum(reference[active], 1e-15)))
        rows.append({
            "control_level_db_spl": level,
            "discrete_peak_gain": float(dynamic_path.max()),
            "static_peak_gain": float(reference.max()),
            "median_abs_error_db_active_30db": float(np.median(np.abs(delta_db))),
            "p95_abs_error_db_active_30db": float(np.percentile(np.abs(delta_db), 95)),
            "max_abs_error_db_active_30db": float(np.max(np.abs(delta_db))),
            "peak_frequency_difference_hz": float(f[np.argmax(dynamic_path)] - f[np.argmax(reference)]),
        })
        print(rows[-1])
    out = ROOT / "experiments" / "dcgc_static_dynamic_spectrum.csv"
    with out.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"saved={out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
