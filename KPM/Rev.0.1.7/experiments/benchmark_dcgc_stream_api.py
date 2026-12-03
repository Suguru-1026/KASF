from __future__ import annotations

import argparse
import csv
from pathlib import Path
import resource
import time

import numpy as np

from kpm import erb_centers
from kpm.dcgc import DCGCChannel
from kpm.dcgc_stream import DCGCStreamBank

ROOT = Path(__file__).resolve().parents[1]


def build_specs(sample_rate: int = 48000) -> list[tuple[int, DCGCChannel]]:
    centers = erb_centers(sample_rate, 48.9205, 20000.0, 1.0)
    if len(centers) != 40:
        raise AssertionError(f"expected 40 supported centers, found {len(centers)}")
    return [
        (channel, DCGCChannel(sample_rate, float(center)))
        for channel in range(2)
        for center in centers
    ]


def run_once(source: np.ndarray, chunk_size: int, threads: int) -> tuple[np.ndarray, float, float]:
    specs = build_specs()
    setup_start = time.perf_counter()
    bank = DCGCStreamBank(
        specs, input_channels=2,
        max_chunk_samples=chunk_size,
        threads=threads,
    )
    setup_seconds = time.perf_counter() - setup_start
    output = np.empty((source.shape[0], len(specs)), dtype=np.float64)
    process_start = time.perf_counter()
    for start in range(0, len(source), chunk_size):
        stop = min(start + chunk_size, len(source))
        output[start:stop] = bank.process(source[start:stop])
    process_seconds = time.perf_counter() - process_start
    bank.flush()
    bank.close()
    if np.any(~np.isfinite(output)):
        raise FloatingPointError("stream API produced non-finite output")
    return output, setup_seconds, process_seconds


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark the stateful C++/FFTW dcGC stream API")
    parser.add_argument("--seconds", type=float, default=1.0)
    parser.add_argument("--quick", action="store_true", help="use a short 0.1-second input")
    args = parser.parse_args()
    if not (0.02 <= args.seconds <= 30.0):
        raise ValueError("--seconds must be in [0.02, 30]")
    fs = 48000
    seconds = 0.1 if args.quick else args.seconds
    sample_count = int(round(seconds * fs))
    rng = np.random.default_rng(20261204)
    source = rng.normal(0.0, 10 ** (45.0 / 20.0), size=(sample_count, 2)).astype(np.float64)

    configurations = ((256, 1), (1024, 1), (4096, 1), (4096, 2)) if not args.quick else ((127, 1), (257, 2))
    baseline = None
    rows = []
    for chunk_size, threads in configurations:
        output, setup_seconds, process_seconds = run_once(source, chunk_size, threads)
        if baseline is None:
            baseline = output.copy()
            parity_error = 0.0
        else:
            parity_error = float(np.max(np.abs(output - baseline)))
            np.testing.assert_allclose(output, baseline, rtol=2e-8, atol=2e-8)
        row = {
            "seconds": seconds,
            "sample_rate": fs,
            "input_channels": 2,
            "bands_per_channel": 40,
            "streams": 80,
            "samples": sample_count,
            "max_chunk_samples": chunk_size,
            "threads": threads,
            "setup_seconds": setup_seconds,
            "process_seconds": process_seconds,
            "stream_samples_per_second": 80 * sample_count / process_seconds,
            "max_rss_kb_process": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            "configuration_parity_max_abs": parity_error,
        }
        rows.append(row)
        print(
            f"stream_run chunk={chunk_size} threads={threads} "
            f"setup={setup_seconds:.4f}s process={process_seconds:.4f}s "
            f"throughput={row['stream_samples_per_second']:.0f} stream-samples/s "
            f"parity={parity_error:.3e}"
        )
        del output

    output_path = ROOT / "experiments" / "dcgc_stream_api_benchmark.csv"
    with output_path.open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"stream_api_benchmark=PASS rows={len(rows)}")
    print(f"csv={output_path}")


if __name__ == "__main__":
    main()
