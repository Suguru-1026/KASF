#!/usr/bin/env python3
"""Reproducible C++ FIR-bank vs SciPy lfilter microbenchmark (Linux/g++)."""
from __future__ import annotations
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import time
import numpy as np
from scipy import signal
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from kpm import erb_centers, gammatone_fir


def main():
    source = ROOT / "cpp" / "benchmark_fir_bank.cpp"
    with tempfile.TemporaryDirectory(prefix="kpm-cpp-bench-") as td:
        binary = Path(td) / "benchmark_fir_bank"
        cmd = ["g++", "-O3", "-march=native", "-fopenmp", str(source), "-o", str(binary)]
        print("compile:", " ".join(cmd))
        subprocess.run(cmd, check=True)
        env = dict(os.environ, OMP_NUM_THREADS="3")
        cpp = subprocess.run([str(binary)], check=True, text=True, capture_output=True, env=env)
        print(cpp.stdout, end="")

    fs = 48000
    count = fs // 4
    t = np.arange(count, dtype=np.float64) / fs
    x = np.sin(2*np.pi*440*t) + 0.2*np.sin(2*np.pi*997*t) + 0.05*np.cos(2*np.pi*12000*t)
    centers = erb_centers(fs)
    taps = [gammatone_fir(fs, float(fc)) for fc in centers]
    # Warm-up excluded, matching the C++ program's protocol.
    for h in taps:
        signal.lfilter(h, [1.0], x)
    times = []
    checksum = 0.0
    for _ in range(9):
        t0 = time.perf_counter()
        checksum = 0.0
        for h in taps:
            y = signal.lfilter(h, [1.0], x)
            checksum += float(np.abs(y).sum())
        times.append(time.perf_counter() - t0)
    print(f"python_scipy_median_seconds={statistics.median(times):.9f} "
          f"min={min(times):.9f} max={max(times):.9f} checksum={checksum:.12f}")

if __name__ == "__main__":
    main()
