from pathlib import Path
import subprocess
import sys


def test_cpp_dcgc_control_matches_reference_and_preserves_chunk_state():
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, str(root / "experiments" / "benchmark_dcgc_cpp.py")],
        cwd=root,
        env={**__import__("os").environ, "PYTHONPATH": str(root)},
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    assert "full_DCgcChannel_output=PASS" in result.stdout
    assert "stateful_997_sample_chunks=PASS" in result.stdout
    assert "speedup=" in result.stdout



def test_cpp_dcgc_control_bank_matches_python_and_preserves_all_stream_states():
    import numpy as np
    from experiments import benchmark_dcgc_bank_cpp as bank
    from kpm.dcgc import DCGCChannel

    sample_rate = 48000
    models = [
        DCGCChannel(sample_rate, 300.0),
        DCGCChannel(sample_rate, 1000.0),
        DCGCChannel(sample_rate, 5000.0),
    ]
    streams = 4
    samples = 257
    rng = np.random.default_rng(20261203)
    main = np.ascontiguousarray(rng.normal(0.0, 0.1, (streams, samples)))
    level = np.ascontiguousarray(np.abs(rng.normal(80.0, 15.0, (streams, samples))))
    level_hpaf = np.ascontiguousarray(np.abs(rng.normal(65.0, 12.0, (streams, samples))))
    peaks = np.array(
        [models[i % len(models)].main_peak_hz for i in range(streams)],
        dtype=np.float64,
    )

    library = bank.compile_library()
    try:
        whole, _ = bank.cpp_bank(
            library, models, main, level, level_hpaf, peaks, threads=1
        )
        parallel, _ = bank.cpp_bank(
            library, models, main, level, level_hpaf, peaks, threads=2
        )
        for actual, threaded in zip(whole, parallel):
            np.testing.assert_array_equal(actual, threaded)

        python_results = [
            bank.python_control(
                models[i % len(models)], main[i], level[i], level_hpaf[i]
            )
            for i in range(streams)
        ]
        reference = tuple(
            np.stack([row[column] for row in python_results], axis=0)
            for column in range(7)
        )
        for expected, actual in zip(reference, parallel):
            if expected.dtype == np.bool_:
                np.testing.assert_array_equal(actual, expected)
            else:
                np.testing.assert_allclose(actual, expected, rtol=1e-10, atol=5e-11)

        state = bank.make_state(streams, models[0].params.compensation_sections)
        chunked_parts = [[] for _ in range(7)]
        for first in range(0, samples, 93):
            last = min(samples, first + 93)
            parts = [np.ascontiguousarray(a[:, first:last])
                     for a in (main, level, level_hpaf)]
            result, state = bank.cpp_bank(
                library, models, *parts, peaks, threads=2, state=state
            )
            for index, values in enumerate(result):
                chunked_parts[index].append(values)
        chunked = [np.concatenate(parts, axis=1) for parts in chunked_parts]
        for expected, actual in zip(parallel, chunked):
            if expected.dtype == np.bool_:
                np.testing.assert_array_equal(actual, expected)
            else:
                np.testing.assert_allclose(actual, expected, rtol=1e-12, atol=1e-10)
    finally:
        bank.LIB.unlink(missing_ok=True)
