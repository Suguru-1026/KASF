#!/usr/bin/env python3
"""Sweep the published static cGC response over control levels and center frequencies."""
from __future__ import annotations
import csv
from pathlib import Path
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from kpm import erb_centers
from kpm.cgc import cgc_magnitude_response

OUT = Path(__file__).with_name("cgc_static_level_sweep.csv")
FS = 48000
LEVELS = (30.0, 40.0, 50.0, 60.0, 70.0)


def width_asymmetry(freqs: np.ndarray, power: np.ndarray, peak_i: int) -> tuple[float, float, float]:
    peak = float(power[peak_i])
    above = power >= peak * 0.5
    left = peak_i
    right = peak_i
    while left > 0 and above[left - 1]:
        left -= 1
    while right + 1 < len(above) and above[right + 1]:
        right += 1
    lower = float(freqs[peak_i] - freqs[left])
    upper = float(freqs[right] - freqs[peak_i])
    width = lower + upper
    asym = (upper - lower) / width if width > 0 else float("nan")
    return width, asym, lower


def main() -> None:
    freqs = np.linspace(0.0, FS / 2, 65537)
    centers = erb_centers(FS)
    rows = []
    skipped = []
    for fc in centers:
        for level in LEVELS:
            try:
                mag = cgc_magnitude_response(freqs, float(fc), level)
            except ValueError as exc:
                skipped.append((float(fc), level, str(exc)))
                continue
            power = mag * mag
            peak_i = int(np.argmax(power))
            width, asymmetry, lower_width = width_asymmetry(freqs, power, peak_i)
            rows.append({
                "center_hz": float(fc),
                "control_level_spl_db": level,
                "peak_hz": float(freqs[peak_i]),
                "peak_magnitude_relative_to_70db": float(mag[peak_i]),
                "half_power_width_hz": width,
                "low_side_half_width_hz": lower_width,
                "asymmetry_index_high_positive": asymmetry,
            })
    with OUT.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    print(f"valid_sweep_rows={len(rows)} skipped={len(skipped)} centers={len(centers)} levels={len(LEVELS)}")
    if skipped:
        print("skipped centers:")
        for fc, level, reason in skipped:
            print(f"  fc={fc:.3f} Hz level={level:.1f}: {reason}")
    for target in (100.0, 500.0, 1000.0, 4000.0, 10000.0):
        row = min((r for r in rows if r["control_level_spl_db"] == 50.0),
                  key=lambda r: abs(r["center_hz"] - target))
        fc = row["center_hz"]
        subset = [r for r in rows if r["center_hz"] == fc]
        print(f"fc={fc:.1f} Hz: " + "; ".join(
            f"{r['control_level_spl_db']:.0f}dB peak={r['peak_hz']:.1f}Hz gain={r['peak_magnitude_relative_to_70db']:.3f}"
            for r in subset))
    print(f"wrote={OUT}")

if __name__ == "__main__":
    main()
