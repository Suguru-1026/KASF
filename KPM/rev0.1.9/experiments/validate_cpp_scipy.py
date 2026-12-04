#!/usr/bin/env python3
"""Check C++ FIR-bank sample agreement and stereo/long-duration performance."""
from __future__ import annotations
import os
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


def write_inputs(input_path: Path, coeff_path: Path, x: np.ndarray, taps: list[np.ndarray]) -> None:
    np.asarray(x, dtype=np.float64).tofile(input_path)  # sample-major, interleaved channels
    with coeff_path.open("wb") as f:
        for h in taps:
            h = np.asarray(h, dtype=np.float64)
            np.asarray([len(h)], dtype=np.uint64).tofile(f)
            h.tofile(f)


def run_cpp(binary: Path, x: np.ndarray, taps: list[np.ndarray], threads: int,
            repeats: int, output_path: Path | None, tag: str) -> str:
    with tempfile.TemporaryDirectory(prefix="kpm-cpp-input-") as td:
        td_path = Path(td)
        input_path, coeff_path = td_path / "input.bin", td_path / "coeffs.bin"
        write_inputs(input_path, coeff_path, x, taps)
        out = str(output_path) if output_path is not None else "-"
        cmd = [str(binary), str(x.shape[0]), str(x.shape[1]), str(len(taps)),
               str(threads), str(repeats), str(input_path), str(coeff_path), out, tag]
        env = dict(os.environ)
        env["OMP_NUM_THREADS"] = str(threads)
        proc = subprocess.run(cmd, check=True, text=True, capture_output=True, env=env)
        return proc.stdout.strip()


def scipy_bank(x: np.ndarray, taps: list[np.ndarray]) -> np.ndarray:
    # Output order: (band, channel, sample), matching the C++ binary layout.
    y = np.empty((len(taps), x.shape[1], x.shape[0]), dtype=np.float64)
    for b, h in enumerate(taps):
        for c in range(x.shape[1]):
            y[b, c] = signal.lfilter(h, [1.0], x[:, c])
    return y


def output_field(s: str, key: str) -> float:
    for item in s.split():
        if item.startswith(key + "="):
            return float(item.split("=", 1)[1])
    raise RuntimeError(f"missing {key} in output: {s}")


def main() -> None:
    fs = 48000
    centers = erb_centers(fs)
    taps = [gammatone_fir(fs, float(fc)) for fc in centers]
    print(f"compiler=g++ sample_rate={fs} bands={len(taps)} tap_count={sum(map(len, taps))}")

    with tempfile.TemporaryDirectory(prefix="kpm-cpp-verify-") as td:
        td_path = Path(td)
        binary = td_path / "filter_bank_tool"
        cmd = ["g++", "-O3", "-march=native", "-fopenmp", str(ROOT / "cpp" / "filter_bank_tool.cpp"), "-o", str(binary)]
        subprocess.run(cmd, check=True)

        # Numerical agreement: all 41 filters, two independent channels, including start-up and steady-state samples.
        rng = np.random.default_rng(20261201)
        ncheck = 4096
        xcheck = rng.normal(0.0, 0.2, size=(ncheck, 2)).astype(np.float64)
        out_path = td_path / "cpp_output.bin"
        msg = run_cpp(binary, xcheck, taps, threads=3, repeats=1, output_path=out_path, tag="numerical_check")
        cpp_y = np.fromfile(out_path, dtype=np.float64).reshape(len(taps), 2, ncheck)
        py_y = scipy_bank(xcheck, taps)
        delta = cpp_y - py_y
        max_abs = float(np.max(np.abs(delta)))
        rmse = float(np.sqrt(np.mean(delta * delta)))
        reference_rms = float(np.sqrt(np.mean(py_y * py_y)))
        rel_rmse = rmse / max(reference_rms, np.finfo(float).tiny)
        snr = float(20.0 * np.log10(max(reference_rms, np.finfo(float).tiny) /
                                    max(rmse, np.finfo(float).tiny)))
        print("numerical_check:", msg)
        print(f"  max_abs_error={max_abs:.6e} rmse={rmse:.6e} rel_rmse={rel_rmse:.6e} snr_db={snr:.3f}")
        if not np.all(np.isfinite(cpp_y)) or rel_rmse > 1e-10 or max_abs > 1e-8:
            raise SystemExit("C++/SciPy agreement exceeded the conservative acceptance threshold")

        # Direct FIR is intentionally retained as a baseline, not the fast backend.
        # A 250 ms stereo pass avoids spending excessive time on this known-slower method.
        nbench = fs // 4
        t = np.arange(nbench, dtype=np.float64) / fs
        xbench = np.column_stack((
            0.65*np.sin(2*np.pi*440*t) + 0.17*np.sin(2*np.pi*997*t) + 0.03*np.cos(2*np.pi*12000*t),
            0.55*np.sin(2*np.pi*329.63*t) + 0.13*np.cos(2*np.pi*2349*t) + 0.02*np.sin(2*np.pi*9000*t),
        ))
        # Warm up SciPy, then measure five complete stereo-bank passes.
        _ = scipy_bank(xbench[:4096], taps)
        py_times = []
        py_checksum = 0.0
        for _ in range(5):
            t0 = time.perf_counter()
            y = scipy_bank(xbench, taps)
            py_times.append(time.perf_counter() - t0)
            py_checksum = float(np.sum(np.abs(y)))
        py_median = statistics.median(py_times)
        print(f"python_scipy_stereo_250ms_median={py_median:.6f}s min={min(py_times):.6f}s max={max(py_times):.6f}s checksum={py_checksum:.9f}")

        for threads in (1, 3):
            _ = run_cpp(binary, xbench[:4096], taps, threads, 1, None, f"warmup_t{threads}")
            msg = run_cpp(binary, xbench, taps, threads, 5, None, f"bench_t{threads}")
            cpp_median = output_field(msg, "median_seconds")
            checksum = output_field(msg, "checksum")
            print(f"cpp_threads_{threads}_stereo_250ms: {msg}")
            print(f"  speedup_vs_scipy={py_median/cpp_median:.4f}x checksum_delta={abs(py_checksum-checksum):.6e}")

if __name__ == "__main__":
    main()
