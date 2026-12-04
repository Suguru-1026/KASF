"""Research prototype for the static compressive gammachirp (cGC) spectrum.

This is a frequency-domain shape model, not the complete dynamic cGC filterbank.
The published control-level coefficients are expressed in dB SPL. Callers must
supply a calibrated passive-gammachirp output level in the supported 30-70 dB
range; uncalibrated PCM/dBFS values must not be substituted.
"""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np
from numpy.typing import ArrayLike, NDArray
from . import erb_hz


@dataclass(frozen=True)
class CGCParameters:
    order: int = 4
    b1: float = 1.81
    c1: float = -2.96
    b2: float = 2.17
    c2: float = 2.20
    fr_ratio_intercept: float = 0.466
    fr_ratio_slope_per_db: float = 0.0109
    min_control_level_spl_db: float = 30.0
    max_control_level_spl_db: float = 70.0


DEFAULT_CGC_PARAMETERS = CGCParameters()


def _validate_frequency_axis(frequencies_hz: ArrayLike) -> NDArray[np.float64]:
    f = np.asarray(frequencies_hz, dtype=np.float64)
    if f.ndim != 1 or len(f) < 2 or np.any(~np.isfinite(f)):
        raise ValueError("frequencies_hz must be a finite 1-D array with at least two bins")
    if f[0] < 0 or np.any(np.diff(f) <= 0):
        raise ValueError("frequencies_hz must be increasing and non-negative")
    return f


def _raw_cgc_magnitude(frequencies_hz: NDArray[np.float64], center_hz: float,
                       control_level_spl_db: float,
                       params: CGCParameters) -> NDArray[np.float64]:
    if not np.isfinite(center_hz) or center_hz <= 0:
        raise ValueError("center_hz must be finite and positive")
    if not np.isfinite(control_level_spl_db):
        raise ValueError("control level must be finite")
    if not (params.min_control_level_spl_db <= control_level_spl_db <= params.max_control_level_spl_db):
        raise ValueError("control level is outside the published 30-70 dB SPL fitting range")
    if params.order <= 0 or min(params.b1, params.b2) <= 0:
        raise ValueError("filter order and bandwidth parameters must be positive")

    fr1 = float(center_hz)
    erb1 = float(erb_hz(fr1))
    fp1 = fr1 + params.c1 * params.b1 * erb1 / params.order
    if fp1 <= 0:
        raise ValueError("center frequency is too low for this cGC parameterization (pGC peak <= 0 Hz)")

    fr_ratio = params.fr_ratio_intercept + params.fr_ratio_slope_per_db * control_level_spl_db
    fr2 = fr_ratio * fp1
    erb2 = float(erb_hz(fr2))

    theta1 = np.arctan((frequencies_hz - fr1) / (params.b1 * erb1))
    theta2 = np.arctan((frequencies_hz - fr2) / (params.b2 * erb2))
    # Normalized analytic gammatone magnitude multiplied by the two asymmetric factors.
    gammatone_mag = (1.0 + ((frequencies_hz - fr1) / (params.b1 * erb1)) ** 2) ** (-params.order / 2.0)
    passive_gc_mag = gammatone_mag * np.exp(params.c1 * theta1)
    return passive_gc_mag * np.exp(params.c2 * theta2)


def cgc_magnitude_response(frequencies_hz: ArrayLike, center_hz: float,
                           control_level_spl_db: float,
                           normalize_reference_level_spl_db: float = 70.0,
                           params: CGCParameters = DEFAULT_CGC_PARAMETERS) -> NDArray[np.float64]:
    """Return cGC magnitude relative to the peak at a reference SPL control level.

    The 70 dB SPL reference follows the normalization convention used for the
    published filter-shape comparisons. The control level is the pGC output
    level P_gcp, not an arbitrary PCM amplitude or a raw sound-file peak.
    """
    f = _validate_frequency_axis(frequencies_hz)
    if not (params.min_control_level_spl_db <= normalize_reference_level_spl_db <= params.max_control_level_spl_db):
        raise ValueError("normalization reference level must be within 30-70 dB SPL")
    raw = _raw_cgc_magnitude(f, center_hz, control_level_spl_db, params)
    reference = _raw_cgc_magnitude(f, center_hz, normalize_reference_level_spl_db, params)
    scale = float(np.max(reference))
    if not np.isfinite(scale) or scale <= np.finfo(float).tiny:
        raise FloatingPointError("unable to normalize cGC response")
    return raw / scale


def cgc_power_weights(frequencies_hz: ArrayLike, centers_hz: ArrayLike,
                      control_level_spl_db: float,
                      normalize_reference_level_spl_db: float = 70.0,
                      params: CGCParameters = DEFAULT_CGC_PARAMETERS) -> NDArray[np.float64]:
    """Return a bank of cGC power-transfer weights with shape (bands, bins)."""
    f = _validate_frequency_axis(frequencies_hz)
    centers = np.asarray(centers_hz, dtype=np.float64)
    if centers.ndim != 1 or len(centers) == 0:
        raise ValueError("centers_hz must be a non-empty 1-D array")
    rows = [cgc_magnitude_response(f, float(fc), control_level_spl_db,
                                  normalize_reference_level_spl_db, params) ** 2
            for fc in centers]
    return np.vstack(rows)
