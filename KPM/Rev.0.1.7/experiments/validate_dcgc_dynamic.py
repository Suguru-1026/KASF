#!/usr/bin/env python3
"""Exploratory dcGC probe/suppressor experiment with calibrated SPL-ratio input."""
from __future__ import annotations
import csv
from pathlib import Path
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from kpm.dcgc import DCGCChannel
FS = 48000
DURATION = 0.18
PROBE_HZ = 1000.0
PROBE_LEVEL_DB = 40.0
SUPPRESSOR_LEVELS_DB = (20.0, 30.0, 40.0, 50.0, 60.0, 70.0)
SUPPRESSOR_FREQS_HZ = (400.0, 1400.0)


def amplitude_peak(level_db: float) -> float:
    # Input amplitude is expressed as a ratio to the 20-uPa reference.
    return np.sqrt(2.0) * 10.0 ** (level_db / 20.0)


def projection_amplitude(x: np.ndarray, t: np.ndarray, frequency: float) -> float:
    return float(2.0 / len(x) * abs(np.dot(x, np.exp(-2j * np.pi * frequency * t))))


def run_case(suppressor_hz: float | None, suppressor_level_db: float | None) -> dict:
    n = int(round(FS * DURATION))
    t = np.arange(n, dtype=np.float64) / FS
    x = amplitude_peak(PROBE_LEVEL_DB) * np.sin(2 * np.pi * PROBE_HZ * t)
    if suppressor_hz is not None and suppressor_level_db is not None:
        x += amplitude_peak(suppressor_level_db) * np.sin(2 * np.pi * suppressor_hz * t)
    result = DCGCChannel(FS, PROBE_HZ).process(x)
    start = int(0.08 * FS)
    output_amp = projection_amplitude(result["output"][start:], t[start:], PROBE_HZ)
    control = result["control_level_used_db_spl"][start:]
    return {
        "suppressor_hz": "none" if suppressor_hz is None else suppressor_hz,
        "suppressor_level_db_spl": "none" if suppressor_level_db is None else suppressor_level_db,
        "probe_output_amplitude": output_amp,
        "control_level_median_db_spl": float(np.median(control)),
        "control_level_max_db_spl": float(np.max(control)),
        "clipped_fraction": float(np.mean(result["control_level_clipped"][start:])),
    }


def main() -> None:
    rows = [run_case(None, None)]
    baseline = rows[0]["probe_output_amplitude"]
    print(f"baseline_probe_output={baseline:.8f}")
    for freq in SUPPRESSOR_FREQS_HZ:
        for level in SUPPRESSOR_LEVELS_DB:
            row = run_case(freq, level)
            row["probe_change_db"] = 20.0 * np.log10(row["probe_output_amplitude"] / baseline)
            rows.append(row)
            print(row)

    out = ROOT / "experiments" / "dcgc_two_tone_suppression.csv"
    fields = sorted({key for row in rows for key in row})
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"saved={out.relative_to(ROOT)} rows={len(rows)}")


if __name__ == "__main__":
    main()
