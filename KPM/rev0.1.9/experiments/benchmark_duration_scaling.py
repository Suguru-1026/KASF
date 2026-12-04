#!/usr/bin/env python3
"""Measure the crossover between SciPy lfilter and C++/FFTW by audio duration."""
from __future__ import annotations
import csv
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time
import numpy as np
from scipy import signal

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from kpm import erb_centers, gammatone_fir

FFTW_THREADS = "/lib/x86_64-linux-gnu/libfftw3_threads.so.3"
FFTW_CORE = "/lib/x86_64-linux-gnu/libfftw3.so.3"
OUT = Path(__file__).with_name("cpp_fft_duration_scaling.csv")


def run_bank(x: np.ndarray, taps: list[np.ndarray]) -> float:
    checksum = 0.0
    for h in taps:
        for c in range(x.shape[1]):
            y = signal.lfilter(h, [1.0], x[:, c])
            checksum += float(np.abs(y).sum())
    return checksum


def write_files(root: Path, x: np.ndarray, taps: list[np.ndarray]) -> tuple[Path, Path]:
    inp, coeff = root / "input.bin", root / "coeff.bin"
    x.astype(np.float64, copy=False).tofile(inp)
    with coeff.open("wb") as f:
        for h in taps:
            np.asarray([len(h)], dtype=np.uint64).tofile(f)
            np.asarray(h, dtype=np.float64).tofile(f)
    return inp, coeff


def main() -> None:
    fs = 48000
    centers = erb_centers(fs)
    taps = [gammatone_fir(fs, float(fc)) for fc in centers]
    rows = []
    with tempfile.TemporaryDirectory(prefix="kpm-duration-bench-") as td:
        root = Path(td)
        binary = root / "filter_bank_fftw"
        cmd = ["g++", "-O3", "-march=native", str(ROOT / "cpp" / "filter_bank_fftw.cpp"),
               FFTW_THREADS, FFTW_CORE, "-lpthread", "-o", str(binary)]
        subprocess.run(cmd, check=True)
        for duration in (0.05, 0.10, 0.25, 1.0, 2.0):
            ns = int(fs * duration)
            t = np.arange(ns, dtype=np.float64) / fs
            x = np.column_stack((
                np.sin(2*np.pi*440*t) + 0.2*np.sin(2*np.pi*1200*t),
                0.7*np.sin(2*np.pi*330*t) + 0.1*np.cos(2*np.pi*8000*t),
            ))
            _ = run_bank(x[:min(1024, ns)], taps)
            py_times = []
            py_checksum = 0.0
            for _ in range(3):
                t0 = time.perf_counter()
                py_checksum = run_bank(x, taps)
                py_times.append(time.perf_counter() - t0)
            py_median = statistics.median(py_times)
            inp, coeff = write_files(root, x, taps)
            for threads in (1, 3):
                out = root / "unused_output.bin"
                args = [str(binary), str(ns), "2", str(len(taps)), str(threads), "3",
                        str(inp), str(coeff), "-", f"duration_{duration}_threads_{threads}"]
                proc = subprocess.run(args, check=True, text=True, capture_output=True)
                parts = dict(tok.split("=", 1) for tok in proc.stdout.split() if "=" in tok)
                setup = float(parts["setup_seconds"])
                fft_proc = float(parts["median_seconds"])
                one_shot = float(parts["total_one_shot_seconds"])
                rows.append({
                    "duration_seconds": duration,
                    "samples_per_channel": ns,
                    "channels": 2,
                    "bands": len(taps),
                    "engine": f"C++ FFTW {threads} threads",
                    "setup_seconds": setup,
                    "processing_seconds": fft_proc,
                    "one_shot_total_seconds": one_shot,
                    "scipy_median_seconds": py_median,
                    "one_shot_speedup_vs_scipy": py_median / one_shot,
                    "steady_state_speedup_vs_scipy": py_median / fft_proc,
                    "checksum": float(parts["checksum"]),
                    "scipy_checksum": py_checksum,
                })
                print(f"duration={duration:.2f}s threads={threads} setup={setup:.5f}s "
                      f"fft={fft_proc:.5f}s one_shot={one_shot:.5f}s "
                      f"scipy={py_median:.5f}s speedup={py_median/one_shot:.2f}x")
    with OUT.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote={OUT}")

if __name__ == "__main__":
    main()
