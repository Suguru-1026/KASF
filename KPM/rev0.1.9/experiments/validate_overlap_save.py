#!/usr/bin/env python3
"""Numerically validate and benchmark the streaming FFTW overlap-save FIR bank."""
from __future__ import annotations
import argparse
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


def write_coeffs(path: Path, taps: list[np.ndarray]) -> None:
    with path.open("wb") as f:
        for h in taps:
            h = np.asarray(h, dtype=np.float64)
            np.asarray([len(h)], dtype=np.uint64).tofile(f)
            h.tofile(f)


def run(binary: Path, x_path: Path, coeff_path: Path, x: np.ndarray,
        taps: list[np.ndarray], block: int, threads: int, repeats: int,
        out: Path | None, tag: str) -> tuple[str, np.ndarray | None]:
    output_arg = str(out) if out is not None else "-"
    cmd = [str(binary), str(len(x)), str(x.shape[1]), str(len(taps)),
           str(threads), str(block), str(repeats), str(x_path),
           str(coeff_path), output_arg, tag]
    proc = subprocess.run(cmd, check=True, text=True, capture_output=True)
    y = None
    if out is not None:
        y = np.fromfile(out, dtype=np.float64).reshape(len(taps), x.shape[1], len(x))
    return proc.stdout.strip(), y


def scipy_bank(x: np.ndarray, taps: list[np.ndarray]) -> np.ndarray:
    y = np.empty((len(taps), x.shape[1], len(x)), dtype=np.float64)
    for bi, h in enumerate(taps):
        for ch in range(x.shape[1]):
            y[bi, ch] = signal.lfilter(h, [1.0], x[:, ch])
    return y


def scipy_streaming_checksum(x: np.ndarray, taps: list[np.ndarray],
                             block_size: int = 8192) -> float:
    """SciPy reference that retains only one output chunk at a time."""
    checksum = 0.0
    for h in taps:
        for ch in range(x.shape[1]):
            zi = np.zeros(len(h) - 1, dtype=np.float64)
            for start in range(0, len(x), block_size):
                chunk = x[start:start + block_size, ch]
                y, zi = signal.lfilter(h, [1.0], chunk, zi=zi)
                checksum += float(np.sum(np.abs(y)))
    return checksum


def get_field(output: str, key: str) -> float:
    for item in output.split():
        if item.startswith(key + "="):
            return float(item.split("=", 1)[1])
    raise ValueError(f"missing {key} from: {output}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmark-seconds", type=float, default=8.0)
    ap.add_argument("--skip-benchmark", action="store_true")
    args = ap.parse_args()
    fs = 48000
    centers = erb_centers(fs)
    taps = [gammatone_fir(fs, float(fc)) for fc in centers]

    with tempfile.TemporaryDirectory(prefix="kpm-ols-") as td:
        temp = Path(td)
        binary = temp / "filter_bank_overlap_save"
        compile_cmd = ["g++", "-O3", "-march=native", "-Wall", "-Wextra",
                       str(ROOT / "cpp" / "filter_bank_overlap_save.cpp"),
                       FFTW_THREADS, FFTW_CORE, "-lpthread", "-o", str(binary)]
        print("compile:", " ".join(compile_cmd))
        subprocess.run(compile_cmd, check=True)

        coeff_path = temp / "coeffs.bin"
        write_coeffs(coeff_path, taps)

        # Exercise short final blocks, block sizes below the filter history,
        # exact block boundaries, and a final partial block.
        rng = np.random.default_rng(20261202)
        cases = [(1, 64), (257, 127), (4096, 1024), (8193, 4096)]
        for n, block in cases:
            x = rng.normal(0.0, 0.15, size=(n, 2)).astype(np.float64)
            x_path = temp / f"input_{n}.bin"
            out_path = temp / f"output_{n}.bin"
            x.tofile(x_path)
            msg, actual = run(binary, x_path, coeff_path, x, taps, block,
                              threads=2, repeats=1, out=out_path, tag=f"check_{n}")
            expected = scipy_bank(x, taps)
            assert actual is not None
            delta = actual - expected
            max_abs = float(np.max(np.abs(delta)))
            rmse = float(np.sqrt(np.mean(delta * delta)))
            ref_rms = float(np.sqrt(np.mean(expected * expected)))
            rel_rmse = (rmse / ref_rms) if ref_rms > 1e-12 else 0.0
            print(f"numerical n={n} block={block}: max_abs={max_abs:.4e} rel_rmse={rel_rmse:.4e}")
            print(" ", msg)
            if max_abs > 2e-9 or rel_rmse > 1e-11:
                raise SystemExit("overlap-save output diverged from SciPy lfilter")

        print("NUMERICAL_VALIDATION=PASS")
        if args.skip_benchmark:
            return

        n = int(round(args.benchmark_seconds * fs))
        t = np.arange(n, dtype=np.float64) / fs
        # deterministic, non-stationary stereo workload with music-like tones
        # plus low-level seeded noise; input is stored interleaved as float64.
        rng = np.random.default_rng(20261203)
        x = np.column_stack((
            0.50*np.sin(2*np.pi*440*t) + 0.14*np.sin(2*np.pi*997*t) + 0.03*rng.normal(size=n),
            0.42*np.sin(2*np.pi*329.63*t) + 0.11*np.cos(2*np.pi*2349*t) + 0.03*rng.normal(size=n),
        )).astype(np.float64)
        x_path = temp / "benchmark_input.bin"
        x.tofile(x_path)

        py_times = []
        py_checksum = 0.0
        for _ in range(3):
            t0 = time.perf_counter()
            py_checksum = scipy_streaming_checksum(x, taps, block_size=8192)
            py_times.append(time.perf_counter() - t0)
        py_med = statistics.median(py_times)
        print(f"SCIPY seconds={py_med:.6f} min={min(py_times):.6f} max={max(py_times):.6f} checksum={py_checksum:.9f}")

        bench_rows = [{
            "backend": "Python+SciPy lfilter chunked",
            "block_size": 8192,
            "threads": 1,
            "median_seconds": py_med,
            "setup_seconds": 0.0,
            "one_shot_seconds": py_med,
            "speedup_vs_scipy": 1.0,
        }]
        for block in (4096, 8192, 16384):
            for threads in (1, 3):
                msg, _ = run(binary, x_path, coeff_path, x, taps, block,
                              threads=threads, repeats=3, out=None,
                              tag=f"bench_b{block}_t{threads}")
                median = get_field(msg, "median_seconds")
                setup = get_field(msg, "setup_seconds")
                speedup = py_med / median
                print(msg)
                print(f"  speedup_vs_scipy={speedup:.3f}x one_shot_first_setup={setup+median:.6f}s")
                bench_rows.append({
                    "backend": "C++/FFTW overlap-save",
                    "block_size": block,
                    "threads": threads,
                    "median_seconds": median,
                    "setup_seconds": setup,
                    "one_shot_seconds": setup + median,
                    "speedup_vs_scipy": speedup,
                })
        csv_path = ROOT / "experiments" / "overlap_save_benchmark.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(bench_rows[0]))
            writer.writeheader()
            writer.writerows(bench_rows)
        print(f"saved={csv_path.relative_to(ROOT)}")

if __name__ == "__main__":
    main()
