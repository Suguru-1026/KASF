"""Measure checkpoint size, save/load overhead and stream-resume parity.

Run from the project root with:
    PYTHONPATH=. python3 experiments/benchmark_dcgc_checkpoint.py
"""
from __future__ import annotations

import csv
import tempfile
import time
from pathlib import Path

import numpy as np

from kpm import erb_centers
from kpm.dcgc_stream import DCGCStreamBank


def main() -> None:
    sample_rate = 48000
    centers = erb_centers(sample_rate)[1:]  # 40 currently usable centers; omit 20 Hz pGC edge case.
    rng = np.random.default_rng(20261203)
    source = rng.normal(0.0, 20e-6 * 10 ** (45 / 20), size=(4800, 2))
    split = 2400
    rows: list[dict[str, object]] = []

    with DCGCStreamBank.from_center_frequencies(
        sample_rate, 2, centers, max_chunk_samples=1024, threads=2
    ) as uninterrupted:
        start = time.perf_counter()
        expected = uninterrupted.process(source)
        full_process_seconds = time.perf_counter() - start

    with DCGCStreamBank.from_center_frequencies(
        sample_rate, 2, centers, max_chunk_samples=1024, threads=2
    ) as source_bank:
        prefix = source_bank.process(source[:split])
        start = time.perf_counter()
        checkpoint = source_bank.export_state()
        export_seconds = time.perf_counter() - start
        with tempfile.TemporaryDirectory(prefix="kpm-checkpoint-bench-") as directory:
            path = Path(directory) / "bank.kpmstate"
            start = time.perf_counter()
            source_bank.save_checkpoint(path)
            save_seconds = time.perf_counter() - start

            with DCGCStreamBank.from_center_frequencies(
                sample_rate, 2, centers, max_chunk_samples=2048, threads=1
            ) as resumed:
                start = time.perf_counter()
                resumed.load_checkpoint(path)
                load_seconds = time.perf_counter() - start
                suffix = resumed.process(source[split:])
                restored_samples = resumed.samples_processed

        resumed_output = np.vstack([prefix, suffix])
        error = float(np.max(np.abs(resumed_output - expected)))
        rows.append({
            "streams": len(centers) * 2,
            "input_channels": 2,
            "sample_rate_hz": sample_rate,
            "input_samples_per_channel": len(source),
            "checkpoint_bytes": len(checkpoint),
            "export_seconds": export_seconds,
            "save_seconds": save_seconds,
            "load_seconds": load_seconds,
            "full_process_seconds": full_process_seconds,
            "restored_processed_samples": restored_samples,
            "resume_max_abs_error": error,
        })

    output = Path(__file__).with_name("dcgc_checkpoint_benchmark.csv")
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for key, value in rows[0].items():
        print(f"{key}: {value}")
    print(f"csv: {output}")


if __name__ == "__main__":
    main()
