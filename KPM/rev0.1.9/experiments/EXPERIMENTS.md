# KPM FIR Gammatone validation — Rev.0.1.0 research note

Status: measured in the Linux development environment; exploratory, not a standards-conformance claim.

## Method

- Sample rates: 44.1 kHz and 48 kHz.
- Filter centers: all 41 centers returned by `erb_centers()` for each rate (20 Hz–20 kHz).
- Filter: sampled real fourth-order Gammatone impulse response, `b = 1.019 * ERB(fc)`, 90 dB tail truncation, normalized at the requested center.
- Frequency response: `scipy.signal.freqz`, 524,288 points.
- Bandwidth: measured between the two -3.0103 dB crossings. If the lower crossing is below 0 Hz, it is marked clipped at DC rather than extrapolated.
- Group delay: `scipy.signal.group_delay` evaluated at the requested center.
- Throughput: five complete 41-filter passes over 250 ms of mono 48 kHz noise; median wall time reported. This is a microbenchmark, not a real-time guarantee.

Run from the project root:

```bash
PYTHONPATH=. python3 experiments/validate_gammatone_fir.py
```

Detailed per-band measurements are written to `gammatone_fir_validation.csv`.

## Results

| Metric | 44.1 kHz | 48 kHz |
|---|---:|---:|
| ERB centers | 41 | 41 |
| Median absolute peak-frequency error | 0.0007% | 0.0011% |
| Maximum absolute peak-frequency error | 77.52 Hz | 10.91 Hz |
| Maximum relative peak-frequency error | 3.2688% | 3.1830% |
| Median measured -3 dB width / `1.019*ERB` | 0.8706 | 0.8706 |
| Measured ratio range | 0.8695–1.1748 | 0.8694–1.1748 |
| Median group delay | 2.5755 ms | 2.5754 ms |
| Maximum group delay | 25.2751 ms | 25.2749 ms |
| Tap count range | 54–3438 | 57–3741 |

For an ideal fourth-order Gammatone response, the theoretical full -3 dB width relative to the bandwidth parameter is:

`2 * sqrt(2**(1/4) - 1) = 0.8699589`.

The measured median (0.8706) is close to this theoretical shape. The 20 Hz band is a known boundary exception: its response is already within 3 dB at DC, so the lower -3 dB crossing does not exist on the non-negative frequency axis. The one-sided width is consequently larger than the ideal full-width ratio. This is recorded as a low-frequency boundary characteristic, not hidden by extrapolation.

The 44.1 kHz 20 kHz band has a larger peak shift (about +77.5 Hz) than the 48 kHz case (about +10.9 Hz). The real-valued cosine impulse response has a mirrored spectral lobe; its interaction becomes more noticeable as the band approaches Nyquist. This needs a separate high-frequency-edge investigation before fixing the filterbank edge policy.

## Throughput sample

One 41-band, mono, 48 kHz bank pass over 250 ms took a median of 0.1130 s in this run (0.452 times the input duration). That is faster than real time in this one-channel microbenchmark. It does not include stereo, envelope extraction, masking, other KPM axes, or MRA integration; it is not a performance guarantee.

## Engineering conclusions

1. Keep FIR as the current research candidate and the SciPy IIR implementation as a comparison backend.
2. Preserve per-band filter delay metadata; the low-frequency delay is substantial (about 25.3 ms at 20 Hz).
3. Do not treat the -3 dB width as numerically equal to ERB. The fourth-order shape predicts approximately 0.86996 times the bandwidth parameter.
4. Do not claim the 20 Hz and upper-edge bands are fully validated. Their boundary behavior needs dedicated study.
5. These results validate numerical behavior only; they do not establish perceptual accuracy or ISO/ITU conformity.

## Roex(p) vs Gammatone spectral-shape comparison

A symmetric Roex(p) power-weighting prototype was added in `kpm/roex.py`:

`W(g) = (1 + p*g) * exp(-p*g)`, `g = abs(f-fc)/fc`, `p = 4*fc/ERB(fc)`.

Roex weights are treated as **power-transfer weights** and multiply a linear
power spectral density directly. They are not squared as if they were amplitude
responses. The experiment compares normalized Gammatone `|H|^2` and Roex power
weights on a common 0-to-Nyquist grid, using a local +/-2 ERB window for dB-shape
correlation. This is a filter-shape comparison, not a complete comparison of
temporal auditory responses or perceived quality.

Results (82 bands total across 44.1 and 48 kHz):

| Sample rate | Median local dB-shape correlation | Gammatone -3 dB width / b | Roex -3 dB width / b |
|---|---:|---:|---:|
| 44.1 kHz | 0.99929 | 0.86999 | 0.82322 |
| 48 kHz | 0.99929 | 0.87003 | 0.82326 |

The high local correlation indicates similar broad spectral shapes under this
comparison, but the median -3 dB widths differ by about 5.4% relative to the
Gammatone width. The Roex filter is therefore not a drop-in numerical substitute
for the current Gammatone prototype. Edge bands and psychoacoustic validity need
separate evaluation. Detailed results are in `roex_gammatone_comparison.csv`.

## C++ vs SciPy FIR-bank microbenchmark

A standalone C++ direct-FIR prototype and reproducible driver are in:

- `cpp/benchmark_fir_bank.cpp`
- `experiments/benchmark_cpp_vs_scipy.py`

Linux test conditions: 48 kHz, 250 ms mono input, 41 ERB centers, 35,896 total
FIR taps, 9 timed runs after warm-up, median wall time. Both implementations
process the same analytic test signal and the same FIR design equations. The
C++ implementation stores the filtered output before reducing it, matching the
main allocation/work shape of SciPy's `lfilter` more closely.

Across three separate invocations (each value below is the median of the
invocation-level medians; same source with an OpenMP SIMD reduction and no
global `-ffast-math`):

| Backend | Median time | Relative to SciPy |
|---|---:|---:|
| Python + SciPy `lfilter` | 57.68 ms | 1.00x |
| C++ `-O3 -march=native -fopenmp`, single thread | 61.54 ms | 0.94x (slower) |
| C++ `-O3 -march=native -fopenmp`, 3 threads | 45.53 ms | 1.27x faster |

Across the three invocations, Python medians ranged 57.08–58.54 ms and the
three-thread C++ medians ranged 45.32–47.12 ms. The C++ benchmark checksum
matched the Python result to the displayed precision. This is not a sample-by-sample numerical-equivalence test. The
OpenMP SIMD reduction permits a different floating-point summation order, so
sample-level error bounds and long-run stability still need testing. A separate
scalar-loop build with global `-ffast-math` was faster in this microbenchmark,
but is not selected as the baseline because it relaxes additional IEEE floating-
point assumptions. The SIMD+OpenMP result demonstrates useful acceleration
without enabling global fast-math flags.

Conclusion: C++ is a credible acceleration path, especially with band-level
parallelism, but this single microbenchmark does not justify a full rewrite.
The next engineering step is a correctness-tested native backend and broader
benchmarks (longer audio, stereo, many chunks, multiple sample rates, and
end-to-end envelope extraction). Python/SciPy remains the reference path.

## Rev.0.1.2 — C++/FFTW, excitation profiles, and static cGC

### C++ direct FIR versus SciPy

The C++ direct-convolution program and SciPy `lfilter` used the same Python-generated double-precision tap arrays and the same two-channel input. For a 4096-sample stereo random input across 41 bands, maximum absolute output difference was `1.110223e-16`, relative RMSE `2.863565e-16`, and error SNR `310.862 dB`.

The larger 2-second stereo timing exposed that the straightforward sample-domain C++ loop was not competitive: one measured median was 3.120 s (one thread) and 2.558 s (three threads), versus 0.955 s for SciPy. This supersedes the earlier short mono-only benchmark as the more representative result.

### FFTW full-signal convolution

A separate C++ backend uses FFTW real-to-complex transforms. Filter spectra are precomputed; each input channel is transformed once; the spectra are multiplied per band/channel; inverse transforms produce the linear convolution. The FFT length is the next power of two not smaller than `input_length + max_filter_length - 1`, so no circular wrap contaminates the retained output.

Numerical comparison against SciPy:

- 257 samples × 2 channels: max absolute error `8.326673e-17`, relative RMSE `2.326563e-16`.
- 4096 samples × 2 channels: max absolute error `1.110223e-16`, relative RMSE `3.780793e-16`.

For 2 seconds, 48 kHz, stereo, 41 filters (latest repeated run):

- SciPy median: `0.943564 s`.
- FFTW 1 thread: `0.052968 s` processing; `0.112470 s` filter setup; `0.165438 s` one-shot total.
- FFTW 3 threads: `0.046764 s` processing; `0.038684 s` filter setup; `0.085449 s` one-shot total.

The independent duration-scaling run showed setup variance, particularly for
three threads (the 2-second three-thread setup sample was `0.141190 s`). This
is why the code leaves thread count configurable and the performance claims
are tied to the exact benchmark run, not a universal multiplier.

A separate duration sweep tested 50 ms, 100 ms, 250 ms, 1 s, and 2 s. Results are stored in `cpp_fft_duration_scaling.csv`. One-shot (filter setup plus processing) times ranged from about 10 ms to 95 ms in the one-thread runs; three-thread setup was noisier and reached 186 ms in one 2-second sample. Timing is sensitive to setup and thread initialization; no fixed thread count is declared universally optimal.

The direct sample-domain C++ baseline was also remeasured on 250 ms stereo: Python/SciPy `0.127551 s`, C++ one thread `0.376898 s`, and C++ three threads `0.296361 s`. The C++ checksum differed from SciPy by `4.42e-8` in absolute sum (about `2.36e-12` relative), while the sample-level random-input test remained at near machine precision. This confirms the direct C++ kernel is retained only as a reference/benchmark, not the recommended accelerated backend.

This full-signal FFTW implementation is not suitable for arbitrarily long files yet: it stores all band/channel output samples and its FFT size depends on the entire input. A streaming overlap-save backend is required for production-scale use.

### Roex / Gammatone excitation-pattern comparison

Ten synthetic stimuli were evaluated at 48 kHz with 41 ERB centers. The PSDs were integrated against each filter's power-transfer weighting. To avoid near-zero numerical tails dominating the dB comparison, the dB correlation and absolute error were calculated on the union of bands within 40 dB of either model's respective peak. Normalized linear-pattern total variation and cosine similarity were also recorded.

Active-band correlation ranged from `0.988856` (110 Hz harmonic complex) to `0.999993` (500–5000 Hz band noise). This does not prove perceptual equivalence; it only shows that these two chosen frequency-domain weightings produce similar excitation profiles for this finite synthetic set.

### Static cGC prototype

The static frequency-domain response follows the published cGC decomposition into a passive gammachirp and a level-dependent high-pass asymmetric function. Published coefficients were used for the 30–70 dB SPL control-level sweep. Responses are normalized against the 70 dB SPL reference peak for each center frequency. The prototype is explicitly not a dynamic cGC filterbank and does not infer SPL from uncalibrated PCM.

At 48 kHz, 40 of 41 ERB centers were usable over the five control levels. The 20 Hz center was skipped because the published pGC peak-frequency relation gives a non-positive value under these parameters. This is a model-domain limitation, not an implementation crash.

Reference: T. Irino and R. D. Patterson, “A Dynamic Compressive Gammachirp Auditory Filterbank,” IEEE Transactions on Audio, Speech, and Language Processing, 14(6), 2222–2232 (2006), DOI: `10.1109/TASL.2006.874669`.


## Rev.0.1.3 — streaming overlap-save and dynamic cGC prototype

### C++/FFTW overlap-save FIR bank

`cpp/filter_bank_overlap_save.cpp` replaces the full-file FFT in the previous prototype with a blockwise shared-history overlap-save variant. The input is read from disk one block at a time. A common history of `max_filter_length - 1` samples is retained per channel so that a single forward transform per channel/block can be reused across all bands. The FFT length is the next power of two at least `block_size + 2*(max_filter_length - 1)`, which is sufficient for the full linear convolution of the history-plus-block input and the longest FIR. Only the samples at and after the common history boundary are retained.

The output array is not accumulated in RAM. With an output path, each band/channel/block is seek-written to its position in a band-major output file; with `-`, output writing is disabled and a checksum is accumulated. The memory footprint therefore does not grow with total input duration, although it still depends on filter count, FFT size, maximum filter length, channel count, and block size.

Numerical validation used Python-generated taps and identical stereo inputs. Four cases exercised a one-sample input, a block smaller than the FIR history, a partial final block, and an exact/near-exact boundary.

| Input samples | Block | Maximum absolute error | Relative RMSE |
|---:|---:|---:|---:|
| 1 | 64 | `1.3744e-19` | not meaningful (reference output is effectively zero) |
| 257 | 127 | `5.5511e-17` | `2.6541e-16` |
| 4096 | 1024 | `8.3267e-17` | `2.8371e-16` |
| 8193 | 4096 | `1.1102e-16` | `3.4752e-16` |

#### Block/thread benchmark

48 kHz, 8-second stereo input, 41 ERB Gammatone FIRs; three timed repetitions after setup. SciPy uses `lfilter` in chunks and retains only one result chunk at a time. C++ input is read in blocks from disk and its output is reduced to a checksum, so this is an algorithm/backend benchmark rather than an isolated language benchmark.

| Backend | Block | Threads | Median seconds | Speedup vs SciPy |
|---|---:|---:|---:|---:|
| Python/SciPy `lfilter` | 8192 | 1 | 3.7773 | 1.00x |
| C++/FFTW overlap-save | 4096 | 1 | 0.4560 | 8.28x |
| C++/FFTW overlap-save | 4096 | 3 | 0.5790 | 6.52x |
| C++/FFTW overlap-save | 8192 | 1 | 0.2351 | 16.07x |
| C++/FFTW overlap-save | 8192 | 3 | 0.3199 | 11.81x |
| C++/FFTW overlap-save | 16384 | 1 | 0.2722 | 13.88x |
| C++/FFTW overlap-save | 16384 | 3 | 0.2994 | 12.62x |

In this container, one FFTW thread was faster than three for every tested block size. The 8192-sample block was fastest among the tested choices. Do not hard-code this as a universal optimum; benchmark on the target CPU and workload. CSV: `overlap_save_benchmark.csv`.

#### Long-duration memory run

A separate 30-second, 48 kHz stereo, 41-band run processed 1,440,000 samples per channel using a block size of 8192, 176 blocks, and an FFT length of 16384. It completed in `0.900455 s`; `/usr/bin/time -v` reported maximum resident set size `10,496 KiB`. The input file was 23,040,000 bytes and the coefficient file 287,496 bytes. A fully materialized float64 output would contain 118,080,000 values (944,640,000 bytes), but the benchmark used output path `-`, so those outputs were not held in memory or written. A separate automated test exercises actual output file writing on smaller inputs. This is one Linux-container measurement, not a portable memory or speed guarantee.

### Dynamic compressive gammachirp (dcGC) prototype

A first single-band, mono, stateful dcGC path is implemented in `kpm/dcgc.py`. It follows the architecture and control equations in Irino & Patterson (2006): a passive gammachirp signal path, a level-estimation path whose pGC peak is shifted by `r_EL` ERB-rate, a fixed level-path HP asymmetric function, fast-attack/slow-decay estimators with `tau_L`, and a sample-updated main-path HP asymmetric compensation IIR cascade. The published four-section compensation filter equations are used for the time-varying HP-AF; the pGC is a sampled, finite, real-valued FIR approximation to the published complex impulse response, not the authors' reference digital implementation.

Parameters used from the 2006 paper's table: `r_EL=1.5`, `f_ratL=1.08`, `tau_L=0.5 ms`, `w_L=0.5`, `v1L=1.5`, `v2L=0.5`, `P_RL=50 dB`; the cGC shape coefficients are `n1=4`, `b1=1.81`, `c1=-2.96`, `b2=2.17`, `c2=2.20`, and `f_rat=0.466+0.0109*P_c`. The time-varying compensation filter is updated sample-by-sample. The level estimator uses the stated half-life in Equation (19) and the weighted power-law level calculation in Equation (20).

The input must be a calibrated linear pressure-amplitude ratio relative to 20 µPa (1.0 = 0 dB SPL); raw dBFS or unknown PCM calibration is not valid. The implementation clamps the effective control level to 30–70 dB SPL, the coefficient-fitting interval, and reports both raw and effective values. The main path's `a_c` normalization is computed from the discrete cascade to give unit peak magnitude at the 70 dB reference; the level-estimation path remains in calibrated pressure-amplitude units for the control-level calculation. This normalization placement is a documented prototype decision and still needs cross-checking against a reference implementation.

The discrete main-path frequency response was compared with the existing static cGC magnitude model over the region within 30 dB of the static peak:

| Control level | Median absolute error | 95th percentile | Maximum |
|---:|---:|---:|---:|
| 30 dB SPL | 1.004 dB | 1.387 dB | 1.450 dB |
| 40 dB SPL | 0.644 dB | 1.001 dB | 1.069 dB |
| 50 dB SPL | 0.452 dB | 0.751 dB | 0.788 dB |
| 60 dB SPL | 0.386 dB | 0.728 dB | 2.388 dB |
| 70 dB SPL | 0.179 dB | 1.742 dB | 5.494 dB |

The larger maximum differences occur in the response skirts; this table is a numerical consistency check, not proof of physiological validity.

#### Exploratory two-tone suppression test

Input: 1 kHz probe at 40 dB SPL, with a 400 Hz or 1400 Hz suppressor swept from 20 to 70 dB SPL. The probe-frequency output component was measured over the final 100 ms of a 180 ms signal. At a 70 dB suppressor level, the output probe component decreased by about 4.675 dB for the 400 Hz suppressor and 2.729 dB for the 1400 Hz suppressor, relative to the probe alone. The level sweep is stored in `dcgc_two_tone_suppression.csv`. This is a model-behavior check only; it is not a measured human suppression curve.

A single 1 kHz dcGC channel processed 1 second of audio in `0.643 s` in one Python run. This is not a full-bank real-time result; native implementation or substantial optimization may be needed for a many-channel model.

Reference: T. Irino and R. D. Patterson, “A Dynamic Compressive Gammachirp Auditory Filterbank,” *IEEE Transactions on Audio, Speech, and Language Processing*, 14(6), 2222–2232 (2006), DOI `10.1109/TASL.2006.874669`. Full paper: https://pmc.ncbi.nlm.nih.gov/articles/PMC2661063/.


### Rev.0.1.3 final hardening pass

The dcGC constructor now validates its parameter object before allocating filter
state: integer order/section counts, finite coefficients, positive time constants
and shape parameters, valid estimator weights, and an ordered control-level
interval are required. The asymmetric-compensation helper rejects non-finite
bandwidths and invalid section counts. A reset regression test verifies that
processing after `reset()` matches processing with a new instance. The expanded
Linux test suite now reports 47 passing tests.

The final 30-second overlap-save run measured `0.900455 s` and a maximum resident
set size of `10,496 KiB`. This supersedes the earlier preliminary timing of
`0.890536 s`; the RSS result is unchanged.


## Rev.0.1.5 — multi-stream C++ dcGC dynamic controller

### Implementation boundary

`kpm_dcgc_control_bank` accepts row-major arrays in `(stream, sample)` order. A stream represents one channel/band pair. Each stream has its own level-estimator states and four-section direct-form-I compensation histories; each also has its own main-path pGC peak frequency. The current API shares sample rate and the remaining dcGC control parameters across streams. OpenMP distributes streams, not samples, so no state is shared between worker threads. The old single-stream `kpm_dcgc_control` symbol remains as a compatibility wrapper.

The input arrays to this function are already filtered main-pGC, level-pGC, and fixed level-path HP-AF signals. Their upstream FIR/IIR filtering is still performed with Python/SciPy in the experiment. Consequently, the following timing numbers isolate the dynamic controller and time-varying asymmetric-compensation stage; they do not measure complete dcGC processing.

### Validation conditions

- Linux x86_64; GCC 14.2; C++17; OpenMP enabled.
- 48 kHz; two independent channels; 40 usable ERB centers from approximately 48.9205 Hz to 20 kHz; 80 total streams.
- 9,600 samples per stream (200 ms); independent deterministic broadband-noise inputs per channel at a nominal 45 dB SPL RMS pressure-amplitude ratio.
- The 20 Hz center from the nominal 41-center ERB set is excluded because `pgc_peak_from_asymptotic()` gives a non-positive pGC peak for the current dcGC shape parameters. No frequency value was silently clamped.
- Python reference uses the same sample-by-sample equations and rebuilds the asymmetric compensation SOS coefficients per sample. C++ precomputes level-independent constants and per-section ERB scales, while recalculating the center-dependent radius and trigonometric coefficients at each sample.
- pGC FIR inputs for this experiment are prepared by SciPy FFT convolution; the first/lowest-frequency stream is checked against direct causal `lfilter` with maximum error within `2e-13` absolute. The fixed level-path HP-AF is prepared by SciPy `sosfilt`. These upstream steps are not included in the measured dynamic-control timings.

### Numerical and state-continuity results

| Compared quantity | Maximum absolute error | Result |
|---|---:|---|
| Dynamic output | `1.6712e-11` | Pass (`rtol=1e-10`, `atol=5e-11`) |
| Raw control level | `1.4211e-14` dB | Pass |
| Used control level | `1.4211e-14` dB | Pass |
| Frequency ratio | `2.2204e-16` | Pass |
| Level-estimator state 1 track | `0` | Exact |
| Level-estimator state 2 track | `0` | Exact |
| Clipping flags | `0` | Exact |

The one-thread and two-thread C++ arrays were bit-identical. Splitting the 9,600 samples into 997-sample chunks (with a shorter final chunk) and carrying all per-stream states reproduced the one-call result within `rtol=1e-12`, `atol=1e-10`. This checks controller/filter state isolation and continuation, not the upstream FIR state.

### Dynamic-control timing

The C++ values are medians of seven calls, including per-call output allocation. The Python reference value is one timed run, so the ratio is an exploratory comparison rather than a statistically controlled benchmark. The C++ timing includes output allocation on each call.

| Backend | Threads | Time | Relative to Python reference |
|---|---:|---:|---:|
| Python reference controller | 1 | `12.8098 s` | `1.00x` |
| C++ bank | 1 | `0.13739 s` | `93.2x` |
| C++ bank | 2 | `0.07141 s` | `179.4x` |

Two threads were `1.92x` faster than one thread in this run. Measured two-thread throughput was approximately `10.75 million stream-samples/s`. These measurements are tied to this Linux container and this workload; they are not universal performance guarantees. Full-pipeline performance may be dominated by the still-Python/SciPy pGC and level-path filters.

The coefficient precomputation reduced the one-thread bank time from approximately `0.0645 s` to `0.0297 s` on the earlier 50 ms check (same 80 streams, before the benchmark was lengthened), while retaining parity. The final 200 ms timing above is the more useful sustained-workload measurement.

### Limitations

- The current Python `DCGCChannel` remains mono and single-band. This C++ bank is a multi-stream controller primitive, not a fully integrated dcGC filterbank.
- There is no cross-band or cross-channel coupling in this controller kernel. Stereo spatial cues and auditory-channel interactions remain outside its scope.
- The upstream pGC FIR and fixed level-path HP-AF filtering are still Python/SciPy. No full-pipeline speedup is claimed.
- The pGC impulse response remains a sampled/truncated real-FIR approximation, not a validated reproduction of the authors' reference implementation.
- No listener validation or subjective listening study has been performed.

Run the reproducible bank experiment with `PYTHONPATH=. python3 experiments/benchmark_dcgc_bank_cpp.py`. The measured timing row is also stored in `dcgc_control_bank_benchmark.csv`.


## Rev.0.1.6 — end-to-end C++/FFTW dcGC bank

### Pipeline boundary

`cpp/dcgc_full_bank.cpp` now connects the three previously separated dcGC processing stages. For each channel×band stream, it applies the main-path pGC FIR and the level-estimation pGC FIR with blockwise FFTW overlap-save convolution. It then applies the fixed level-path asymmetric-compensation SOS using DF-II-transposed state, and passes the three stage outputs to the existing `kpm_dcgc_control_bank` C++ kernel. The dynamic controller retains its own level-envelope and time-varying compensation histories. Input FIR history, fixed-IIR state, and dynamic-control state are all preserved across internal processing blocks.

The executable receives interleaved float64 input channels and a versioned binary coefficient/config file. The config is produced by the Python experiment driver from `DCGCChannel` model construction: it includes each stream's input-channel mapping, main/level pGC taps, fixed level-path SOS coefficients, main pGC peak, sample rate, and shared control parameters. Therefore, the model coefficient derivation is still Python, but all per-sample and FIR signal filtering in the executable is C++/FFTW. The filterbank uses independent streams; there is no cross-band or cross-channel coupling.

### Numerical validation

The short reference test uses two input channels, two bands per channel (four streams), 48 kHz, and 2,400 samples. Each C++ stream is compared against a fresh Python `DCGCChannel.process()` call on the corresponding original input channel. The maximum absolute output error was `1.4353e-11`. Re-running with internal block sizes 127 and 1024 and controller thread counts one and two produced a maximum absolute configuration difference of `1.4325e-11`. This exercises short blocks, repeated block boundaries, and a partial final block while carrying all FIR/IIR/controller states.

### Full-bank performance and memory

The sustained experiment uses two independent input channels, 40 supported ERB centers per channel (80 channel×band streams), 48 kHz, and 3 seconds per channel. The nominal 20 Hz ERB center is not included because the current pGC parameterization gives a non-positive pGC peak there; the lowest included center is 48.9205 Hz. Output is written to a temporary float64 file as samples×streams, so the full multiband output is not retained as a RAM tensor. Each configuration is repeated three times; the table reports median kernel time and maximum RSS across repeats.

| Block | Controller threads | FFT size | Median kernel time | Range across 3 runs | Peak RSS | Throughput |
|---:|---:|---:|---:|---:|---:|---:|
| 1024 | 1 | 8192 | 2.7499 s | 2.4340–2.7635 s | 21,760 KiB | 4.19 M stream-samples/s |
| 4096 | 1 | 8192 | 2.0468 s | 1.9279–2.0501 s | 41,216 KiB | 5.63 M stream-samples/s |
| 4096 | 2 | 8192 | 1.7089 s | 1.2518–2.1315 s | 41,216 KiB | 6.74 M stream-samples/s |

The two-thread median is about 1.20× faster than the one-thread median at block size 4096 in this run, but the three-run range shows appreciable scheduling/load variation. Thread count should therefore remain configurable rather than fixed as universally optimal. The larger block improved throughput at the cost of roughly 19 MiB additional peak RSS in this 80-stream test. These measurements include the C++ FIR, fixed level-path SOS, dynamic controller, block input, and output writing after filter-spectrum setup; they exclude Python model construction and the one-time filter-spectrum setup (reported separately in the CSV).

Full output arrays across the three tested block/thread configurations agreed within `3.1634e-11` maximum absolute difference (`rtol=2e-8`, `atol=2e-8`). The benchmark CSV is `dcgc_full_bank_benchmark.csv`.

### Interpretation and limitations

This is now an end-to-end implementation of the current dcGC research prototype's channel×band processing path, not merely a dynamic-controller microbenchmark. It is not a complete KPM auditory model or a validated real-time product. The pGC FIR remains a sampled/truncated real-valued approximation, and its coefficients are generated by Python. The Rev.0.1.7 `DCGCStreamBank` Python API now wraps a persistent native handle; the interface remains an alpha research API. There is no cross-band interaction, binaural spatial analysis, masking threshold, final perceptual decision, subjective listener validation, or ISO/ITU conformity claim.

Run the quick parity/state test with `PYTHONPATH=. python3 experiments/benchmark_dcgc_full_cpp.py --quick`. Run the full experiment with `PYTHONPATH=. python3 experiments/benchmark_dcgc_full_cpp.py --seconds 3`. The script builds the C++ executable locally and removes it after use.


## Rev.0.1.7 — native persistent streaming API

### Objective

Expose the Rev.0.1.6 end-to-end dcGC C++/FFTW pipeline as a persistent in-memory API. The batch executable was not suitable for direct per-chunk use because each process launch recreated all FIR and control states. The new C ABI creates one handle, precomputes FIR spectra once, and carries all signal and controller state over any number of process calls.

### State retained by the native handle

- Per-input-channel overlap-save history for both pGC FIR paths (shared input history is sufficient because all streams consume a channel's same input samples).
- Per-stream main-path and level-path FIR spectra, mapped to input channels.
- Per-stream and per-section fixed level-path SOS delay state.
- Per-stream fast/slow level estimator states.
- Per-stream and per-section dynamic asymmetric-compensation input/output histories.

The external API accepts any chunk length up to `max_chunk_samples`; the Python wrapper transparently partitions larger arrays. `DCGCStreamBank.from_center_frequencies()` is provided as a convenience factory to create the channel-major combination of all input channels and a supplied center-frequency vector. Each native call uses a fixed FFT size sized at handle creation, so partial chunks retain the same FFT plan and output timing. Processing is causal and returns exactly one output sample per input sample per configured stream; no lookahead latency or implicit alignment correction is introduced.

### End-of-input semantics

`flush(tail_samples=N)` processes exactly N zero-valued input samples and returns the resulting tail. This makes the finite observation horizon explicit. The dcGC path includes IIR stages, whose responses are theoretically not finite, so the API deliberately does not invent a universal tail duration. `flush()` with its default zero samples simply marks the current input stream finished. `reset()` clears FIR and IIR/controller histories and starts a new independent stream.

### Numerical and functional checks

- `DCGCStreamBank` was compared with fresh Python `DCGCChannel` references on a 2-channel × 2-band deterministic noise input.
- A single large user call, irregular user chunks, and internal chunks capped at different maximum sizes agreed within `rtol=2e-9`, `atol=2e-9`.
- The API's explicit zero-tail output agreed with processing the same zero extension through the Python references.
- `reset()` followed by replay generated bit-identical output to a fresh native handle for the tested vector.
- Input shape, non-finite values, complex samples, incompatible model sample rates and invalid channel mappings are rejected.

### Preliminary 80-stream timing

Quick benchmark: 2 input channels × 40 ERB-band streams, 48 kHz, 0.1 s, deterministic noise. The max-chunk=127 / 1-thread run processed in 0.1226 s; max-chunk=257 / 2-thread processed in 0.0690 s. Configuration outputs differed by at most `3.033e-11`.

A 1-second benchmark was then run with four configurations:

| Maximum chunk | Controller threads | Setup time | Processing time | Throughput |
|---:|---:|---:|---:|---:|
| 256 | 1 | 0.0209 s | 0.8797 s | 4.37 M stream-samples/s |
| 1024 | 1 | 0.0290 s | 0.8382 s | 4.58 M stream-samples/s |
| 4096 | 1 | 0.0093 s | 0.6707 s | 5.73 M stream-samples/s |
| 4096 | 2 | 0.0131 s | 0.4097 s | 9.37 M stream-samples/s |

The maximum output difference across configurations was `2.876e-11`. These timings include repeated Python-to-native calls and chunk slicing, but exclude Python model coefficient construction. The 2-thread run was about 1.64× faster than the 1-thread 4096-sample run in this container. The measurements do not establish a universal real-time guarantee; benchmark on the target machine. Full rows are in `experiments/dcgc_stream_api_benchmark.csv`.

### Limitations

- Alpha research API; no stability/ABI guarantee yet.
- One handle is stateful; the Python wrapper serializes native operations, but callers should submit chronological chunks from one producer thread so input order remains explicit. Separate handles may be used independently.
- Native library compilation requires Linux, g++, OpenMP and the FFTW3 runtime in this revision.
- Rev.0.1.8 adds versioned, checksummed checkpoint export/import and atomic file save/load; cross-revision migration is not supported.
- Coefficients are generated by the Python `DCGCChannel` model objects; the wrapper does not transfer any already-advanced Python model states.
- No cross-band or cross-channel auditory interaction, validated masking model, listener validation, subjective listening study, or ISO/ITU conformity claim is added.


## Rev.0.1.8 stream checkpoint experiment (2026-12-03)

The persistent 80-stream dcGC bank was advanced for 2,400 samples per channel, checkpointed, then restored into a new bank configured with a different maximum chunk size (2,048 instead of 1,024) and controller thread count (1 instead of 2). The resumed output was compared against a separate uninterrupted 4,800-sample run.

- Streams: 80 (2 channels × 40 usable ERB centers), 48 kHz
- Input: 4,800 samples per channel (100 ms), deterministic Gaussian signal at 45 dB SPL-equivalent pressure amplitude
- Python checkpoint file size: 47,088 bytes
- In-memory state export: 0.000238 s (one run)
- Atomic save including export: 0.002806 s (one run)
- File load/native state restore: 0.000378 s (one run; excludes construction of the new bank)
- Full uninterrupted processing: 0.08863 s (one run)
- Maximum absolute output difference after resume: 4.47e-16

These are single-run measurements in this Linux container, not general performance guarantees. The test verifies a change in external chunk/thread execution settings, not a change in model coefficients. The checkpoint stores mutable filter/controller histories and the processed-sample counter; immutable filter coefficients remain part of the newly constructed bank and are checked by a deterministic model fingerprint. Cross-revision checkpoint migration is not supported.
