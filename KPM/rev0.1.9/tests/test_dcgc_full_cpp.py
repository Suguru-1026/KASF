from pathlib import Path
import os
import subprocess
import sys


def test_cpp_fftw_full_dcgc_bank_matches_python_and_preserves_block_state():
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, str(root / "experiments" / "benchmark_dcgc_full_cpp.py"), "--quick"],
        cwd=root,
        env={**os.environ, "PYTHONPATH": str(root)},
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    assert "quick_validation=PASS" in result.stdout
    assert "python_cpp_max_abs=" in result.stdout
    assert "block_thread_max_abs=" in result.stdout
    assert not (root / "cpp" / "dcgc_full_bank").exists()
