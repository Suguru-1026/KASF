
"""KPM research reference implementation (early alpha).

Scope: validated PCM handling, signal-domain metrics, ERB utilities,
stable Gammatone filtering, and subband envelope extraction.
Not a standards-conformance implementation and not a complete psychoacoustic model.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
import numpy as np
from scipy import signal
from scipy.signal import hilbert

Array = np.ndarray

class KPMInputError(ValueError):
    pass

@dataclass(frozen=True)
class Audio:
    samples: Array
    sample_rate: int
    layout: str = "unknown"

    def __post_init__(self):
        x = np.asarray(self.samples)
        if x.ndim == 1:
            x = x[:, None]
        if x.ndim != 2:
            raise KPMInputError("Audio must have shape (samples,) or (samples, channels)")
        if not isinstance(self.sample_rate, (int, np.integer)) or self.sample_rate <= 0:
            raise KPMInputError("sample_rate must be a positive integer")
        if x.shape[0] == 0 or x.shape[1] == 0:
            raise KPMInputError("Audio must contain at least one sample and channel")
        if not np.issubdtype(x.dtype, np.number) or np.issubdtype(x.dtype, np.complexfloating):
            raise KPMInputError("Audio samples must be real-valued numeric PCM")
        if not np.all(np.isfinite(x)):
            raise KPMInputError("Audio contains NaN or Infinity")
        object.__setattr__(self, "samples", np.asarray(x, dtype=np.float64))

    @property
    def channels(self) -> int:
        return self.samples.shape[1]

    @property
    def duration(self) -> float:
        return self.samples.shape[0] / self.sample_rate

def validate_pair(reference: Audio, reconstructed: Audio) -> None:
    if reference.sample_rate != reconstructed.sample_rate:
        raise KPMInputError("Sample-rate mismatch; explicit resampling is required")
    if reference.channels != reconstructed.channels:
        raise KPMInputError("Channel-count mismatch; no implicit downmix is allowed")
    if reference.samples.shape != reconstructed.samples.shape:
        raise KPMInputError("Length/shape mismatch; explicit synchronization is required")

def db20(x: Array, floor_db: float = -300.0) -> Array:
    x = np.asarray(x, dtype=np.float64)
    floor = 10.0 ** (floor_db / 20.0)
    return 20.0 * np.log10(np.maximum(np.abs(x), floor))

def db10(x: Array, floor_db: float = -300.0) -> Array:
    x = np.asarray(x, dtype=np.float64)
    floor = 10.0 ** (floor_db / 10.0)
    return 10.0 * np.log10(np.maximum(x, floor))

def signal_metrics(reference: Audio, reconstructed: Audio) -> dict:
    validate_pair(reference, reconstructed)
    x, y = reference.samples, reconstructed.samples
    e = x - y
    mse = np.mean(e * e, axis=0)
    ref_power = np.mean(x * x, axis=0)
    nmse = np.divide(mse, ref_power, out=np.full_like(mse, np.inf), where=ref_power > 0)
    snr = np.where(mse > 0, 10*np.log10(np.maximum(ref_power, 1e-300)/np.maximum(mse, 1e-300)), np.inf)
    return {
        "mse_per_channel": mse,
        "nmse_per_channel": nmse,
        "snr_db_per_channel": snr,
        "peak_error_per_channel": np.max(np.abs(e), axis=0),
        "rms_reference_per_channel": np.sqrt(ref_power),
        "rms_reconstructed_per_channel": np.sqrt(np.mean(y*y, axis=0)),
    }

def erb_hz(f_hz: Array | float) -> Array:
    f = np.asarray(f_hz, dtype=np.float64)
    return 24.7 * (1.0 + 0.00437 * f)

def hz_to_erb_rate(f_hz: Array | float) -> Array:
    f = np.asarray(f_hz, dtype=np.float64)
    if np.any(f < 0):
        raise ValueError("Frequency must be non-negative")
    return 21.4 * np.log10(1.0 + 0.00437 * f)

def erb_rate_to_hz(erb_rate: Array | float) -> Array:
    e = np.asarray(erb_rate, dtype=np.float64)
    return (10.0 ** (e / 21.4) - 1.0) / 0.00437

def erb_centers(sample_rate: int, low_hz: float = 20.0,
                high_hz: float = 20000.0, spacing_erb: float = 1.0) -> Array:
    if sample_rate <= 0 or low_hz <= 0 or spacing_erb <= 0:
        raise ValueError("Invalid sample rate, lower frequency, or ERB spacing")
    nyquist = sample_rate / 2.0
    # Keep filter centers below Nyquist; edge guard is a design heuristic.
    upper = min(float(high_hz), nyquist - float(erb_hz(nyquist))/2.0)
    if upper <= low_hz:
        raise ValueError("No usable frequency range at this sample rate")
    elo, ehi = hz_to_erb_rate(low_hz), hz_to_erb_rate(upper)
    n = max(2, int(np.floor((ehi-elo)/spacing_erb)) + 1)
    rates = np.linspace(elo, ehi, n)
    return erb_rate_to_hz(rates)

def gammatone_sos(sample_rate: int, center_hz: float, order: int = 4) -> Array:
    """Return numerically stable SOS for a fourth-order IIR Gammatone.

    scipy.signal.gammatone supplies the transfer function; SOS conversion is
    used to avoid direct high-order polynomial filtering.
    """
    if not (0 < center_hz < sample_rate/2):
        raise ValueError("Center frequency must lie below Nyquist")
    if order != 4:
        raise ValueError("This reference backend currently supports order=4")
    b, a = signal.gammatone(center_hz, "iir", fs=sample_rate)
    return signal.tf2sos(b, a)

def filter_gammatone(x: Array, sample_rate: int, center_hz: float,
                     zi: Array | None = None) -> tuple[Array, Array]:
    x = np.asarray(x, dtype=np.float64)
    sos = gammatone_sos(sample_rate, center_hz)
    if x.ndim != 1:
        raise ValueError("filter_gammatone expects one channel")
    if zi is None:
        # Explicit zero-state initialization keeps chunk continuation exact.
        zi = np.zeros((sos.shape[0], 2), dtype=np.float64)
    return signal.sosfilt(sos, x, zi=zi)

def filter_gammatone_chunked(x: Array, sample_rate: int, center_hz: float,
                             chunk_size: int = 4096) -> Array:
    x = np.asarray(x, dtype=np.float64)
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    sos = gammatone_sos(sample_rate, center_hz)
    zi = np.zeros((sos.shape[0], 2), dtype=np.float64)
    out = np.empty_like(x)
    for start in range(0, len(x), chunk_size):
        stop = min(len(x), start + chunk_size)
        out[start:stop], zi = signal.sosfilt(sos, x[start:stop], zi=zi)
    return out


def gammatone_fir(sample_rate: int, center_hz: float, order: int = 4,
                  tail_db: float = 90.0) -> Array:
    """Design a sampled real Gammatone impulse response.

    This is a transparent research FIR approximation, not a claim of exact
    equivalence to every canonical digital Gammatone implementation.
    """
    if not (0 < center_hz < sample_rate/2):
        raise ValueError("Center frequency must lie below Nyquist")
    if order != 4:
        raise ValueError("This reference backend currently supports order=4")
    if tail_db <= 20:
        raise ValueError("tail_db must exceed 20 dB")
    bandwidth = 1.019 * float(erb_hz(center_hz))
    decay = 2.0 * np.pi * bandwidth / sample_rate
    n_peak = (order - 1) / decay
    n_tail = -np.log(10.0 ** (-tail_db / 20.0)) / decay
    n_max = int(np.ceil(n_peak + n_tail + 10))
    n = np.arange(n_max + 1, dtype=np.float64)
    h = (n / sample_rate) ** (order - 1)
    h *= np.exp(-decay * n) * np.cos(2.0 * np.pi * center_hz * n / sample_rate)
    _, response = signal.freqz(h, worN=np.array([2.0 * np.pi * center_hz / sample_rate]))
    gain = abs(response[0])
    if not np.isfinite(gain) or gain <= np.finfo(float).tiny:
        raise FloatingPointError("Unable to normalize Gammatone FIR")
    return h / gain

def filter_gammatone_fir(x: Array, sample_rate: int, center_hz: float,
                         zi: Array | None = None) -> tuple[Array, Array]:
    """Causal FIR filtering with state suitable for chunk continuation."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim != 1:
        raise ValueError("filter_gammatone_fir expects one channel")
    taps = gammatone_fir(sample_rate, center_hz)
    if zi is None:
        zi = np.zeros(len(taps) - 1, dtype=np.float64)
    return signal.lfilter(taps, [1.0], x, zi=zi)

def filter_gammatone_fir_chunked(x: Array, sample_rate: int, center_hz: float,
                                 chunk_size: int = 4096) -> Array:
    x = np.asarray(x, dtype=np.float64)
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    taps = gammatone_fir(sample_rate, center_hz)
    zi = np.zeros(len(taps) - 1, dtype=np.float64)
    out = np.empty_like(x)
    for start in range(0, len(x), chunk_size):
        stop = min(len(x), start + chunk_size)
        out[start:stop], zi = signal.lfilter(taps, [1.0], x[start:stop], zi=zi)
    return out

def envelope_squared_lpf(x: Array, sample_rate: int, cutoff_hz: float = 100.0,
                         order: int = 2) -> Array:
    """Smoothed power envelope. Returns linear power, not amplitude."""
    x = np.asarray(x, dtype=np.float64)
    if not (0 < cutoff_hz < sample_rate/2):
        raise ValueError("cutoff_hz must lie between zero and Nyquist")
    sos = signal.butter(order, cutoff_hz, btype="lowpass", fs=sample_rate, output="sos")
    # Causal filtering preserves streaming behavior; startup transient is retained.
    return signal.sosfilt(sos, x*x)

def envelope_hilbert(x: Array) -> Array:
    return np.abs(hilbert(np.asarray(x, dtype=np.float64)))

def frame_rms(x: Array, frame_length: int, hop_length: int) -> Array:
    x = np.asarray(x, dtype=np.float64)
    if frame_length <= 0 or hop_length <= 0:
        raise ValueError("Frame and hop lengths must be positive")
    if len(x) < frame_length:
        return np.array([], dtype=np.float64)
    frames = np.lib.stride_tricks.sliding_window_view(x, frame_length)[::hop_length]
    return np.sqrt(np.mean(frames*frames, axis=-1))

def multiresolution_spectral_difference(reference: Audio, reconstructed: Audio,
                                        frame_sizes=(256, 512, 1024, 2048),
                                        hop_fraction=0.5) -> dict:
    validate_pair(reference, reconstructed)
    if not (0 < hop_fraction <= 1):
        raise ValueError("hop_fraction must be in (0, 1]")
    results = {}
    for nfft in frame_sizes:
        if nfft < 16:
            raise ValueError("Frame sizes must be >= 16")
        hop = max(1, int(nfft * hop_fraction))
        window = signal.windows.hann(nfft, sym=False)
        per_channel = []
        for ch in range(reference.channels):
            x, y = reference.samples[:, ch], reconstructed.samples[:, ch]
            if len(x) < nfft:
                per_channel.append(float("nan"))
                continue
            def stft_mag(z):
                _, _, Z = signal.stft(z, fs=reference.sample_rate, window=window,
                                      nperseg=nfft, noverlap=nfft-hop,
                                      boundary=None, padded=False)
                return np.abs(Z)
            X, Y = stft_mag(x), stft_mag(y)
            denom = np.linalg.norm(X)
            per_channel.append(float(np.linalg.norm(X-Y) / max(denom, 1e-15)))
        results[int(nfft)] = np.asarray(per_channel)
    return results

def estimate_delay(reference: Array, reconstructed: Array, max_lag: int | None = None) -> int:
    """Estimate integer delay; positive means reconstructed lags reference."""
    x = np.asarray(reference, dtype=np.float64)
    y = np.asarray(reconstructed, dtype=np.float64)
    if x.ndim != 1 or y.ndim != 1 or len(x) != len(y):
        raise ValueError("Delay estimation requires equal-length mono arrays")
    x = x - np.mean(x)
    y = y - np.mean(y)
    corr = signal.correlate(y, x, mode="full", method="fft")
    lags = signal.correlation_lags(len(y), len(x), mode="full")
    if max_lag is not None:
        keep = np.abs(lags) <= max_lag
        corr, lags = corr[keep], lags[keep]
    return int(lags[np.argmax(corr)])

def compare_envelopes(reference_subband: Array, reconstructed_subband: Array,
                       sample_rate: int, cutoff_hz: float = 100.0) -> dict:
    """Compare independent power envelopes; no residual-as-audible-target assumption."""
    x = envelope_squared_lpf(reference_subband, sample_rate, cutoff_hz)
    y = envelope_squared_lpf(reconstructed_subband, sample_rate, cutoff_hz)
    denom = np.linalg.norm(x)
    return {
        "reference_power_envelope": x,
        "reconstructed_power_envelope": y,
        "relative_envelope_error": float(np.linalg.norm(x-y)/max(denom, 1e-15)),
    }

# Roex is kept in a separate module to keep the core import surface compact.


# Optional experimental native dcGC streaming backend.
from .dcgc_stream import DCGCStreamBank  # noqa: E402

# MRA-facing integration contract (diagnostics only; MRA retains decisions).
from .mra_adapter import (  # noqa: E402
    AcousticCalibration,
    KPMAnalysisResult,
    KPMIntegrationConfig,
    KPMIntegrationError,
    KPMMRAAdapter,
    MRA_RESULT_SCHEMA_VERSION,
    analyze_pair,
)
