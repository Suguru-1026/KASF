from __future__ import annotations

import ctypes as ct
import math
from pathlib import Path
import subprocess
import time

import numpy as np
from scipy import signal

from kpm import erb_centers
from kpm.dcgc import DCGCChannel, asymmetric_compensation_sos

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "cpp" / "dcgc_control.cpp"
LIB = ROOT / "cpp" / "libkpm_dcgc_control_bank.so"

P = ct.POINTER(ct.c_double)
U8 = ct.POINTER(ct.c_uint8)


def ptr(array: np.ndarray) -> P:
    return array.ctypes.data_as(P)


def compile_library() -> ct.CDLL:
    subprocess.run(
        [
            "g++", "-O3", "-march=native", "-std=c++17", "-fopenmp",
            "-Wall", "-Wextra", "-Wpedantic", "-Wconversion", "-Wshadow",
            "-fPIC", "-shared", str(SRC), "-o", str(LIB),
        ],
        check=True,
    )
    library = ct.CDLL(str(LIB))
    fn = library.kpm_dcgc_control_bank
    fn.argtypes = [
        P, P, P, ct.c_size_t, ct.c_size_t,
        P, P, P, P, P, P, U8,
        ct.c_double, P, ct.c_double, ct.c_double, ct.c_int,
        ct.c_double, ct.c_double, ct.c_double, ct.c_double,
        ct.c_double, ct.c_double, ct.c_double, ct.c_double,
        ct.c_double, P, P, P, P, P, P, ct.c_int,
    ]
    fn.restype = ct.c_int
    return library


def prepare_bank(sample_rate: int, centers: np.ndarray, sample_count: int):
    rng = np.random.default_rng(20261203)
    channels = 2
    streams = channels * len(centers)
    level_ratio = 10.0 ** (45.0 / 20.0)
    sources = [
        np.ascontiguousarray(rng.normal(0.0, level_ratio, sample_count)),
        np.ascontiguousarray(rng.normal(0.0, level_ratio, sample_count)),
    ]
    models = [DCGCChannel(sample_rate, float(center)) for center in centers]

    main = np.empty((streams, sample_count), dtype=np.float64)
    level = np.empty_like(main)
    level_hpaf = np.empty_like(main)
    main_peaks = np.empty(streams, dtype=np.float64)
    row = 0
    for channel in range(channels):
        source = sources[channel]
        for model in models:
            # FFT convolution is the same zero-state finite-FIR operation as
            # lfilter for the retained first N samples, but avoids a costly
            # O(N * tap_count) setup pass over every band in this bank test.
            main[row] = signal.fftconvolve(
                source, model.main_pgc_taps, mode="full"
            )[:sample_count]
            level[row] = signal.fftconvolve(
                source, model.level_pgc_taps, mode="full"
            )[:sample_count]
            level_hpaf[row], _ = signal.sosfilt(
                model.level_hpaf_sos, level[row],
                zi=np.zeros((model.params.compensation_sections, 2)),
            )
            main_peaks[row] = model.main_peak_hz
            row += 1

    # Spot-check the FFT convolution preparation against direct causal FIR
    # filtering at the lowest supported center before using it as input data.
    direct_main, _ = signal.lfilter(
        models[0].main_pgc_taps, [1.0], sources[0],
        zi=np.zeros(len(models[0].main_pgc_taps) - 1),
    )
    direct_level, _ = signal.lfilter(
        models[0].level_pgc_taps, [1.0], sources[0],
        zi=np.zeros(len(models[0].level_pgc_taps) - 1),
    )
    np.testing.assert_allclose(main[0], direct_main, rtol=1e-11, atol=2e-13)
    np.testing.assert_allclose(level[0], direct_level, rtol=1e-11, atol=2e-13)
    return models, main, level, level_hpaf, main_peaks


def python_control(model: DCGCChannel, main: np.ndarray,
                   level: np.ndarray, level_hpaf: np.ndarray):
    p = model.params
    n = len(main)
    fs = model.sample_rate
    out = np.empty(n)
    raw_a = np.empty(n)
    used_a = np.empty(n)
    ratio_a = np.empty(n)
    s1_a = np.empty(n)
    s2_a = np.empty(n)
    clipped = np.zeros(n, dtype=np.bool_)
    s1 = 0.0
    s2 = 0.0
    decay = math.exp(-math.log(2.0) / (p.tau_level_ms * 1e-3 * fs))
    ar = 10.0 ** (p.reference_level_db / 20.0)
    x1 = np.zeros(p.compensation_sections)
    x2 = np.zeros_like(x1)
    y1 = np.zeros_like(x1)
    y2 = np.zeros_like(x1)

    for i in range(n):
        s1 = max(s1 * decay, max(float(level[i]), 0.0))
        s2 = max(s2 * decay, max(float(level_hpaf[i]), 0.0))
        mix = (
            p.w_level * ar * (s1 / ar) ** p.v1_level
            + (1.0 - p.w_level) * ar * (s2 / ar) ** p.v2_level
        )
        raw = 20.0 * math.log10(max(mix, 1e-15))
        used = min(p.max_control_level_db, max(p.min_control_level_db, raw))
        ratio = p.fratio_intercept + p.fratio_slope_per_db * used
        center = ratio * model.main_peak_hz
        sos = asymmetric_compensation_sos(
            fs, center, p.b2, p.c2, p.compensation_sections
        )
        value = float(main[i])
        for j in range(p.compensation_sections):
            _, b1, b2, _, a1, a2 = sos[j]
            result = value + b1 * x1[j] + b2 * x2[j] - a1 * y1[j] - a2 * y2[j]
            x2[j] = x1[j]
            x1[j] = value
            y2[j] = y1[j]
            y1[j] = result
            value = result
        out[i] = value
        raw_a[i] = raw
        used_a[i] = used
        ratio_a[i] = ratio
        s1_a[i] = s1
        s2_a[i] = s2
        clipped[i] = used != raw

    return out, raw_a, used_a, ratio_a, s1_a, s2_a, clipped


def make_state(streams: int, sections: int):
    return (
        np.zeros(streams, dtype=np.float64),
        np.zeros(streams, dtype=np.float64),
        np.zeros((streams, sections), dtype=np.float64),
        np.zeros((streams, sections), dtype=np.float64),
        np.zeros((streams, sections), dtype=np.float64),
        np.zeros((streams, sections), dtype=np.float64),
    )


def cpp_bank(library, models, main, level, level_hpaf, main_peaks,
             threads: int, state=None):
    streams, n = main.shape
    p = models[0].params
    sections = p.compensation_sections
    outputs = [np.empty((streams, n), dtype=np.float64) for _ in range(6)]
    clipped = np.empty((streams, n), dtype=np.uint8)
    if state is None:
        state = make_state(streams, sections)
    state_s1, state_s2, x1, x2, y1, y2 = state

    rc = library.kpm_dcgc_control_bank(
        ptr(main), ptr(level), ptr(level_hpaf), streams, n,
        *[ptr(array) for array in outputs],
        clipped.ctypes.data_as(U8), float(models[0].sample_rate),
        ptr(main_peaks), p.b2, p.c2, sections,
        p.fratio_intercept, p.fratio_slope_per_db,
        p.tau_level_ms, p.w_level, p.v1_level, p.v2_level,
        p.reference_level_db, p.min_control_level_db,
        p.max_control_level_db,
        ptr(state_s1), ptr(state_s2), ptr(x1), ptr(x2), ptr(y1), ptr(y2),
        threads,
    )
    if rc:
        raise RuntimeError(f"C++ dcGC bank failed with status {rc}")
    return (*outputs, clipped.astype(np.bool_)), state


def median_time(callable_, repeats: int = 5) -> float:
    times = []
    for _ in range(repeats):
        start = time.perf_counter()
        callable_()
        times.append(time.perf_counter() - start)
    return float(np.median(times))


def main_run():
    sample_rate = 48000
    # The current pGC approximation rejects the lowest 20 Hz ERB center
    # because its derived peak falls below zero. The 40 supported centers
    # are used explicitly rather than silently modifying that model.
    centers = erb_centers(sample_rate, 48.9205, 20000.0, 1.0)
    if len(centers) != 40:
        raise AssertionError(f"Expected 40 supported ERB centers, got {len(centers)}")
    sample_count = 9600  # 200 ms: enough work to measure stream parallelism.
    models, main, level, level_hpaf, peaks = prepare_bank(
        sample_rate, centers, sample_count
    )
    streams = len(models) * 2
    library = compile_library()

    cpp_one, state_one = cpp_bank(
        library, models, main, level, level_hpaf, peaks, threads=1
    )
    cpp_multi, _ = cpp_bank(
        library, models, main, level, level_hpaf, peaks, threads=2
    )
    for label, one, multi in zip(
        ("output", "raw_db", "used_db", "ratio", "s1", "s2", "clipped"),
        cpp_one, cpp_multi,
    ):
        np.testing.assert_array_equal(one, multi, err_msg=f"thread parity: {label}")

    python_results = []
    for channel in range(2):
        source_offset = channel * len(models)
        for band_index, model in enumerate(models):
            row = source_offset + band_index
            python_results.append(
                python_control(model, main[row], level[row], level_hpaf[row])
            )
    py_arrays = tuple(
        np.stack([entry[index] for entry in python_results], axis=0)
        for index in range(7)
    )
    errors = []
    for label, expected, actual in zip(
        ("output", "raw_db", "used_db", "ratio", "s1", "s2", "clipped"),
        py_arrays, cpp_one,
    ):
        if expected.dtype == np.bool_:
            np.testing.assert_array_equal(expected, actual)
            errors.append((label, 0.0))
        else:
            np.testing.assert_allclose(actual, expected, rtol=1e-10, atol=5e-11)
            errors.append((label, float(np.max(np.abs(actual - expected)))))

    # Verify that each stream retains its own controller + four-section IIR
    # histories when a bank is split into irregular chunks.
    chunk_state = make_state(streams, models[0].params.compensation_sections)
    chunk_outputs = [[] for _ in range(7)]
    chunk_size = 997
    for start in range(0, sample_count, chunk_size):
        stop = min(sample_count, start + chunk_size)
        parts = [np.ascontiguousarray(a[:, start:stop])
                 for a in (main, level, level_hpaf)]
        result, chunk_state = cpp_bank(
            library, models, *parts, peaks, threads=2, state=chunk_state
        )
        for index, array in enumerate(result):
            chunk_outputs[index].append(array)
    chunked = tuple(np.concatenate(parts, axis=1) for parts in chunk_outputs)
    for label, whole, parts in zip(
        ("output", "raw_db", "used_db", "ratio", "s1", "s2", "clipped"),
        cpp_multi, chunked,
    ):
        if whole.dtype == np.bool_:
            np.testing.assert_array_equal(whole, parts)
        else:
            np.testing.assert_allclose(whole, parts, rtol=1e-12, atol=1e-10)

    # Time the complete dynamic-control bank only. The pGC FIR and fixed
    # level-path filters above remain SciPy and are intentionally excluded.
    one_thread = median_time(
        lambda: cpp_bank(library, models, main, level, level_hpaf, peaks, 1), 7
    )
    two_threads = median_time(
        lambda: cpp_bank(library, models, main, level, level_hpaf, peaks, 2), 7
    )
    python_time = median_time(lambda: [
        python_control(models[row % len(models)], main[row], level[row], level_hpaf[row])
        for row in range(streams)
    ], 1)

    print(f"streams={streams}; channels=2; bands={len(models)}; sample_rate={sample_rate}; samples={sample_count}")
    print("supported_center_range_hz=", (float(centers[0]), float(centers[-1])))
    print("upstream_fft_fir_vs_direct_lfilter=PASS")
    print("python_cpp_parity=PASS; independent_streams=PASS")
    print("thread_1_vs_2_exact_parity=PASS")
    print("irregular_997_sample_chunk_continuity=PASS")
    print("max_abs_errors=", dict(errors))
    print("dynamic_control_python_s=", python_time)
    print("dynamic_control_cpp_1_thread_s=", one_thread)
    print("dynamic_control_cpp_2_threads_s=", two_threads)
    print("speedup_vs_python_1_thread=", python_time / one_thread)
    print("speedup_vs_python_2_threads=", python_time / two_threads)
    print("cpp_parallel_gain=", one_thread / two_threads)
    print("throughput_stream_samples_per_s_2_threads=", streams * sample_count / two_threads)


if __name__ == "__main__":
    try:
        main_run()
    finally:
        LIB.unlink(missing_ok=True)
