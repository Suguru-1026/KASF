import numpy as np
import pytest
from kpm.roex import roex_p, roex_weights, roex_excitation


def test_roex_peak_is_unity():
    centers = np.array([100.0, 1000.0, 10000.0])
    w = roex_weights(centers, centers)
    assert np.allclose(np.diag(w), 1.0)


def test_roex_is_symmetric_and_monotonic_away_from_center():
    fc = 1000.0
    f = np.array([500.0, 750.0, 1000.0, 1250.0, 1500.0])
    w = roex_weights(f, np.array([fc]))[0]
    assert np.allclose(w[0], w[-1])
    assert np.allclose(w[1], w[-2])
    assert np.all(np.diff(w[:3]) > 0)
    assert np.all(np.diff(w[2:]) < 0)


def test_roex_excitation_constant_psd_positive():
    f = np.linspace(0, 24000, 8193)
    centers = np.array([100.0, 1000.0, 10000.0])
    out = roex_excitation(np.ones_like(f), f, centers)
    assert out.shape == centers.shape
    assert np.all(out > 0)


def test_roex_rejects_invalid_inputs():
    with pytest.raises(ValueError):
        roex_p([0.0])
    with pytest.raises(ValueError):
        roex_weights([0, 2, 1], [1])
    with pytest.raises(ValueError):
        roex_excitation([-1, 1, 1], [0, 1, 2], [1])
