
import numpy as np
import pytest
from scipy import signal
from kpm import (
    Audio, KPMInputError, validate_pair, signal_metrics, erb_hz,
    hz_to_erb_rate, erb_rate_to_hz, erb_centers, gammatone_sos,
    filter_gammatone, filter_gammatone_chunked, envelope_squared_lpf,
    envelope_hilbert, frame_rms, multiresolution_spectral_difference,
    estimate_delay, compare_envelopes, gammatone_fir,
    filter_gammatone_fir, filter_gammatone_fir_chunked
)

def test_audio_mono_is_normalized_to_2d():
    a = Audio(np.ones(128), 48000)
    assert a.samples.shape == (128, 1)
    assert a.channels == 1

def test_reject_nan_and_invalid_sample_rate():
    with pytest.raises(KPMInputError):
        Audio(np.array([0.0, np.nan]), 48000)
    with pytest.raises(KPMInputError):
        Audio(np.ones(8), 0)

def test_pair_validation_rejects_rate_and_channel_mismatch():
    a = Audio(np.zeros((100, 2)), 48000)
    with pytest.raises(KPMInputError):
        validate_pair(a, Audio(np.zeros((100, 2)), 44100))
    with pytest.raises(KPMInputError):
        validate_pair(a, Audio(np.zeros(100), 48000))

def test_identical_signal_metrics():
    x = np.sin(2*np.pi*440*np.arange(4096)/48000)
    a = Audio(x, 48000)
    m = signal_metrics(a, a)
    assert np.all(m["mse_per_channel"] == 0)
    assert np.isinf(m["snr_db_per_channel"][0])

def test_noisy_signal_has_finite_error_metrics():
    rng = np.random.default_rng(7)
    x = rng.normal(size=4096)
    y = x + 0.01*rng.normal(size=4096)
    m = signal_metrics(Audio(x, 48000), Audio(y, 48000))
    assert m["mse_per_channel"][0] > 0
    assert m["snr_db_per_channel"][0] > 20

def test_erb_roundtrip():
    f = np.array([20, 100, 1000, 10000, 20000.0])
    assert np.allclose(erb_rate_to_hz(hz_to_erb_rate(f)), f, rtol=1e-11)
    assert np.all(erb_hz(f) > 0)

def test_erb_centers_are_increasing_and_below_nyquist():
    c = erb_centers(48000)
    assert len(c) > 20
    assert np.all(np.diff(c) > 0)
    assert c[-1] <= 20000.01

def test_gammatone_sos_is_finite_at_low_and_high_centers():
    for f in (25.0, 100.0, 1000.0, 10000.0):
        sos = gammatone_sos(48000, f)
        assert np.all(np.isfinite(sos))
        assert sos.shape[1] == 6

@pytest.mark.parametrize("center", [40.0, 440.0, 8000.0])
def test_chunked_gammatone_matches_full(center):
    rng = np.random.default_rng(3)
    x = rng.normal(size=12000)
    full, _ = filter_gammatone(x, 48000, center)
    chunked = filter_gammatone_chunked(x, 48000, center, chunk_size=777)
    assert np.allclose(full, chunked, rtol=1e-10, atol=1e-12)

def test_power_envelope_is_nonnegative_and_finite():
    t = np.arange(8000)/48000
    x = np.sin(2*np.pi*1000*t)
    p = envelope_squared_lpf(x, 48000, 100)
    assert np.all(np.isfinite(p))
    assert np.min(p) >= 0

def test_hilbert_envelope_of_tone_is_nearly_constant():
    t = np.arange(4096)/48000
    x = np.sin(2*np.pi*1000*t)
    env = envelope_hilbert(x)
    assert abs(np.median(env)-1.0) < 0.02

def test_frame_rms():
    x = np.ones(1024)
    rms = frame_rms(x, 256, 128)
    assert len(rms) == 7
    assert np.allclose(rms, 1.0)

def test_multiresolution_spectral_difference_identical_is_zero():
    rng = np.random.default_rng(2)
    x = rng.normal(size=8192)
    a = Audio(x, 48000)
    d = multiresolution_spectral_difference(a, a, frame_sizes=(256, 512))
    assert np.allclose(d[256], 0)
    assert np.allclose(d[512], 0)

def test_delay_sign_convention():
    rng = np.random.default_rng(4)
    x = rng.normal(size=4000)
    y = np.concatenate([np.zeros(13), x[:-13]])
    assert estimate_delay(x, y, max_lag=30) == 13

def test_envelope_comparison_identical_is_zero():
    t = np.arange(4096)/48000
    x = np.sin(2*np.pi*500*t)
    result = compare_envelopes(x, x, 48000)
    assert result["relative_envelope_error"] == 0


@pytest.mark.parametrize("center", [20.0, 49.0, 117.0, 440.0, 10000.0])
def test_fir_gammatone_peak_is_near_requested_center(center):
    taps = gammatone_fir(48000, center)
    f, h = signal.freqz(taps, worN=262144, fs=48000)
    peak = f[np.argmax(np.abs(h))]
    # Low-frequency finite-length ripple and FFT-bin quantization are allowed.
    assert abs(peak-center) < max(2.0, center*0.002)

def test_fir_gammatone_chunked_matches_full():
    rng = np.random.default_rng(8)
    x = rng.normal(size=5000)
    full, _ = filter_gammatone_fir(x, 48000, 100.0)
    chunked = filter_gammatone_fir_chunked(x, 48000, 100.0, chunk_size=333)
    assert np.allclose(full, chunked, rtol=1e-11, atol=1e-12)

def test_fir_gammatone_finite_taps_and_normalized_peak():
    taps = gammatone_fir(48000, 20.0)
    assert np.all(np.isfinite(taps))
    _, h = signal.freqz(taps, worN=np.array([2*np.pi*20/48000]))
    assert abs(abs(h[0])-1.0) < 1e-10


def test_iir_filter_returned_state_continues_full_filter():
    rng = np.random.default_rng(18)
    x = rng.normal(size=6000)
    full, _ = filter_gammatone(x, 48000, 440.0)
    first, state = filter_gammatone(x[:2111], 48000, 440.0)
    second, _ = filter_gammatone(x[2111:], 48000, 440.0, zi=state)
    assert np.allclose(np.concatenate([first, second]), full, rtol=1e-11, atol=1e-12)


def test_fir_gammatone_bandwidth_tracks_fourth_order_theory_away_from_low_edge():
    # For an ideal fourth-order Gammatone, the -3 dB width is approximately
    # 2*sqrt(2**(1/4)-1) times its bandwidth parameter.
    center = 1000.0
    taps = gammatone_fir(48000, center)
    f, h = signal.freqz(taps, worN=524288, fs=48000)
    db = 20*np.log10(np.maximum(np.abs(h), 1e-15))
    peak = int(np.argmax(db))
    target = db[peak]-3.01029995664
    left = peak
    while left > 0 and db[left] >= target:
        left -= 1
    right = peak
    while right < len(db)-1 and db[right] >= target:
        right += 1
    measured = f[right]-f[left]
    expected = 2*np.sqrt(2**(1/4)-1) * 1.019*float(erb_hz(center))
    assert abs(measured/expected-1.0) < 0.015


def test_audio_rejects_complex_samples_instead_of_discarding_imaginary_part():
    with pytest.raises(KPMInputError):
        Audio(np.array([1.0+2.0j, 0.5+0.0j]), 48000)
