#!/usr/bin/env python3
"""Compare Roex(p) and sampled-Gammatone excitation patterns on synthetic stimuli."""
from __future__ import annotations
import csv
from pathlib import Path
import sys
import numpy as np
from scipy import signal

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from kpm import erb_centers, gammatone_fir
from kpm.roex import roex_weights

OUT = Path(__file__).with_name("excitation_pattern_comparison.csv")
FS = 48000
DURATION = 2.0
N = int(FS * DURATION)
NFFT = 65536


def stimuli() -> dict[str, np.ndarray]:
    t = np.arange(N, dtype=np.float64) / FS
    rng = np.random.default_rng(720261201)
    white = rng.normal(0.0, 1.0, N)
    # Frequency-domain 1/sqrt(f) shaping, with DC suppressed.
    freqs = np.fft.rfftfreq(N, 1 / FS)
    noise_spec = np.fft.rfft(rng.normal(0.0, 1.0, N))
    pink_spec = noise_spec / np.sqrt(np.maximum(freqs, 20.0))
    pink = np.fft.irfft(pink_spec, n=N)
    pink /= max(np.std(pink), 1e-15)
    band_noise = signal.sosfilt(signal.butter(4, [500, 5000], btype="bandpass", fs=FS, output="sos"), white)
    band_noise /= max(np.std(band_noise), 1e-15)
    harmonic = np.zeros(N)
    for k in range(1, 35):
        f = 110.0 * k
        if f >= FS / 2:
            break
        harmonic += np.sin(2 * np.pi * f * t) / k
    harmonic /= max(np.std(harmonic), 1e-15)
    dual = np.sin(2*np.pi*440*t) + 0.6*np.sin(2*np.pi*1500*t)
    # Short broadband bursts separated in time, useful as a transient-like spectrum.
    burst = np.zeros(N)
    click = rng.normal(0.0, 1.0, 512) * np.hanning(512)
    for start in (int(0.25*FS), int(0.75*FS), int(1.25*FS), int(1.75*FS)):
        burst[start:start+len(click)] += click
    return {
        "tone_250Hz": np.sin(2*np.pi*250*t),
        "tone_1kHz": np.sin(2*np.pi*1000*t),
        "tone_4kHz": np.sin(2*np.pi*4000*t),
        "tone_12kHz": np.sin(2*np.pi*12000*t),
        "dual_tone_440_1500Hz": dual,
        "harmonic_110Hz": harmonic,
        "white_noise": white,
        "pink_noise": pink,
        "band_noise_500_5000Hz": band_noise,
        "sparse_bursts": burst,
    }


def excitation(psd: np.ndarray, freqs: np.ndarray, roex: np.ndarray,
                gammatone: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    # Linear PSD integration: these are excitation proxies, not SPL loudness.
    r = np.trapezoid(roex * psd[None, :], x=freqs, axis=1)
    g = np.trapezoid(gammatone * psd[None, :], x=freqs, axis=1)
    return r, g


def summarize(name: str, r: np.ndarray, g: np.ndarray) -> dict[str, float | str | int]:
    floor_r = max(float(np.max(r)) * 1e-12, 1e-300)
    floor_g = max(float(np.max(g)) * 1e-12, 1e-300)
    r_db = 10*np.log10(np.maximum(r, floor_r))
    g_db = 10*np.log10(np.maximum(g, floor_g))
    # Compare active bands separately so numerical tails near zero do not dominate.
    active = (r_db >= np.max(r_db) - 40.0) | (g_db >= np.max(g_db) - 40.0)
    centered_r = r_db[active] - np.mean(r_db[active])
    centered_g = g_db[active] - np.mean(g_db[active])
    corr_active = float(np.corrcoef(centered_r, centered_g)[0, 1]) if np.count_nonzero(active) > 1 else float("nan")
    diff_active = r_db[active] - g_db[active]
    # Shape comparison in linear energy is less sensitive to arbitrary dB floors.
    rn = r / max(float(np.sum(r)), 1e-300)
    gn = g / max(float(np.sum(g)), 1e-300)
    total_variation_pct = float(50.0 * np.sum(np.abs(rn - gn)))
    cosine = float(np.dot(rn, gn) / max(np.linalg.norm(rn) * np.linalg.norm(gn), 1e-300))
    return {
        "stimulus": name,
        "active_band_count_40db": int(np.count_nonzero(active)),
        "active_band_db_profile_correlation": corr_active,
        "active_band_mean_abs_level_difference_db": float(np.mean(np.abs(diff_active))),
        "active_band_max_abs_level_difference_db": float(np.max(np.abs(diff_active))),
        "normalized_pattern_total_variation_pct": total_variation_pct,
        "normalized_pattern_cosine_similarity": cosine,
        "roex_total_excitation": float(np.sum(r)),
        "gammatone_total_excitation": float(np.sum(g)),
        "total_excitation_ratio_roex_to_gammatone": float(np.sum(r) / max(np.sum(g), 1e-300)),
    }


def main() -> None:
    centers = erb_centers(FS)
    freqs = np.fft.rfftfreq(NFFT, 1 / FS)
    roex_bank = roex_weights(freqs, centers)
    gt_bank = np.empty_like(roex_bank)
    tap_counts = []
    for i, fc in enumerate(centers):
        h = gammatone_fir(FS, float(fc))
        tap_counts.append(len(h))
        gt_bank[i] = np.abs(np.fft.rfft(h, n=NFFT))**2
        gt_bank[i] /= max(float(np.max(gt_bank[i])), 1e-300)

    rows = []
    for name, x in stimuli().items():
        _, psd = signal.welch(x, fs=FS, window="hann", nperseg=32768,
                              noverlap=16384, nfft=NFFT, detrend="constant",
                              return_onesided=True, scaling="density")
        r, g = excitation(psd, freqs, roex_bank, gt_bank)
        rows.append(summarize(name, r, g))

    with OUT.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    print(f"sample_rate={FS} duration={DURATION}s bands={len(centers)} nfft={NFFT}")
    print(f"gammatone_taps_min={min(tap_counts)} max={max(tap_counts)}")
    print("stimulus,active_bands,corr_active,MAE_active_dB,total_variation_pct,cosine,total_ratio")
    for row in rows:
        print(f"{row['stimulus']},{row['active_band_count_40db']},"
              f"{row['active_band_db_profile_correlation']:.6f},"
              f"{row['active_band_mean_abs_level_difference_db']:.3f},"
              f"{row['normalized_pattern_total_variation_pct']:.3f},"
              f"{row['normalized_pattern_cosine_similarity']:.6f},"
              f"{row['total_excitation_ratio_roex_to_gammatone']:.5f}")
    print(f"wrote={OUT}")

if __name__ == "__main__":
    main()
