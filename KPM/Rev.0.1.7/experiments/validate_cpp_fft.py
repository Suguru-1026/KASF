#!/usr/bin/env python3
"""Validate an FFTW C++ FIR-bank path against SciPy and benchmark stereo audio."""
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

FFTW_THREADS = "/lib/x86_64-linux-gnu/libfftw3_threads.so.3"
FFTW_CORE = "/lib/x86_64-linux-gnu/libfftw3.so.3"


def write_inputs(input_path: Path, coeff_path: Path, x: np.ndarray, taps: list[np.ndarray]) -> None:
    np.asarray(x, dtype=np.float64).tofile(input_path)
    with coeff_path.open("wb") as f:
        for h in taps:
            h = np.asarray(h, dtype=np.float64)
            np.asarray([len(h)], dtype=np.uint64).tofile(f)
            h.tofile(f)


def run_fftw(binary: Path, x: np.ndarray, taps: list[np.ndarray], threads: int,
             repeats: int, output_path: Path | None, tag: str) -> str:
    with tempfile.TemporaryDirectory(prefix="kpm-fftw-input-") as td:
        root = Path(td)
        input_path, coeff_path = root / "input.bin", root / "coeffs.bin"
        write_inputs(input_path, coeff_path, x, taps)
        out = str(output_path) if output_path is not None else "-"
        cmd = [str(binary), str(x.shape[0]), str(x.shape[1]), str(len(taps)),
               str(threads), str(repeats), str(input_path), str(coeff_path), out, tag]
        proc = subprocess.run(cmd, check=True, text=True, capture_output=True)
        return proc.stdout.strip()


def scipy_bank(x: np.ndarray, taps: list[np.ndarray]) -> np.ndarray:
    y = np.empty((len(taps), x.shape[1], x.shape[0]), dtype=np.float64)
    for b, h in enumerate(taps):
        for c in range(x.shape[1]):
            y[b, c] = signal.lfilter(h, [1.0], x[:, c])
    return y


def field(message: str, key: str) -> float:
    for token in message.split():
        if token.startswith(key + "="):
            return float(token.split("=", 1)[1])
    raise RuntimeError(f"missing {key} from: {message}")


def main() -> None:
    fs = 48000
    centers = erb_centers(fs)
    taps = [gammatone_fir(fs, float(fc)) for fc in centers]
    with tempfile.TemporaryDirectory(prefix="kpm-fftw-build-") as td:
        binary = Path(td) / "filter_bank_fftw"
        cmd = ["g++", "-O3", "-march=native", str(ROOT / "cpp" / "filter_bank_fftw.cpp"),
               FFTW_THREADS, FFTW_CORE, "-lpthread", "-o", str(binary)]
        print("compile:", " ".join(cmd))
        subprocess.run(cmd, check=True)

        # Exact coefficient bank and exact stereo inputs shared by both engines.
        rng = np.random.default_rng(20261201)
        for ncheck in (257, 4096):
            xcheck = rng.normal(0.0, 0.2, size=(ncheck, 2)).astype(np.float64)
            out_path = Path(td) / f"fftw_output_{ncheck}.bin"
            msg = run_fftw(binary, xcheck, taps, threads=3, repeats=1,
                           output_path=out_path, tag=f"fft_numerical_check_{ncheck}")
            fft_y = np.fromfile(out_path, dtype=np.float64).reshape(len(taps), 2, ncheck)
            py_y = scipy_bank(xcheck, taps)
            delta = fft_y - py_y
            max_abs = float(np.max(np.abs(delta)))
            rmse = float(np.sqrt(np.mean(delta * delta)))
            ref_rms = float(np.sqrt(np.mean(py_y * py_y)))
            rel_rmse = rmse / max(ref_rms, np.finfo(float).tiny)
            snr = float(20 * np.log10(max(ref_rms, 1e-300) / max(rmse, 1e-300)))
            print(f"numerical_check_n={ncheck}:", msg)
            print(f"  max_abs_error={max_abs:.6e} rmse={rmse:.6e} rel_rmse={rel_rmse:.6e} snr_db={snr:.3f}")
            if not np.all(np.isfinite(fft_y)) or rel_rmse > 1e-12 or max_abs > 1e-8:
                raise SystemExit("FFTW/SciPy agreement exceeded the conservative acceptance threshold")

        # 2-second stereo benchmark. Filter spectra are precomputed in FFTW;
        # SciPy taps are likewise precomputed, while input processing is timed.
        nbench = 2 * fs
        t = np.arange(nbench, dtype=np.float64) / fs
        xbench = np.column_stack((
            0.65*np.sin(2*np.pi*440*t) + 0.17*np.sin(2*np.pi*997*t) + 0.03*np.cos(2*np.pi*12000*t),
            0.55*np.sin(2*np.pi*329.63*t) + 0.13*np.cos(2*np.pi*2349*t) + 0.02*np.sin(2*np.pi*9000*t),
        ))
        _ = scipy_bank(xbench[:4096], taps)
        py_times = []
        py_checksum = 0.0
        for _ in range(5):
            t0 = time.perf_counter()
            y = scipy_bank(xbench, taps)
            py_times.append(time.perf_counter() - t0)
            py_checksum = float(np.sum(np.abs(y)))
        py_median = statistics.median(py_times)
        print(f"python_scipy_stereo_2s_median={py_median:.6f}s min={min(py_times):.6f}s max={max(py_times):.6f}s checksum={py_checksum:.9f}")

        for threads in (1, 3):
            msg = run_fftw(binary, xbench, taps, threads=threads, repeats=5,
                           output_path=None, tag=f"fftw_threads_{threads}")
            fft_median = field(msg, "median_seconds")
            setup_seconds = field(msg, "setup_seconds")
            total_seconds = field(msg, "total_one_shot_seconds")
            print("fftw:", msg)
            print(f"  steady_state_speedup_vs_scipy={py_median/fft_median:.4f}x")
            print(f"  one_shot_speedup_including_filter_setup={py_median/total_seconds:.4f}x")

if __name__ == "__main__":
    main()
