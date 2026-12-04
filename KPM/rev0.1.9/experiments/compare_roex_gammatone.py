#!/usr/bin/env python3
"""Compare Roex(p) and sampled Gammatone spectral weighting on a common grid."""
from __future__ import annotations
import csv
from pathlib import Path
import sys
import numpy as np
from scipy import signal
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kpm import erb_centers, gammatone_fir
from kpm.roex import roex_weights

OUT = Path(__file__).with_name("roex_gammatone_comparison.csv")


def main():
    rows = []
    summary = []
    for fs in (44100, 48000):
        centers = erb_centers(fs)
        freqs = np.linspace(0, fs/2, 262145)
        roex = roex_weights(freqs, centers)
        for i, fc in enumerate(centers):
            taps = gammatone_fir(fs, float(fc))
            _, h = signal.freqz(taps, worN=2*np.pi*freqs/fs)
            gt_power = np.abs(h)**2
            rx_power = roex[i]  # Roex(p) is a power-transfer weighting function
            # Compare normalized power responses; each has unity at nominal fc.
            gt_power /= max(np.max(gt_power), 1e-300)
            rx_power /= max(np.max(rx_power), 1e-300)
            gt_db = 10*np.log10(np.maximum(gt_power, 1e-12))
            rx_db = 10*np.log10(np.maximum(rx_power, 1e-12))
            # Use a local +/- 2 ERB window to avoid distant skirts dominating.
            mask = np.abs(freqs-fc) <= 2*float(24.7*(1+0.00437*fc))
            corr = float(np.corrcoef(gt_db[mask], rx_db[mask])[0, 1])
            # -3.0103 dB power width. Roex(p) is power weighting, not amplitude.
            gt_ids = np.flatnonzero(gt_power >= 0.5)
            rx_ids = np.flatnonzero(rx_power >= 0.5)
            gt_width = float(freqs[gt_ids[-1]] - freqs[gt_ids[0]])
            rx_width = float(freqs[rx_ids[-1]] - freqs[rx_ids[0]])
            erb_param = 1.019 * float(24.7 * (1.0 + 0.00437 * fc))
            gt_width_ratio = gt_width / erb_param
            rx_width_ratio = rx_width / erb_param
            gt_idx = int(np.argmax(gt_power))
            rx_idx = int(np.argmax(rx_power))
            gt_peak = float(freqs[gt_idx])
            rx_peak = float(freqs[rx_idx])
            rows.append({"sample_rate":fs,"center_hz":fc,"gammatone_peak_hz":gt_peak,
                         "roex_peak_hz":rx_peak,"local_db_shape_correlation":corr,
                         "gammatone_minus3db_width_ratio":gt_width_ratio,
                         "roex_minus3db_width_ratio":rx_width_ratio,
                         "gammatone_taps":len(taps)})
            summary.append((fs, fc, corr, gt_peak, rx_peak))
    with OUT.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader(); writer.writerows(rows)
    print(f"wrote {OUT} ({len(rows)} bands)")
    for fs in (44100, 48000):
        vals = [r[2] for r in summary if r[0] == fs]
        print(f"{fs} Hz: local dB-shape correlation median={np.median(vals):.5f}, "
              f"min={np.min(vals):.5f}, max={np.max(vals):.5f}")
        worst = min((r for r in summary if r[0] == fs), key=lambda r:r[2])
        fsrows = [r for r in rows if r["sample_rate"] == fs]
        gtwr = [r["gammatone_minus3db_width_ratio"] for r in fsrows]
        rxwr = [r["roex_minus3db_width_ratio"] for r in fsrows]
        print(f"  -3 dB width ratio median: Gammatone={np.median(gtwr):.5f}, Roex={np.median(rxwr):.5f}")
        print(f"  lowest-correlation band: fc={worst[1]:.2f} Hz, r={worst[2]:.5f}, "
              f"Gammatone peak={worst[3]:.2f} Hz, Roex peak={worst[4]:.2f} Hz")

if __name__ == "__main__": main()
