from __future__ import annotations

import argparse
import csv
from pathlib import Path
import struct
import subprocess
import tempfile
import time

import numpy as np
from kpm import erb_centers
from kpm.dcgc import DCGCChannel

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "cpp" / "dcgc_full_bank.cpp"
CONTROL_SOURCE = ROOT / "cpp" / "dcgc_control.cpp"
FFTW_RUNTIME = Path("/usr/lib/x86_64-linux-gnu/libfftw3.so.3")
BINARY = ROOT / "cpp" / "dcgc_full_bank"


def compile_backend() -> Path:
    subprocess.run(
        [
            "g++", "-O3", "-march=native", "-std=c++17",
            "-Wall", "-Wextra", "-Wpedantic", "-Wconversion", "-Wshadow",
            "-fopenmp", str(SOURCE), str(CONTROL_SOURCE),
            str(FFTW_RUNTIME), "-o", str(BINARY),
        ],
        check=True,
        cwd=ROOT,
    )
    return BINARY


def write_config(path: Path, sample_rate: int, streams: list[tuple[int, DCGCChannel]]) -> None:
    p = streams[0][1].params
    sections = p.compensation_sections
    with path.open("wb") as out:
        out.write(b"KPMDGC01")
        out.write(struct.pack("<QQd", len(streams), sections, float(sample_rate)))
        out.write(struct.pack(
            "<11d",
            p.b2, p.c2,
            p.fratio_intercept, p.fratio_slope_per_db,
            p.tau_level_ms, p.w_level, p.v1_level, p.v2_level,
            p.reference_level_db, p.min_control_level_db, p.max_control_level_db,
        ))
        for channel, model in streams:
            out.write(struct.pack(
                "<IdQQ",
                channel,
                model.main_peak_hz,
                len(model.main_pgc_taps),
                len(model.level_pgc_taps),
            ))
            np.asarray(model.main_pgc_taps, dtype="<f8").tofile(out)
            np.asarray(model.level_pgc_taps, dtype="<f8").tofile(out)
            np.asarray(model.level_hpaf_sos, dtype="<f8").tofile(out)


def run_backend(
    binary: Path,
    input_path: Path,
    config_path: Path,
    output_path: Path,
    sample_count: int,
    channel_count: int,
    stream_count: int,
    block_size: int,
    threads: int,
) -> tuple[np.ndarray, dict[str, str], float]:
    started = time.perf_counter()
    command = [
        str(binary), str(sample_count), str(channel_count), str(stream_count),
        str(block_size), str(threads), str(input_path), str(config_path), str(output_path),
    ]
    time_tool = Path("/usr/bin/time")
    if time_tool.exists():
        command = [str(time_tool), "-f", "__KPM_MAX_RSS_KB__=%M", "--", *command]
    completed = subprocess.run(
        command, cwd=ROOT, check=True, capture_output=True,
        text=True, timeout=300,
    )
    wall_seconds = time.perf_counter() - started
    metadata = {}
    for line in completed.stdout.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            metadata[key] = value
    for line in completed.stderr.splitlines():
        if line.startswith("__KPM_MAX_RSS_KB__="):
            metadata["max_rss_kb"] = line.split("=", 1)[1]
    if metadata.get("status") != "PASS":
        raise RuntimeError(f"backend did not report PASS:\n{completed.stdout}\n{completed.stderr}")
    output = np.fromfile(output_path, dtype="<f8")
    expected_count = sample_count * stream_count
    if output.size != expected_count:
        raise RuntimeError(f"output size mismatch: got {output.size}, expected {expected_count}")
    output = output.reshape(sample_count, stream_count).T.copy()
    if np.any(~np.isfinite(output)):
        raise FloatingPointError("C++ output contains NaN or Inf")
    return output, metadata, wall_seconds


def python_references(
    sources: list[np.ndarray], stream_specs: list[tuple[int, DCGCChannel]],
) -> np.ndarray:
    references = []
    for channel, model in stream_specs:
        references.append(model.process(sources[channel])["output"])
    return np.stack(references, axis=0)


def quick_validate(binary: Path) -> dict[str, float]:
    fs = 48000
    centers = (300.0, 1000.0)
    sample_count = 2400
    rng = np.random.default_rng(20261203)
    amplitude = 10.0 ** (45.0 / 20.0)
    sources = [
        np.ascontiguousarray(rng.normal(0.0, amplitude, sample_count)),
        np.ascontiguousarray(rng.normal(0.0, amplitude, sample_count)),
    ]
    streams = [(channel, DCGCChannel(fs, center))
               for channel in range(2) for center in centers]
    expected = python_references(sources, streams)
    all_input = np.column_stack(sources).astype("<f8", copy=False)

    errors = []
    outputs = []
    with tempfile.TemporaryDirectory(prefix="kpm_dcgc_full_quick_") as temp:
        temp_path = Path(temp)
        input_path = temp_path / "input.f64"
        config_path = temp_path / "config.bin"
        all_input.tofile(input_path)
        write_config(config_path, fs, streams)
        for block_size, threads in ((127, 1), (1024, 2)):
            output_path = temp_path / f"out_{block_size}_{threads}.f64"
            actual, metadata, wall = run_backend(
                binary, input_path, config_path, output_path,
                sample_count, 2, len(streams), block_size, threads,
            )
            np.testing.assert_allclose(actual, expected, rtol=2e-8, atol=2e-8)
            outputs.append(actual)
            errors.append(float(np.max(np.abs(actual - expected))))
            print(
                f"quick_run block={block_size} threads={threads} "
                f"kernel={metadata['total_process_seconds']}s wall={wall:.4f}s"
            )
    np.testing.assert_allclose(outputs[0], outputs[1], rtol=2e-9, atol=2e-9)
    return {
        "python_cpp_max_abs": max(errors),
        "block_thread_max_abs": float(np.max(np.abs(outputs[0] - outputs[1]))),
    }


def full_benchmark(binary: Path, seconds: float = 1.0) -> list[dict[str, float | int | str]]:
    fs = 48000
    centers = erb_centers(fs, 48.9205, 20000.0, 1.0)
    if len(centers) != 40:
        raise AssertionError(f"expected 40 supported centers, found {len(centers)}")
    sample_count = int(round(seconds * fs))
    rng = np.random.default_rng(20261204)
    amplitude = 10.0 ** (45.0 / 20.0)
    sources = [
        np.ascontiguousarray(rng.normal(0.0, amplitude, sample_count)),
        np.ascontiguousarray(rng.normal(0.0, amplitude, sample_count)),
    ]
    stream_specs = [(channel, DCGCChannel(fs, float(center)))
                    for channel in range(2) for center in centers]
    all_input = np.column_stack(sources).astype("<f8", copy=False)
    rows: list[dict[str, float | int | str]] = []
    with tempfile.TemporaryDirectory(prefix="kpm_dcgc_full_bench_") as temp:
        temp_path = Path(temp)
        input_path = temp_path / "input.f64"
        config_path = temp_path / "config.bin"
        all_input.tofile(input_path)
        write_config(config_path, fs, stream_specs)
        baseline = None
        repeat_count = 3
        for block_size, threads in ((1024, 1), (4096, 1), (4096, 2)):
            output_path = temp_path / f"out_{block_size}_{threads}.f64"
            run_metadata = []
            wall_times = []
            parity_errors = []
            for repeat_index in range(repeat_count):
                actual, metadata, wall = run_backend(
                    binary, input_path, config_path, output_path,
                    sample_count, 2, len(stream_specs), block_size, threads,
                )
                if baseline is None:
                    baseline = actual.copy()
                    parity_error = 0.0
                else:
                    parity_error = float(np.max(np.abs(actual - baseline)))
                    np.testing.assert_allclose(actual, baseline, rtol=2e-8, atol=2e-8,
                                               err_msg=f"full-bank config parity failed: {(block_size, threads, repeat_index)}")
                parity_errors.append(parity_error)
                run_metadata.append(metadata)
                wall_times.append(wall)
                del actual
            kernel_times = [float(item["total_process_seconds"]) for item in run_metadata]
            setup_times = [float(item["setup_seconds"]) for item in run_metadata]
            fir_times = [float(item["median_fir_block_seconds"]) for item in run_metadata]
            post_times = [float(item["median_post_block_seconds"]) for item in run_metadata]
            kernel_median = float(np.median(kernel_times))
            wall_median = float(np.median(wall_times))
            rss_values = [int(item.get("max_rss_kb", "0")) for item in run_metadata]
            row = {
                "seconds": seconds,
                "sample_rate": fs,
                "channels": 2,
                "bands_per_channel": len(centers),
                "streams": len(stream_specs),
                "samples": sample_count,
                "block_size": block_size,
                "threads": threads,
                "repeats": repeat_count,
                "fft_size": int(run_metadata[-1]["fft_size"]),
                "blocks": int(run_metadata[-1]["blocks"]),
                "setup_seconds_median": float(np.median(setup_times)),
                "median_fir_block_seconds": float(np.median(fir_times)),
                "median_post_block_seconds": float(np.median(post_times)),
                "kernel_seconds_median": kernel_median,
                "kernel_seconds_min": min(kernel_times),
                "kernel_seconds_max": max(kernel_times),
                "wall_seconds_median": wall_median,
                "stream_samples_per_second": float(len(stream_specs) * sample_count / kernel_median),
                "checksum": float(run_metadata[-1]["checksum"]),
                "max_rss_kb": max(rss_values),
                "configuration_parity_max_abs": max(parity_errors),
            }
            rows.append(row)
            print(
                f"full_run block={block_size} threads={threads} repeats={repeat_count} "
                f"kernel_median={row['kernel_seconds_median']:.4f}s "
                f"range={row['kernel_seconds_min']:.4f}-{row['kernel_seconds_max']:.4f}s "
                f"wall_median={row['wall_seconds_median']:.4f}s "
                f"peak_rss={row['max_rss_kb']}KiB "
                f"parity_max_abs={row['configuration_parity_max_abs']:.3e} "
                f"throughput={row['stream_samples_per_second']:.0f} stream-samples/s"
            )
        if baseline is None:
            raise AssertionError("no full-bank baseline was produced")
    csv_path = ROOT / "experiments" / "dcgc_full_bank_benchmark.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="C++/FFTW end-to-end dcGC bank validation and benchmark")
    parser.add_argument("--quick", action="store_true", help="small Python parity and block-continuity validation")
    parser.add_argument("--seconds", type=float, default=1.0, help="full 80-stream benchmark duration")
    args = parser.parse_args()
    if not (0.02 <= args.seconds <= 30.0):
        raise ValueError("--seconds must be between 0.02 and 30")
    binary = compile_backend()
    try:
        if args.quick:
            result = quick_validate(binary)
            print("quick_validation=PASS")
            for key, value in result.items():
                print(f"{key}={value:.12g}")
        else:
            result = quick_validate(binary)
            print("quick_validation=PASS")
            for key, value in result.items():
                print(f"{key}={value:.12g}")
            rows = full_benchmark(binary, args.seconds)
            print(f"full_bank_benchmark=PASS rows={len(rows)}")
            print(f"csv={ROOT / 'experiments' / 'dcgc_full_bank_benchmark.csv'}")
    finally:
        BINARY.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
