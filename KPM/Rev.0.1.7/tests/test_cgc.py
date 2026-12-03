import numpy as np
import pytest
from kpm.cgc import cgc_magnitude_response, cgc_power_weights


def test_cgc_response_is_finite_and_nonnegative():
    f = np.linspace(0.0, 12000.0, 8193)
    h = cgc_magnitude_response(f, 1000.0, 50.0)
    assert np.all(np.isfinite(h))
    assert np.all(h >= 0.0)


def test_cgc_is_level_dependent_and_reference_normalized():
    f = np.linspace(0.0, 8000.0, 16385)
    low = cgc_magnitude_response(f, 1000.0, 30.0)
    high = cgc_magnitude_response(f, 1000.0, 70.0)
    assert np.max(high) == pytest.approx(1.0, rel=1e-10)
    assert np.max(low) > np.max(high)
    assert not np.allclose(low, high)


def test_cgc_bank_shape():
    f = np.linspace(0.0, 24000.0, 32769)
    w = cgc_power_weights(f, [100.0, 1000.0, 10000.0], 50.0)
    assert w.shape == (3, len(f))
    assert np.all(np.isfinite(w))


def test_cgc_rejects_uncalibrated_or_out_of_fit_levels():
    f = np.linspace(0.0, 12000.0, 8193)
    with pytest.raises(ValueError):
        cgc_magnitude_response(f, 1000.0, -20.0)
    with pytest.raises(ValueError):
        cgc_magnitude_response(f, 1000.0, 80.0)


def test_cgc_rejects_too_low_center_frequency_for_parameterization():
    f = np.linspace(0.0, 12000.0, 8193)
    with pytest.raises(ValueError):
        cgc_magnitude_response(f, 20.0, 50.0)
