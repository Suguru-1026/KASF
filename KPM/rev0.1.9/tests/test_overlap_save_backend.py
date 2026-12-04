from pathlib import Path
import shutil
import struct
import subprocess

import numpy as np
import pytest
from scipy import signal

from kpm import gammatone_fir

ROOT = Path(__file__).resolve().parents[1]
FFTW_THREADS = Path("/lib/x86_64-linux-gnu/libfftw3_threads.so.3")
FFTW_CORE = Path("/lib/x86_64-linux-gnu/libfftw3.so.3")


@pytest.mark.skipif(not (shutil.which("g++") and FFTW_THREADS.exists() and FFTW_CORE.exists()),
                    reason="C++ compiler or FFTW runtime not available")
def test_overlap_save_backend_matches_scipy(tmp_path):
    source = ROOT / "cpp" / "filter_bank_overlap_save.cpp"
    binary = tmp_path / "filter_bank_overlap_save"
    subprocess.run([
        "g++", "-O2", str(source), str(FFTW_THREADS), str(FFTW_CORE),
        "-lpthread", "-o", str(binary)
    ], check=True)

    fs = 48000
    taps = [gammatone_fir(fs, f) for f in (20.0, 1000.0, 10000.0)]
    rng = np.random.default_rng(777)
    x = rng.normal(0.0, 0.1, size=(2051, 2)).astype(np.float64)
    input_path, coeff_path, output_path = (tmp_path / "input.bin",
                                          tmp_path / "coeffs.bin",
                                          tmp_path / "output.bin")
    x.tofile(input_path)
    with coeff_path.open("wb") as f:
        for h in taps:
            f.write(struct.pack("<Q", len(h)))
            np.asarray(h, dtype=np.float64).tofile(f)

    subprocess.run([
        str(binary), str(len(x)), "2", str(len(taps)), "1", "127", "1",
        str(input_path), str(coeff_path), str(output_path), "pytest"
    ], check=True, capture_output=True, text=True)
    actual = np.fromfile(output_path, dtype=np.float64).reshape(len(taps), 2, len(x))
    expected = np.empty_like(actual)
    for b, h in enumerate(taps):
        for ch in range(2):
            expected[b, ch] = signal.lfilter(h, [1.0], x[:, ch])
    np.testing.assert_allclose(actual, expected, rtol=1e-11, atol=2e-9)
