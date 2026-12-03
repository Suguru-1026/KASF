import numpy as np
import pytest
from scipy import signal

from kpm.cgc import cgc_magnitude_response
from kpm.dcgc import (
    DCGCChannel,
    asymmetric_compensation_sos,
    erb_rate_hz,
    erb_rate_inverse,
    passive_gammachirp_fir,
    pgc_peak_from_asymptotic,
)


def test_erb_rate_roundtrip():
    f = np.array([20.0, 100.0, 1000.0, 8000.0, 18000.0])
    np.testing.assert_allclose(erb_rate_inverse(erb_rate_hz(f)), f, rtol=1e-12, atol=1e-10)


def test_pgc_fir_is_finite_and_peak_matches_parameterization():
    h, peak = passive_gammachirp_fir(48000, 1000.0)
    assert h.ndim == 1 and len(h) > 100
    assert np.all(np.isfinite(h))
    _, response = signal.freqz(h, worN=np.array([2 * np.pi * peak / 48000]))
    assert abs(abs(response[0]) - 1.0) < 1e-10
    assert peak == pytest.approx(pgc_peak_from_asymptotic(1000.0), abs=1e-12)


def test_asymmetric_compensation_is_stable():
    sos = asymmetric_compensation_sos(48000, 1100.0, b=2.17, c=2.20)
    assert sos.shape == (4, 6)
    for row in sos:
        poles = np.roots([row[3], row[4], row[5]])
        assert np.all(np.abs(poles) < 1.0)


def test_dcgc_chunk_continuation_matches_single_pass():
    fs = 48000
    n = 4800
    t = np.arange(n) / fs
    x = (10 ** (45 / 20) * np.sqrt(2) * np.sin(2 * np.pi * 997 * t)).astype(np.float64)
    whole = DCGCChannel(fs, 1000.0).process(x)
    chunked_model = DCGCChannel(fs, 1000.0)
    chunks = [chunked_model.process(x[i:i + 317]) for i in range(0, n, 317)]
    for key in whole:
        joined = np.concatenate([part[key] for part in chunks])
        if joined.dtype == np.bool_:
            np.testing.assert_array_equal(joined, whole[key])
        else:
            np.testing.assert_allclose(joined, whole[key], rtol=1e-12, atol=1e-10)


def test_dcgc_rejects_nonmono_and_nonfinite_samples():
    model = DCGCChannel(48000, 1000.0)
    with pytest.raises(ValueError):
        model.process(np.zeros((32, 2)))
    with pytest.raises(ValueError):
        model.process(np.array([0.0, np.nan]))


def test_dynamic_hpaf_response_tracks_static_cgc_in_active_region():
    fs = 48000
    model = DCGCChannel(fs, 1000.0)
    frequencies = np.linspace(100.0, 5000.0, 12000)
    omega = 2.0 * np.pi * frequencies / fs
    _, main_pgc = signal.freqz(model.main_pgc_taps, worN=omega)
    worst_p95 = 0.0
    for level in (30.0, 40.0, 50.0, 60.0, 70.0):
        ratio = model.params.fratio_intercept + model.params.fratio_slope_per_db * level
        center = ratio * model.main_peak_hz
        sos = asymmetric_compensation_sos(fs, center, model.params.b2, model.params.c2)
        _, hpaf = signal.sosfreqz(sos, worN=omega)
        actual = np.abs(main_pgc * hpaf)
        expected = cgc_magnitude_response(frequencies, 1000.0, level)
        active = expected > expected.max() * 10 ** (-30 / 20)
        error_db = 20 * np.log10(np.maximum(actual[active], 1e-15)) - 20 * np.log10(expected[active])
        worst_p95 = max(worst_p95, float(np.percentile(np.abs(error_db), 95)))
    assert worst_p95 < 2.0


def test_dcgc_two_tone_suppressor_reduces_probe_component():
    fs = 48000
    duration = 0.18
    n = int(fs * duration)
    t = np.arange(n) / fs
    probe = np.sqrt(2) * 10 ** (40 / 20) * np.sin(2 * np.pi * 1000 * t)
    suppressor = np.sqrt(2) * 10 ** (70 / 20) * np.sin(2 * np.pi * 400 * t)
    start = int(0.08 * fs)

    def probe_amplitude(x):
        y = DCGCChannel(fs, 1000.0).process(x)["output"][start:]
        tt = t[start:]
        return 2.0 / len(y) * abs(np.dot(y, np.exp(-2j * np.pi * 1000 * tt)))

    baseline = probe_amplitude(probe)
    suppressed = probe_amplitude(probe + suppressor)
    change_db = 20 * np.log10(suppressed / baseline)
    assert change_db < -2.0


def test_dcgc_parameter_validation_rejects_invalid_values():
    from dataclasses import replace
    from kpm.dcgc import DEFAULT_DCGC_PARAMETERS

    invalid = [
        replace(DEFAULT_DCGC_PARAMETERS, tau_level_ms=0.0),
        replace(DEFAULT_DCGC_PARAMETERS, w_level=1.01),
        replace(DEFAULT_DCGC_PARAMETERS, v1_level=float("nan")),
        replace(DEFAULT_DCGC_PARAMETERS, min_control_level_db=80.0),
        replace(DEFAULT_DCGC_PARAMETERS, compensation_sections=0),
        replace(DEFAULT_DCGC_PARAMETERS, order=2.5),
    ]
    for params in invalid:
        with pytest.raises((ValueError, TypeError)):
            DCGCChannel(48000, 1000.0, params)


def test_dcgc_reset_restores_fresh_initial_state():
    fs = 48000
    t = np.arange(2048, dtype=np.float64) / fs
    x = 10 ** (45 / 20) * np.sqrt(2.0) * np.sin(2 * np.pi * 997 * t)
    model = DCGCChannel(fs, 1000.0)
    model.process(x[:1000])
    model.reset()
    after_reset = model.process(x)
    fresh = DCGCChannel(fs, 1000.0).process(x)
    for key in fresh:
        if fresh[key].dtype == np.bool_:
            np.testing.assert_array_equal(after_reset[key], fresh[key])
        else:
            np.testing.assert_allclose(after_reset[key], fresh[key], rtol=1e-12, atol=1e-10)


def test_asymmetric_compensation_rejects_nonfinite_bandwidth():
    with pytest.raises(ValueError):
        asymmetric_compensation_sos(48000, 1000.0, b=float("inf"), c=2.2)
