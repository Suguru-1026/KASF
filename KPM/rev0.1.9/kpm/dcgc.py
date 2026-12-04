"""Experimental dynamic compressive gammachirp (dcGC) single-channel path.

This is a research implementation of the level-control architecture described
by Irino & Patterson (2006), not a validated reproduction of their reference
software. The pGC path is implemented as a sampled, truncated real-valued FIR
from the published gammachirp impulse-response equation; the asymmetric
compensation filter is the published four-section time-varying IIR cascade.

Input units are linear pressure-amplitude ratios relative to 20 micropascals:
1.0 corresponds to 0 dB SPL. Uncalibrated PCM/dBFS must not be passed here.
The control path uses the published 30--70 dB SPL parameter fitting interval
as an explicit clamp and reports unclamped and effective levels separately.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy import signal

FloatArray = NDArray[np.float64]


@dataclass(frozen=True)
class DCGCParameters:
    order: int = 4
    b1: float = 1.81
    c1: float = -2.96
    b2: float = 2.17
    c2: float = 2.20
    fratio_intercept: float = 0.466
    fratio_slope_per_db: float = 0.0109
    r_el: float = 1.5
    fratio_level_path: float = 1.08
    tau_level_ms: float = 0.5
    w_level: float = 0.5
    v1_level: float = 1.5
    v2_level: float = 0.5
    reference_level_db: float = 50.0
    min_control_level_db: float = 30.0
    max_control_level_db: float = 70.0
    tail_db: float = 90.0
    compensation_sections: int = 4


DEFAULT_DCGC_PARAMETERS = DCGCParameters()


def _validate_parameters(params: DCGCParameters) -> None:
    """Reject invalid dcGC parameter sets before any state is allocated."""
    if not isinstance(params, DCGCParameters):
        raise TypeError("params must be a DCGCParameters instance")
    integer_fields = ("order", "compensation_sections")
    for name in integer_fields:
        value = getattr(params, name)
        if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
            raise ValueError(f"{name} must be an integer")
    if params.order < 2 or params.compensation_sections < 1:
        raise ValueError("order must be >= 2 and compensation_sections must be >= 1")

    numeric_fields = tuple(
        name for name in DCGCParameters.__dataclass_fields__
        if name not in integer_fields
    )
    for name in numeric_fields:
        value = float(getattr(params, name))
        if not np.isfinite(value):
            raise ValueError(f"{name} must be finite")

    positive_fields = (
        "b1", "b2", "fratio_level_path", "tau_level_ms",
        "v1_level", "v2_level", "tail_db",
    )
    for name in positive_fields:
        if getattr(params, name) <= 0:
            raise ValueError(f"{name} must be positive")
    if not (0.0 <= params.w_level <= 1.0):
        raise ValueError("w_level must lie in [0, 1]")
    if params.r_el < 0:
        raise ValueError("r_el must be non-negative")
    if params.fratio_intercept <= 0:
        raise ValueError("fratio_intercept must be positive")
    if params.reference_level_db < 0:
        raise ValueError("reference_level_db must be non-negative")
    if params.min_control_level_db > params.max_control_level_db:
        raise ValueError("min_control_level_db must not exceed max_control_level_db")
    if params.tail_db <= 20:
        raise ValueError("tail_db must exceed 20 dB")


def erb_rate_hz(frequency_hz: float | FloatArray) -> float | FloatArray:
    f = np.asarray(frequency_hz, dtype=np.float64)
    if np.any(~np.isfinite(f)) or np.any(f < 0):
        raise ValueError("frequency must be finite and non-negative")
    result = 21.4 * np.log10(1.0 + 0.00437 * f)
    return float(result) if result.ndim == 0 else result


def erb_rate_inverse(rate: float | FloatArray) -> float | FloatArray:
    e = np.asarray(rate, dtype=np.float64)
    if np.any(~np.isfinite(e)):
        raise ValueError("ERB rate must be finite")
    result = (10.0 ** (e / 21.4) - 1.0) / 0.00437
    return float(result) if result.ndim == 0 else result


def pgc_peak_from_asymptotic(asymptotic_hz: float,
                             params: DCGCParameters = DEFAULT_DCGC_PARAMETERS) -> float:
    if not np.isfinite(asymptotic_hz) or asymptotic_hz <= 0:
        raise ValueError("asymptotic_hz must be finite and positive")
    erb = 24.7 * (1.0 + 0.00437 * asymptotic_hz)
    return float(asymptotic_hz + params.c1 * params.b1 * erb / params.order)


def _asymptotic_from_pgc_peak(peak_hz: float, sample_rate: int,
                              params: DCGCParameters) -> float:
    if not (0 < peak_hz < sample_rate / 2):
        raise ValueError("pGC peak must lie below Nyquist")
    lo = peak_hz
    hi = min(sample_rate / 2 - 1e-6, max(peak_hz * 2.0, peak_hz + 100.0))
    f = lambda fr: pgc_peak_from_asymptotic(fr, params) - peak_hz
    if f(lo) > 0 or f(hi) < 0:
        raise ValueError("unable to place the level-estimation pGC peak")
    for _ in range(80):
        mid = (lo + hi) * 0.5
        if f(mid) < 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) * 0.5


def passive_gammachirp_fir(sample_rate: int, asymptotic_hz: float,
                           params: DCGCParameters = DEFAULT_DCGC_PARAMETERS) -> tuple[FloatArray, float]:
    """Sample the real part of the published pGC impulse response.

    Returns (taps, peak_frequency_hz). Taps are normalized to unit magnitude
    at the predicted pGC peak. The finite tail and real-part implementation are
    explicit approximations for this research prototype.
    """
    if sample_rate <= 0 or not (0 < asymptotic_hz < sample_rate / 2):
        raise ValueError("invalid sample rate or asymptotic frequency")
    _validate_parameters(params)
    peak_hz = pgc_peak_from_asymptotic(asymptotic_hz, params)
    if not (0 < peak_hz < sample_rate / 2):
        raise ValueError("derived pGC peak is outside (0, Nyquist)")

    erb = 24.7 * (1.0 + 0.00437 * asymptotic_hz)
    decay = 2.0 * math.pi * params.b1 * erb / sample_rate
    n_peak = (params.order - 1) / decay
    n_tail = -math.log(10.0 ** (-params.tail_db / 20.0)) / decay
    n_max = int(math.ceil(n_peak + n_tail + 10))
    n = np.arange(1, n_max + 1, dtype=np.float64)
    t = n / float(sample_rate)
    h = (t ** (params.order - 1)) * np.exp(-decay * n)
    h *= np.cos(2.0 * math.pi * asymptotic_hz * t + params.c1 * np.log(t))
    _, response = signal.freqz(h, worN=np.asarray([2.0 * math.pi * peak_hz / sample_rate]))
    gain = abs(response[0])
    if not np.isfinite(gain) or gain <= np.finfo(float).tiny:
        raise FloatingPointError("unable to normalize pGC FIR")
    return np.asarray(h / gain, dtype=np.float64), float(peak_hz)


def asymmetric_compensation_sos(sample_rate: int, center_hz: float, b: float,
                                c: float, sections: int = 4) -> FloatArray:
    """Build the published asymmetric-compensation cascade (Eq. 11--16)."""
    if sample_rate <= 0 or not np.isfinite(center_hz) or not (0 < center_hz < sample_rate / 2):
        raise ValueError("center_hz must be finite and lie below Nyquist")
    if (not np.isfinite(b) or b <= 0 or isinstance(sections, bool)
            or not isinstance(sections, (int, np.integer)) or sections < 1
            or not np.isfinite(c)):
        raise ValueError("invalid asymmetric-compensation parameters")
    p0, p4 = 2.0, 1.0724
    p1 = 1.7818 * (1.0 - 0.0791 * b) * (1.0 - 0.1655 * abs(c))
    p2 = 0.5689 * (1.0 - 0.1620 * b) * (1.0 - 0.0857 * abs(c))
    if p1 <= 0 or p2 <= 0:
        raise ValueError("compensation parameters produce non-positive p1/p2")
    erb = 24.7 * (1.0 + 0.00437 * center_hz)
    sos = np.empty((sections, 6), dtype=np.float64)
    for idx in range(sections):
        factor = idx
        radius = math.exp(-p1 * (p0 / p4) ** factor *
                          2.0 * math.pi * b * erb / sample_rate)
        delta_fr = ((p0 * p4) ** factor) * p2 * c * b * erb
        upper = center_hz + delta_fr
        lower = center_hz - delta_fr
        phi = 2.0 * math.pi * upper / sample_rate if upper >= 0 else 0.0
        varphi = 2.0 * math.pi * lower / sample_rate if lower >= 0 else 0.0
        radius2 = radius * radius
        # (1 - r*e^(+j varphi)z^-1)(1-r*e^(-j varphi)z^-1)
        # ---------------------------------------------------------------
        # (1 - r*e^(+j phi)z^-1)(1-r*e^(-j phi)z^-1)
        sos[idx] = (1.0, -2.0 * radius * math.cos(varphi), radius2,
                    1.0, -2.0 * radius * math.cos(phi), radius2)
    return sos


class DCGCChannel:
    """Stateful, mono dcGC research prototype; process chunks continuously."""

    def __init__(self, sample_rate: int, asymptotic_hz: float,
                 params: DCGCParameters = DEFAULT_DCGC_PARAMETERS):
        if isinstance(sample_rate, bool) or not isinstance(sample_rate, (int, np.integer)) or sample_rate <= 0:
            raise ValueError("sample_rate must be a positive integer")
        if not np.isfinite(asymptotic_hz) or not (0 < float(asymptotic_hz) < sample_rate / 2):
            raise ValueError("asymptotic_hz must be finite and below Nyquist")
        _validate_parameters(params)
        self.sample_rate = int(sample_rate)
        self.asymptotic_hz = float(asymptotic_hz)
        self.params = params
        self.main_pgc_taps, self.main_peak_hz = passive_gammachirp_fir(
            self.sample_rate, self.asymptotic_hz, params)

        level_peak = float(erb_rate_inverse(float(erb_rate_hz(self.main_peak_hz)) + params.r_el))
        self.level_asymptotic_hz = _asymptotic_from_pgc_peak(level_peak, self.sample_rate, params)
        self.level_pgc_taps, self.level_peak_hz = passive_gammachirp_fir(
            self.sample_rate, self.level_asymptotic_hz, params)
        self.level_hpaf_center_hz = params.fratio_level_path * self.level_peak_hz
        self.level_hpaf_sos = asymmetric_compensation_sos(
            self.sample_rate, self.level_hpaf_center_hz, params.b2,
            params.c2, params.compensation_sections)

        # Equation (9) includes a_c. Set it so the discrete main-path cascade
        # has unit peak gain at the 70 dB SPL reference level, then apply the
        # same path normalization to the level-estimation pGC channels.
        ref_ratio = params.fratio_intercept + params.fratio_slope_per_db * params.max_control_level_db
        ref_center = ref_ratio * self.main_peak_hz
        ref_sos = asymmetric_compensation_sos(
            self.sample_rate, ref_center, params.b2, params.c2,
            params.compensation_sections)
        grid = np.linspace(0.0, np.pi, 16385, endpoint=True)
        _, main_response = signal.freqz(self.main_pgc_taps, worN=grid)
        _, ref_compensation = signal.sosfreqz(ref_sos, worN=grid)
        ref_peak_gain = float(np.max(np.abs(main_response * ref_compensation)))
        if not np.isfinite(ref_peak_gain) or ref_peak_gain <= np.finfo(float).tiny:
            raise FloatingPointError("unable to normalize the dcGC main-path gain")
        self.amplitude_scale = 1.0 / ref_peak_gain
        # a_c belongs to the signal-path cGC cascade. Keep the level-estimation
        # path in the calibrated pressure-amplitude domain used by Eq. (20).
        self.main_pgc_taps *= self.amplitude_scale

        self.main_zi = np.zeros(len(self.main_pgc_taps) - 1, dtype=np.float64)
        self.level_zi = np.zeros(len(self.level_pgc_taps) - 1, dtype=np.float64)
        self.level_hpaf_zi = np.zeros((params.compensation_sections, 2), dtype=np.float64)
        # Direct-form-I histories remain meaningful as coefficients vary.
        self.x1 = np.zeros(params.compensation_sections, dtype=np.float64)
        self.x2 = np.zeros(params.compensation_sections, dtype=np.float64)
        self.y1 = np.zeros(params.compensation_sections, dtype=np.float64)
        self.y2 = np.zeros(params.compensation_sections, dtype=np.float64)
        self.level_s1 = 0.0
        self.level_s2 = 0.0
        self.level_decay = math.exp(-math.log(2.0) / (params.tau_level_ms * 1e-3 * sample_rate))
        self.a_reference = 10.0 ** (params.reference_level_db / 20.0)
        self.reset_count = 0

    def reset(self) -> None:
        self.main_zi.fill(0.0)
        self.level_zi.fill(0.0)
        self.level_hpaf_zi.fill(0.0)
        self.x1.fill(0.0); self.x2.fill(0.0)
        self.y1.fill(0.0); self.y2.fill(0.0)
        self.level_s1 = 0.0
        self.level_s2 = 0.0
        self.reset_count += 1

    def _dynamic_hpaf_sample(self, sample: float, center_hz: float) -> float:
        sos = asymmetric_compensation_sos(
            self.sample_rate, center_hz, self.params.b2,
            self.params.c2, self.params.compensation_sections)
        value = sample
        for i in range(self.params.compensation_sections):
            b0, b1, b2, _, a1, a2 = sos[i]
            out = b0 * value + b1 * self.x1[i] + b2 * self.x2[i] - a1 * self.y1[i] - a2 * self.y2[i]
            self.x2[i] = self.x1[i]
            self.x1[i] = value
            self.y2[i] = self.y1[i]
            self.y1[i] = out
            value = out
        return value

    def process(self, samples: ArrayLike) -> dict[str, FloatArray]:
        x = np.asarray(samples, dtype=np.float64)
        if x.ndim != 1 or np.any(~np.isfinite(x)):
            raise ValueError("dcGC input must be a finite mono vector")
        main_pgc, self.main_zi = signal.lfilter(self.main_pgc_taps, [1.0], x, zi=self.main_zi)
        level_pgc, self.level_zi = signal.lfilter(self.level_pgc_taps, [1.0], x, zi=self.level_zi)
        level_hpaf, self.level_hpaf_zi = signal.sosfilt(
            self.level_hpaf_sos, level_pgc, zi=self.level_hpaf_zi)

        n = len(x)
        out = np.empty(n, dtype=np.float64)
        pc_raw = np.empty(n, dtype=np.float64)
        pc_used = np.empty(n, dtype=np.float64)
        fratio = np.empty(n, dtype=np.float64)
        s1_track = np.empty(n, dtype=np.float64)
        s2_track = np.empty(n, dtype=np.float64)
        clipped = np.zeros(n, dtype=np.bool_)
        p = self.params
        # 1e-15 gives a finite diagnostic floor (-300 dB), while the model's
        # fitted control coefficients are explicitly clamped to 30--70 dB.
        floor = 1e-15
        for i in range(n):
            self.level_s1 = max(self.level_s1 * self.level_decay, max(float(level_pgc[i]), 0.0))
            self.level_s2 = max(self.level_s2 * self.level_decay, max(float(level_hpaf[i]), 0.0))
            mix = (p.w_level * self.a_reference * (self.level_s1 / self.a_reference) ** p.v1_level
                   + (1.0 - p.w_level) * self.a_reference *
                   (self.level_s2 / self.a_reference) ** p.v2_level)
            raw = 20.0 * math.log10(max(mix, floor))
            used = min(p.max_control_level_db, max(p.min_control_level_db, raw))
            clipped[i] = used != raw
            ratio = p.fratio_intercept + p.fratio_slope_per_db * used
            center = ratio * self.main_peak_hz
            if not (0 < center < self.sample_rate / 2):
                raise ValueError("dynamic HP-AF center moved outside the supported Nyquist range")
            out[i] = self._dynamic_hpaf_sample(float(main_pgc[i]), center)
            pc_raw[i] = raw
            pc_used[i] = used
            fratio[i] = ratio
            s1_track[i] = self.level_s1
            s2_track[i] = self.level_s2

        return {
            "output": out,
            "control_level_raw_db_spl": pc_raw,
            "control_level_used_db_spl": pc_used,
            "frequency_ratio": fratio,
            "level_path_pgc_envelope": s1_track,
            "level_path_hpaf_envelope": s2_track,
            "control_level_clipped": clipped,
        }
