# KPM Research Reference Core — early alpha

Status: research prototype / not standards-conformant. Current package revision: Rev.0.1.9 Alpha. A versioned MRA-facing adapter contract is now included; the MRA application itself is not modified or integrated by this package.

Current verification: 72 pytest tests pass; strict C++ shared-library compilation with `-Werror` succeeds; MRA result JSON passes the included JSON Schema; ZIP extraction is separately re-tested before release.

## Included
- PCM shape, numeric, sample-rate, channel and length validation
- Signal-domain MSE, NMSE, SNR and peak-error metrics
- ERB / ERB-rate conversions and center-frequency generation
- SciPy IIR Gammatone prototype (comparison only)
- Sampled FIR Gammatone approximation with chunk-preserving filtering
- Hilbert and squared-signal + low-pass power envelopes
- Frame RMS, multi-resolution STFT magnitude difference, integer delay estimate
- Reproducible FIR response, bandwidth, group-delay and throughput experiment
- Focused pytest regression tests

## Current experimental status

The FIR Gammatone candidate has been measured over 41 ERB centers at both 44.1 and 48 kHz. Its median measured -3 dB bandwidth is 0.8706 times the `1.019*ERB` bandwidth parameter, close to the theoretical fourth-order ratio of 0.86996. The 20 Hz band has its lower -3 dB crossing below DC and therefore shows a clipped one-sided bandwidth. The upper-edge 20 kHz band has a larger peak shift at 44.1 kHz than at 48 kHz. Filter delay is substantial at low frequencies (about 25.3 ms at 20 Hz).

A 41-band mono 48 kHz pass over 250 ms took 0.1130 s median in one five-repeat microbenchmark. This is faster than real time for that limited test only; it is not a full KPM performance guarantee.

Full method, measurements, caveats and conclusions: [`experiments/EXPERIMENTS.md`](experiments/EXPERIMENTS.md). Per-band CSV: [`experiments/gammatone_fir_validation.csv`](experiments/gammatone_fir_validation.csv).


## MRA-facing adapter (Rev.0.1.9)

The package exposes `KPMMRAAdapter`, `KPMIntegrationConfig`, `AcousticCalibration`, and `KPMAnalysisResult`. The adapter checks the original/reconstruction pair, calculates source-domain and multi-resolution spectral diagnostics, and optionally runs the experimental dcGC bank when a real acoustic calibration is supplied. It returns a JSON-compatible feature record under schema `org.openai.kpm.mra-result` version `1.0.0`.

MRA remains the decision authority: `execution.kpm_verdict` and `execution.confidence` are `null`; no pass/fail or improved/degraded label is generated. Without calibration the dcGC stage is explicitly skipped, while uncalibrated source-domain metrics remain available. No implicit resampling, alignment, gain normalization, or channel downmix is performed.

See [`docs/MRA_INTEGRATION.md`](docs/MRA_INTEGRATION.md), [`schemas/mra-result.schema.json`](schemas/mra-result.schema.json), and [`examples/mra_integration.py`](examples/mra_integration.py). Quick start:

```python
from kpm import Audio, KPMMRAAdapter

result = KPMMRAAdapter().analyze_pair(
    Audio(original_samples, 48000),
    Audio(reader_output, 48000),
)
features_for_mra = result.to_dict()
```

The example above intentionally omits calibration, so dcGC does not run. Supply `AcousticCalibration(pascal_per_unit=...)` only when the numeric sample-to-pressure mapping is known from a real calibration.

## Run tests and experiment

```bash
PYTHONPATH=. python3 -m pytest -q
PYTHONPATH=. python3 experiments/validate_gammatone_fir.py
```

## Current scope and limitations

A single-channel Python `DCGCChannel` reference and an experimental C++/FFTW multi-stream dcGC backend are included. The C++ backend connects both pGC FIR paths, the fixed level-path SOS, and the dynamic controller for independent channel×band streams. Rev.0.1.7 adds the stateful Python `DCGCStreamBank` wrapper over a persistent native handle, so input can be supplied in arbitrary chunks without resetting FIR or controller state. This is an end-to-end implementation of this prototype pipeline, not a validated reproduction of the authors' reference implementation and not a complete KPM perceptual filterbank. It requires calibrated pressure-amplitude input relative to 20 µPa; raw PCM/dBFS is not an SPL calibration. The level-control coefficients are constrained to the published 30–70 dB SPL fitting interval and expose unclamped/effective values separately.

Standards-based loudness, the complete masking-threshold model, full tonality/transient/noise/stereo diagnostics, the final classifier/confidence model, and subjective validation remain unimplemented. A minimal MRA-facing feature adapter and JSON contract are provided, but the MRA application code has not been changed. No ISO/ITU conformity claim is made.


## Rev.0.1.8 additions — stream checkpoints

- Added native checkpoint export/import to `cpp/dcgc_stream_api.cpp` and its C ABI. The payload is a versioned little-endian representation of every mutable native signal-processing state: per-input-channel FIR overlap history, fixed level-path SOS delay elements, dynamic level-estimator states, four-section compensation-filter histories, and the 64-bit processed-sample counter.
- Added a deterministic model fingerprint over sample rate, channel/stream routing, dcGC parameters, pGC FIR taps, main-path peak frequencies and fixed SOS coefficients. Import rejects a different model/configuration before replacing any live state. Thread count and maximum external chunk size are intentionally excluded because they do not define the mathematical stream state.
- Added `DCGCStreamBank.export_state()` / `import_state()` for in-memory transfer and `save_checkpoint(path)` / `load_checkpoint(path)` for files. The Python envelope has its own format version and SHA-256 payload check. File saving writes and flushes a temporary file in the destination directory before atomic replacement.
- Checkpoints preserve the flushed/finished state and total processed sample count. Restoring a finished checkpoint still requires `reset()` before additional input. No Python pickle is used.
- New tests cover mid-stream resume against uninterrupted processing, changed thread/chunk execution settings, file roundtrip, flushed-state restoration, reset counters, model mismatch, checksum corruption, truncation, unsupported versions/flags, and non-mutating failure behavior.
- Checkpoints are intended for compatible builds and the current native state schema. The format is explicitly versioned; future changes to the native signal state require a new native checkpoint version. No cross-version migration is promised.

## Dependencies

Python 3.13; NumPy; SciPy; pytest. The C++ dcGC full-bank and streaming backends require g++ with OpenMP support and the FFTW3 runtime (tested on Debian 13 x86_64); they use minimal FFTW ABI declarations and do not require the development header package. The Python streaming wrapper builds and caches its shared library under the system temporary directory on first use. The older overlap-save test additionally uses the FFTW-threads runtime library.


## Rev.0.1.1 additions

- Experimental symmetric Roex(p) power filter in `kpm/roex.py`.
- Roex/Gammatone common-grid comparison: `experiments/compare_roex_gammatone.py`.
- C++ FIR-bank microbenchmark: `cpp/benchmark_fir_bank.cpp`.
- Reproducible Linux comparison driver: `experiments/benchmark_cpp_vs_scipy.py`.

Run the tests with `PYTHONPATH=. pytest -q`. Run the Roex comparison with
`PYTHONPATH=. python3 experiments/compare_roex_gammatone.py`. Run the C++/SciPy
benchmark with `PYTHONPATH=. python3 experiments/benchmark_cpp_vs_scipy.py`
(requires g++ and OpenMP support). See `experiments/EXPERIMENTS.md` for
measurement conditions and limitations.

## Rev.0.1.2 additions

- `kpm/cgc.py`: static, frequency-domain compressive gammachirp (cGC) response prototype using the published parameterization. This is **not** the complete dynamic cGC filterbank.
- `cpp/filter_bank_fftw.cpp`: full-signal FFTW FIR-bank prototype. It zero-pads to a linear-convolution FFT size and reuses precomputed filter spectra.
- `experiments/validate_cpp_scipy.py`: direct C++/SciPy sample agreement and stereo long-duration benchmark.
- `experiments/validate_cpp_fft.py`: FFTW C++/SciPy sample agreement and stereo benchmark, including one-shot filter setup cost.
- `experiments/benchmark_duration_scaling.py`: duration crossover experiment.
- `experiments/compare_excitation_patterns.py`: Roex/Gammatone excitation-pattern comparison over synthetic tones, noise, harmonic, and transient-like stimuli.
- `experiments/validate_cgc_static.py`: published cGC static response sweep over 30–70 dB SPL control levels.
- `experiments/compare_excitation_patterns.py`: writes `excitation_pattern_comparison.csv`.
- `experiments/benchmark_duration_scaling.py`: writes `cpp_fft_duration_scaling.csv`.

The FFTW result is a research backend, not yet a production/streaming backend. It uses full-signal linear convolution and stores all band outputs, so memory use scales with signal duration and band count. A block/overlap-save implementation is required before large-file or streaming use.

The cGC prototype accepts a calibrated pGC output control level in dB SPL. Do not pass raw PCM peak, dBFS, or uncalibrated relative levels as though they were dB SPL. The tested 30–70 dB range is the published parameter-fitting range, not a general-purpose level limit for all listeners or environments.



## Rev.0.1.4 additions

- `cpp/filter_bank_overlap_save.cpp`: streaming input and blockwise FFTW overlap-save FIR-bank backend. It retains only maximum filter history, a block buffer, filter spectra, and FFT work buffers. If an output path is provided, output chunks are seek-written to disk; `-` disables output writing.
- `experiments/validate_overlap_save.py`: checks short inputs, block sizes smaller than the filter history, and final partial blocks against SciPy `lfilter`; benchmarks several block sizes and thread counts.
- `tests/test_overlap_save_backend.py`: compiles the C++ backend and checks exact output against SciPy when g++/FFTW are available.
- `kpm/dcgc.py`: experimental single-channel dynamic compressive gammachirp (dcGC) path based on the published level-estimation and time-varying asymmetric-compensation architecture. It uses the published fast-attack/slow-decay level estimators and four SOS sections. Parameter values, sample rate, input calibration, and finite-valued input samples are validated before processing; `reset()` returns its state to the fresh-instance state.
- `experiments/validate_dcgc_dynamic.py`: exploratory two-tone suppression sweep.
- `experiments/validate_dcgc_spectrum.py`: compares the discrete pGC + asymmetric-compensation response to the static cGC magnitude prototype.

On the Linux test image, the 8-second stereo/41-band overlap-save benchmark ran fastest with an 8192-sample block and one FFTW thread: 0.2351 s median versus 3.7773 s for chunked Python/SciPy `lfilter` (about 16.1x for this algorithm/configuration comparison). Three FFTW threads were slower in this environment. A separate 30-second stereo run took 0.9005 s and reached 10,496 KiB maximum RSS; this is a single measured run, not a universal performance guarantee.

The dcGC model is a research approximation and has not been validated against listener data or the authors' source implementation. `DCGCChannel` remains the Python mono reference; the separate C++/FFTW full-bank backend now executes the complete current prototype path for independent channel×band streams. Its real-time behavior depends on band count, block size and target hardware. See `experiments/EXPERIMENTS.md` for parameter choices, numeric results, references and limitations.

Run the expanded checks from this project directory:

```bash
python3 -m pytest -q
python3 experiments/validate_overlap_save.py
python3 experiments/validate_dcgc_spectrum.py
python3 experiments/validate_dcgc_dynamic.py
```


### C++ overlap-save file format

The executable arguments are:

```text
filter_bank_overlap_save NSAMPLES NCHANNELS NBANDS THREADS BLOCKSIZE REPEATS INPUT.bin COEFFS.bin OUTPUT.bin|- TAG
```

`INPUT.bin` contains interleaved little-endian float64 samples. `COEFFS.bin` contains one little-endian uint64 tap count followed by that band's float64 taps, repeated for each band. `OUTPUT.bin` is float64 in band-major, then channel-major, then sample order. Use `-` instead of an output path to skip output storage and compute only a checksum. The input file size is checked against the declared dimensions.

Example build on the tested Debian x86_64 environment:

```bash
g++ -O3 -march=native cpp/filter_bank_overlap_save.cpp \
  /lib/x86_64-linux-gnu/libfftw3_threads.so.3 \
  /lib/x86_64-linux-gnu/libfftw3.so.3 -lpthread \
  -o filter_bank_overlap_save
```


## Rev.0.1.4 additions
- Added an experimental C++17 dcGC dynamic-control kernel (`cpp/dcgc_control.cpp`).
- Added Python/C++ parity and timing driver (`experiments/benchmark_dcgc_cpp.py`).
- The C++ kernel processes the per-sample level-control and time-varying asymmetric-compensation stage; upstream pGC FIR and fixed level-path filtering remain SciPy in this experiment.
- Verified against the complete Python `DCGCChannel` output at 48 kHz for 0.1 s and 1.0 s deterministic test signals.
- Verified state continuity across 997-sample C++ calls by retaining level-estimator and compensation-filter histories.
- Numerical differences in the tested output were below 3.71e-11 absolute; control-level differences were at floating-point roundoff scale.
- Timing is for the dynamic-control stage only, not the complete dcGC pipeline. See STATUS.txt for measured conditions and caveats.


## Rev.0.1.5 additions

- `cpp/dcgc_control.cpp` now exposes `kpm_dcgc_control_bank`, a C++17 multi-stream dynamic-control API with independent per-stream controller and IIR states. The previous `kpm_dcgc_control` entry point remains available as a one-stream wrapper.
- OpenMP parallelizes independent channel×band streams. Section constants and ERB scaling terms are precomputed outside the per-sample loop.
- `experiments/benchmark_dcgc_bank_cpp.py` checks Python parity, thread determinism, and irregular chunk continuity across 80 streams (2 channels × 40 usable ERB centers).
- In the 200 ms Linux test, the Python reference controller took 12.8098 s in one timed run; C++ medians were 0.13739 s with one thread and 0.07141 s with two threads. These measurements cover only the dynamic-control stage, not the pGC FIR or fixed level-path filtering. Full benchmark data: `experiments/dcgc_control_bank_benchmark.csv`.
- This is not yet a complete multi-channel dcGC filterbank: the upstream filtering pipeline remains Python/SciPy, and channel/band interaction is not modeled by this controller bank. The 20 Hz center is excluded because the current pGC peak relation yields a non-positive peak at that center.

Run the new regression experiment from the project root:

```bash
PYTHONPATH=. python3 experiments/benchmark_dcgc_bank_cpp.py
PYTHONPATH=. python3 -m pytest -q
```


## Rev.0.1.6 additions

- `cpp/dcgc_full_bank.cpp`: end-to-end, blockwise C++/FFTW dcGC backend. It applies both main-path and level-path pGC FIRs with overlap-save convolution, then the fixed level-path SOS and the existing dynamic-control kernel. FIR and fixed-IIR histories are retained between internal blocks.
- `experiments/benchmark_dcgc_full_cpp.py`: generates model coefficients from the Python reference, writes the binary config, runs the C++ backend, compares against `DCGCChannel.process()`, checks block-size/thread-setting parity, and benchmarks the full bank.
- `tests/test_dcgc_full_cpp.py`: short end-to-end Python/C++ numerical and state-continuity regression.
- The C++ backend accepts interleaved float64 input channels. Each stream config maps one input channel to one band and provides its main/level FIR taps, fixed level-path SOS, and peak frequency. The C++ executable performs all filtering and dynamic control; Python is used only to create the research model coefficients and to validate/benchmark the result.
- A two-channel × 40-band (80-stream), 48 kHz, 3-second run used block-size 4096 and 2 dynamic-control threads. Median kernel time over three repeats was 1.7089 s; maximum resident memory was 41,216 KiB. The same block size with one thread measured 2.0468 s median. Thread scaling was modest and showed run-to-run variation; thread count should be benchmarked on the target machine.
- In a four-stream short parity test, maximum absolute output error against the Python `DCGCChannel` reference was `1.44e-11`. The full 80-stream bank also matched across block sizes and thread settings within `rtol=2e-8`, `atol=2e-8`; measured maximum absolute configuration difference was `3.17e-11`.
- The block-size 4096 run used an 8192-point FFT and had a measured peak RSS of about 40.3 MiB. Block-size 1024 used about 21.3 MiB but was slower in this workload. These are measurements from this Linux container, not platform-wide guarantees.
- This integration does not add cross-band coupling, stereo spatial analysis, masking, loudness, or the final perceptual decision engine. It does not establish standards conformance or subjective perceptual validity.

Run the short integration regression with:

```bash
PYTHONPATH=. python3 experiments/benchmark_dcgc_full_cpp.py --quick
PYTHONPATH=. python3 -m pytest -q
```

Run a 3-second 80-stream timing and memory experiment with:

```bash
PYTHONPATH=. python3 experiments/benchmark_dcgc_full_cpp.py --seconds 3
```

The measured rows are written to `experiments/dcgc_full_bank_benchmark.csv`. The C++ executable is built locally by the script and removed after the run; it is not stored in the source ZIP.

### C++ full dcGC bank file format

The experimental executable arguments are:

```text
dcgc_full_bank NSAMPLES NCHANNELS NSTREAMS BLOCKSIZE THREADS INPUT.bin CONFIG.bin OUTPUT.bin
```

`INPUT.bin` is interleaved little-endian float64 input (`sample × channel`). `CONFIG.bin` starts with the 8-byte magic `KPMDGC01`, then uint64 stream count, uint64 SOS section count, float64 sample rate, and 11 float64 shared dcGC control parameters. Each stream record contains uint32 input-channel index, float64 main pGC peak, uint64 main/level FIR tap counts, the two float64 tap arrays, and `sections × 6` float64 SOS coefficients (`b0,b1,b2,a0,a1,a2`). `OUTPUT.bin` is interleaved float64 (`sample × stream`). The Python experiment driver creates this config from the current `DCGCChannel` coefficient model; the C++ executable performs the signal filtering and dynamic control. The `THREADS` setting applies to the OpenMP dynamic-control stage; the current FFTW overlap-save loop is single-threaded.

## Rev.0.1.7: stateful dcGC streaming API

`kpm.DCGCStreamBank` exposes the C++/FFTW full dcGC path as a stateful Python object. Each configured stream maps one input channel to one band; the native handle retains overlap-save FIR history, fixed level-path SOS history, level estimators and dynamic compensation histories across calls. `DCGCStreamBank.from_center_frequencies()` can automatically create one stream for every input-channel/frequency combination. The native shared library is built on first use and cached in the system temporary directory.

Example:

```python
import numpy as np
from kpm.dcgc import DCGCChannel
from kpm.dcgc_stream import DCGCStreamBank

fs = 48000
streams = [
    (0, DCGCChannel(fs, 300.0)),
    (0, DCGCChannel(fs, 1000.0)),
]
with DCGCStreamBank(streams, input_channels=1, max_chunk_samples=2048, threads=2) as bank:
    y0 = bank.process(input_samples[:5000])
    y1 = bank.process(input_samples[5000:])
    tail = bank.flush(tail_samples=1024)
    output = np.concatenate([y0, y1, tail], axis=0)
```

`process()` accepts any positive number of samples (or an empty chunk) and internally splits calls larger than `max_chunk_samples`. Output shape is `(samples, streams)`. `flush()` finishes the stream; its optional `tail_samples` argument explicitly determines how many zero-input samples are processed to expose that requested portion of the output tail. The model has IIR stages, so there is no universal finite tail length; the API does not guess one. `reset()` clears all native state and allows a new independent stream. `close()` releases the native handle. A single bank instance is stateful; wrapper calls are serialized internally, but callers should submit chunks in sequence from one producer thread so sample order remains explicit.

The `DCGCChannel` objects passed to the constructor are coefficient templates only. Their Python-side processing state is not imported or changed. All stream templates must share a sample rate and identical `DCGCParameters`. Input remains calibrated linear pressure amplitude relative to 20 µPa; arbitrary PCM/dBFS is not automatically calibrated.

Run API tests and the 80-stream streaming benchmark with:

```bash
PYTHONPATH=. python3 -m pytest -q tests/test_dcgc_stream_api.py
PYTHONPATH=. python3 experiments/benchmark_dcgc_stream_api.py --seconds 1
```
