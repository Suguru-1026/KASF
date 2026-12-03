#!/usr/bin/env python3
"""Reproducible response, delay, and throughput checks for the KPM FIR bank."""
from __future__ import annotations

import csv
import statistics
import time
from pathlib import Path

import numpy as np
from scipy import signal

from kpm import erb_centers, erb_hz, gammatone_fir, filter_gammatone_fir_chunked

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "experiments" / "gammatone_fir_validation.csv"
ORDER = 4
TAIL_DB = 90.0
N_FREQ = 524_288


def response_metrics(fs: int, fc: float) -> dict[str, float | int]:
    taps = gammatone_fir(fs, fc, order=ORDER, tail_db=TAIL_DB)
    f, h = signal.freqz(taps, worN=N_FREQ, fs=fs)
    mag = np.abs(h)
    db = 20.0 * np.log10(np.maximum(mag, 1e-15))
    peak_i = int(np.argmax(mag))
    peak_hz = float(f[peak_i])
    threshold = float(db[peak_i] - 3.01029995664)

    left = peak_i
    while left > 0 and db[left] >= threshold:
        left -= 1
    right = peak_i
    while right < len(f) - 1 and db[right] >= threshold:
        right += 1

    # Interpolate the -3 dB crossings to reduce FFT-bin quantization.
    def crossing(i0: int, i1: int) -> float:
        y0, y1 = float(db[i0]), float(db[i1])
        if y1 == y0:
            return float(f[i0])
        return float(f[i0] + (threshold-y0) * (f[i1]-f[i0]) / (y1-y0))

    low_clipped = bool(left == 0 and db[0] >= threshold)
    high_clipped = bool(right == len(f)-1 and db[-1] >= threshold)
    low_edge = (crossing(left + 1, left)
                if left < peak_i and not low_clipped else float(f[0]))
    high_edge = (crossing(right - 1, right)
                 if right > peak_i and not high_clipped else float(f[-1]))
    bandwidth_3db = max(0.0, high_edge-low_edge)
    bandwidth_parameter = 1.019 * float(erb_hz(fc))
    gd = float(signal.group_delay((taps, [1.0]), w=np.array([2*np.pi*fc/fs]))[1][0])

    return {
        "sample_rate": fs,
        "center_hz": fc,
        "peak_hz": peak_hz,
        "peak_error_hz": peak_hz-fc,
        "peak_error_percent": 100.0*(peak_hz-fc)/fc,
        "bandwidth_3db_hz": bandwidth_3db,
        "bandwidth_parameter_hz": bandwidth_parameter,
        "bandwidth_ratio": bandwidth_3db/bandwidth_parameter,
        "low_3db_edge_clipped": low_clipped,
        "high_3db_edge_clipped": high_clipped,
        "group_delay_samples": gd,
        "group_delay_ms": 1000.0*gd/fs,
        "tap_count": len(taps),
    }


def benchmark(fs: int = 48_000, duration_s: float = 0.25, repeats: int = 5) -> dict[str, float | int]:
    centers = erb_centers(fs)
    n = int(round(fs*duration_s))
    rng = np.random.default_rng(20261201)
    x = rng.standard_normal(n)
    # Warm-up one filter, then measure complete single-channel bank passes.
    filter_gammatone_fir_chunked(x, fs, float(centers[0]), chunk_size=2048)
    times = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        for fc in centers:
            filter_gammatone_fir_chunked(x, fs, float(fc), chunk_size=2048)
        times.append(time.perf_counter()-t0)
    elapsed = statistics.median(times)
    return {
        "sample_rate": fs,
        "duration_s": duration_s,
        "channels": 1,
        "filter_count": len(centers),
        "repeats": repeats,
        "median_elapsed_s": elapsed,
        "realtime_ratio": elapsed/duration_s,
    }


def main() -> None:
    rows = []
    for fs in (44_100, 48_000):
        for fc in erb_centers(fs):
            rows.append(response_metrics(fs, float(fc)))

    with OUT.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    for fs in (44_100, 48_000):
        group = [r for r in rows if r["sample_rate"] == fs]
        ratios = np.array([r["bandwidth_ratio"] for r in group], dtype=float)
        errors = np.array([abs(r["peak_error_percent"]) for r in group], dtype=float)
        abs_errors = np.array([abs(r["peak_error_hz"]) for r in group], dtype=float)
        delays = np.array([r["group_delay_ms"] for r in group], dtype=float)
        taps = np.array([r["tap_count"] for r in group], dtype=int)
        print(f"{fs} Hz: {len(group)} bands")
        print(f"  |peak error| Hz: max={abs_errors.max():.3f}, median={np.median(abs_errors):.4f}")
        print(f"  |peak error| %: max={errors.max():.4f}, median={np.median(errors):.4f}")
        print(f"  3dB BW / (1.019*ERB): min={ratios.min():.4f}, median={np.median(ratios):.4f}, max={ratios.max():.4f}")
        print(f"  group delay ms: min={delays.min():.4f}, median={np.median(delays):.4f}, max={delays.max():.4f}")
        print(f"  taps: min={taps.min()}, median={int(np.median(taps))}, max={taps.max()}")
        low = min(group, key=lambda r: r["center_hz"])
        high = max(group, key=lambda r: r["center_hz"])
        print(f"  low edge: fc={low['center_hz']:.2f} Hz, peak={low['peak_hz']:.2f} Hz, BW ratio={low['bandwidth_ratio']:.4f}, clipped={low['low_3db_edge_clipped']}")
        print(f"  high edge: fc={high['center_hz']:.2f} Hz, peak={high['peak_hz']:.2f} Hz, BW ratio={high['bandwidth_ratio']:.4f}, clipped={high['high_3db_edge_clipped']}")

    print("benchmark:", benchmark())
    print("csv:", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
