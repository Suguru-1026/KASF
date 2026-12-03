"""Roex(p) spectral auditory-filter research model.

This is an exploratory frequency-domain weighting implementation, not a
complete psychoacoustic masking model or a standards-conformance claim.
"""
from __future__ import annotations
import numpy as np
from numpy.typing import ArrayLike, NDArray
from . import erb_hz


def roex_p(center_hz: ArrayLike, erb_scale: float = 1.0) -> NDArray[np.float64]:
    """Return the conventional p parameter, p = 4*fc/ERB(fc)."""
    fc = np.asarray(center_hz, dtype=np.float64)
    if np.any(~np.isfinite(fc)) or np.any(fc <= 0):
        raise ValueError("center frequencies must be finite and positive")
    if not np.isfinite(erb_scale) or erb_scale <= 0:
        raise ValueError("erb_scale must be finite and positive")
    return 4.0 * fc / (erb_scale * erb_hz(fc))


def roex_weights(frequencies_hz: ArrayLike, centers_hz: ArrayLike,
                 erb_scale: float = 1.0) -> NDArray[np.float64]:
    """Build symmetric Roex(p) POWER weights (bands, frequency_bins).

    W(g) = (1 + p*g) * exp(-p*g), g = abs(f-fc)/fc.
    W is a power-transfer weighting, not an amplitude response. Each filter has unity weight at its center. Asymmetrical roex variants are
    deliberately not silently approximated here; they will be separate models.
    """
    f = np.asarray(frequencies_hz, dtype=np.float64)
    fc = np.asarray(centers_hz, dtype=np.float64)
    if f.ndim != 1 or len(f) < 2 or np.any(~np.isfinite(f)):
        raise ValueError("frequencies_hz must be a finite 1-D array with >=2 bins")
    if np.any(np.diff(f) <= 0) or f[0] < 0:
        raise ValueError("frequencies_hz must be increasing and non-negative")
    if fc.ndim != 1 or len(fc) == 0:
        raise ValueError("centers_hz must be a non-empty 1-D array")
    p = roex_p(fc, erb_scale)[:, None]
    g = np.abs(f[None, :] - fc[:, None]) / fc[:, None]
    return (1.0 + p * g) * np.exp(-p * g)


def roex_excitation(power_spectrum: ArrayLike, frequencies_hz: ArrayLike,
                    centers_hz: ArrayLike, erb_scale: float = 1.0) -> NDArray[np.float64]:
    """Integrate a one-sided power spectrum through Roex weights.

    `power_spectrum` may have shape (frequency_bins,) or (..., frequency_bins).
    The frequency integration uses trapezoidal quadrature. The input must be
    a linear power spectral density, not dB values or magnitude amplitudes.
    """
    f = np.asarray(frequencies_hz, dtype=np.float64)
    psd = np.asarray(power_spectrum, dtype=np.float64)
    if psd.shape[-1:] != (len(f),):
        raise ValueError("last power_spectrum dimension must match frequency bins")
    if np.any(~np.isfinite(psd)) or np.any(psd < 0):
        raise ValueError("power_spectrum must contain finite non-negative power")
    w = roex_weights(f, centers_hz, erb_scale)
    return np.trapezoid(psd[..., None, :] * w, x=f, axis=-1)
