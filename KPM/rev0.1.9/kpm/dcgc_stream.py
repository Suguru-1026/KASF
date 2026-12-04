"""Stateful C++/FFTW dcGC filterbank streaming API.

This module wraps the experimental native backend. Input is calibrated linear
pressure amplitude (20 micropascals = 0 dB SPL), not arbitrary PCM/dBFS.
Each stream maps one input channel to one auditory-band dcGC output. The model
objects supplied at construction are coefficient templates; their Python
processing state is neither read nor modified.
"""
from __future__ import annotations

import ctypes
import hashlib
import hmac
import os
from pathlib import Path
import subprocess
import struct
import sys
import tempfile
import threading
from typing import Sequence

import numpy as np
from numpy.typing import ArrayLike, NDArray

from .dcgc import DCGCChannel

FloatArray = NDArray[np.float64]
_U64 = ctypes.c_uint64
_DoubleP = ctypes.POINTER(ctypes.c_double)
_U32P = ctypes.POINTER(ctypes.c_uint32)
_U64P = ctypes.POINTER(_U64)
_ByteP = ctypes.POINTER(ctypes.c_uint8)
_CHECKPOINT_MAGIC = b"KPMCPY1\0"
_CHECKPOINT_VERSION = 1
_CHECKPOINT_HEADER = struct.Struct("<8sIIQ32s")


class _NativeConfig(ctypes.Structure):
    _fields_ = [
        ("input_channels", _U64),
        ("streams", _U64),
        ("max_chunk_samples", _U64),
        ("sections", _U64),
        ("threads", ctypes.c_int32),
        ("sample_rate", ctypes.c_double),
        ("parameters", ctypes.c_double * 11),
        ("stream_channels", _U32P),
        ("main_peak_hz", _DoubleP),
        ("main_tap_lengths", _U64P),
        ("level_tap_lengths", _U64P),
        ("main_taps", _DoubleP),
        ("main_tap_count", _U64),
        ("level_taps", _DoubleP),
        ("level_tap_count", _U64),
        ("level_sos", _DoubleP),
    ]


_BUILD_LOCK = threading.Lock()
_LIBRARY_CACHE: dict[str, ctypes.CDLL] = {}


def _compile_native_library() -> tuple[ctypes.CDLL, Path]:
    if not sys.platform.startswith("linux"):
        raise RuntimeError("the experimental dcGC streaming backend currently supports Linux only")
    root = Path(__file__).resolve().parents[1]
    source_paths = [
        root / "cpp" / "dcgc_stream_api.cpp",
        root / "cpp" / "dcgc_stream_api.h",
        root / "cpp" / "dcgc_control.cpp",
    ]
    digest = hashlib.sha256()
    for path in source_paths:
        if not path.is_file():
            raise FileNotFoundError(f"native backend source is missing: {path}")
        digest.update(path.read_bytes())
    digest.update(b"g++ -O3 -march=native -std=c++17 -fopenmp -fPIC -shared -l:libfftw3.so.3")
    key = digest.hexdigest()[:20]
    cache_dir = Path(tempfile.gettempdir()) / "kpm_dcgc_stream_backend" / key
    library_path = cache_dir / "libkpm_dcgc_stream.so"
    cache_key = str(library_path)
    with _BUILD_LOCK:
        cached = _LIBRARY_CACHE.get(cache_key)
        if cached is not None:
            return cached, library_path
        cache_dir.mkdir(parents=True, exist_ok=True)
        if not library_path.exists():
            temporary = cache_dir / f"libkpm_dcgc_stream.{os.getpid()}.tmp.so"
            command = [
                "g++", "-O3", "-march=native", "-std=c++17",
                "-Wall", "-Wextra", "-Wpedantic", "-Wconversion", "-Wshadow",
                "-fPIC", "-shared", "-fopenmp",
                str(source_paths[0]), str(source_paths[2]),
                "-Wl,-z,defs", "-l:libfftw3.so.3", "-o", str(temporary),
            ]
            completed = subprocess.run(command, capture_output=True, text=True)
            if completed.returncode != 0:
                temporary.unlink(missing_ok=True)
                raise RuntimeError(
                    "failed to compile KPM dcGC streaming backend:\n"
                    + completed.stdout + completed.stderr
                )
            temporary.replace(library_path)
        library = ctypes.CDLL(str(library_path))
        library.kpm_dcgc_stream_create.argtypes = [
            ctypes.POINTER(_NativeConfig), ctypes.c_char_p, ctypes.c_size_t
        ]
        library.kpm_dcgc_stream_create.restype = ctypes.c_void_p
        library.kpm_dcgc_stream_process.argtypes = [
            ctypes.c_void_p, _DoubleP, ctypes.c_size_t, _DoubleP,
            ctypes.c_char_p, ctypes.c_size_t,
        ]
        library.kpm_dcgc_stream_process.restype = ctypes.c_int
        library.kpm_dcgc_stream_reset.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
        library.kpm_dcgc_stream_reset.restype = ctypes.c_int
        library.kpm_dcgc_stream_checkpoint_size.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.c_char_p, ctypes.c_size_t
        ]
        library.kpm_dcgc_stream_checkpoint_size.restype = ctypes.c_int
        library.kpm_dcgc_stream_export_checkpoint.argtypes = [
            ctypes.c_void_p, _ByteP, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t),
            ctypes.c_char_p, ctypes.c_size_t,
        ]
        library.kpm_dcgc_stream_export_checkpoint.restype = ctypes.c_int
        library.kpm_dcgc_stream_import_checkpoint.argtypes = [
            ctypes.c_void_p, _ByteP, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t
        ]
        library.kpm_dcgc_stream_import_checkpoint.restype = ctypes.c_int
        library.kpm_dcgc_stream_get_processed_samples.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(_U64), ctypes.c_char_p, ctypes.c_size_t
        ]
        library.kpm_dcgc_stream_get_processed_samples.restype = ctypes.c_int
        library.kpm_dcgc_stream_destroy.argtypes = [ctypes.c_void_p]
        library.kpm_dcgc_stream_destroy.restype = None
        _LIBRARY_CACHE[cache_key] = library
        return library, library_path


class DCGCStreamBank:
    """Stateful multi-channel/multi-band dcGC processing bank.

    Parameters
    ----------
    stream_specs:
        Sequence of ``(input_channel_index, DCGCChannel_model)`` pairs. A
        stream is one output band driven by the selected input channel.
    input_channels:
        Number of channels in the incoming sample matrix.
    max_chunk_samples:
        Maximum native call size. ``process`` transparently divides larger
        user chunks while preserving all filter and controller state.
    threads:
        OpenMP threads used by the per-stream dynamic-control stage.

    ``process`` returns a float64 matrix with shape
    ``(samples, number_of_streams)``. ``flush(tail_samples=N)`` optionally
    advances the causal model with N zero-valued samples and returns that tail;
    it does not infer an infinite IIR decay length.
    """

    def __init__(
        self,
        stream_specs: Sequence[tuple[int, DCGCChannel]],
        input_channels: int,
        max_chunk_samples: int = 4096,
        threads: int = 1,
    ) -> None:
        if isinstance(input_channels, bool) or not isinstance(input_channels, (int, np.integer)) or input_channels < 1:
            raise ValueError("input_channels must be a positive integer")
        if isinstance(max_chunk_samples, bool) or not isinstance(max_chunk_samples, (int, np.integer)) or max_chunk_samples < 1:
            raise ValueError("max_chunk_samples must be a positive integer")
        if isinstance(threads, bool) or not isinstance(threads, (int, np.integer)) or not (1 <= threads <= 256):
            raise ValueError("threads must be an integer in [1, 256]")
        if not stream_specs:
            raise ValueError("stream_specs must contain at least one stream")

        normalized_specs: list[tuple[int, DCGCChannel]] = []
        for item in stream_specs:
            if not isinstance(item, tuple) or len(item) != 2:
                raise TypeError("each stream_spec must be (input_channel_index, DCGCChannel)")
            channel, model = item
            if isinstance(channel, bool) or not isinstance(channel, (int, np.integer)):
                raise ValueError("stream input channel indices must be integers")
            if not (0 <= int(channel) < int(input_channels)):
                raise ValueError("stream input channel index is outside input_channels")
            if not isinstance(model, DCGCChannel):
                raise TypeError("each stream model must be a DCGCChannel")
            normalized_specs.append((int(channel), model))

        first = normalized_specs[0][1]
        for _, model in normalized_specs[1:]:
            if model.sample_rate != first.sample_rate:
                raise ValueError("all stream models must use the same sample rate")
            if model.params != first.params:
                raise ValueError("all stream models must use identical DCGCParameters")

        self.sample_rate = first.sample_rate
        self.input_channels = int(input_channels)
        self.stream_count = len(normalized_specs)
        self.max_chunk_samples = int(max_chunk_samples)
        self.threads = int(threads)
        self._finished = False
        self._state_lock = threading.RLock()
        self._handle: int | None = None
        self._library, self._library_path = _compile_native_library()

        params = first.params
        parameter_values = np.asarray([
            params.b2,
            params.c2,
            params.fratio_intercept,
            params.fratio_slope_per_db,
            params.tau_level_ms,
            params.w_level,
            params.v1_level,
            params.v2_level,
            params.reference_level_db,
            params.min_control_level_db,
            params.max_control_level_db,
        ], dtype=np.float64)
        channels = np.asarray([channel for channel, _ in normalized_specs], dtype=np.uint32)
        peaks = np.asarray([model.main_peak_hz for _, model in normalized_specs], dtype=np.float64)
        main_lengths = np.asarray([len(model.main_pgc_taps) for _, model in normalized_specs], dtype=np.uint64)
        level_lengths = np.asarray([len(model.level_pgc_taps) for _, model in normalized_specs], dtype=np.uint64)
        main_taps = np.concatenate([model.main_pgc_taps for _, model in normalized_specs]).astype(np.float64, copy=False)
        level_taps = np.concatenate([model.level_pgc_taps for _, model in normalized_specs]).astype(np.float64, copy=False)
        sos = np.concatenate([model.level_hpaf_sos.reshape(-1) for _, model in normalized_specs]).astype(np.float64, copy=False)

        config = _NativeConfig(
            input_channels=self.input_channels,
            streams=self.stream_count,
            max_chunk_samples=self.max_chunk_samples,
            sections=int(params.compensation_sections),
            threads=self.threads,
            sample_rate=float(self.sample_rate),
            parameters=(ctypes.c_double * 11)(*parameter_values.tolist()),
            stream_channels=channels.ctypes.data_as(_U32P),
            main_peak_hz=peaks.ctypes.data_as(_DoubleP),
            main_tap_lengths=main_lengths.ctypes.data_as(_U64P),
            level_tap_lengths=level_lengths.ctypes.data_as(_U64P),
            main_taps=main_taps.ctypes.data_as(_DoubleP),
            main_tap_count=main_taps.size,
            level_taps=level_taps.ctypes.data_as(_DoubleP),
            level_tap_count=level_taps.size,
            level_sos=sos.ctypes.data_as(_DoubleP),
        )
        # Keep the coefficient arrays alive until the native constructor returns.
        error = ctypes.create_string_buffer(512)
        handle = self._library.kpm_dcgc_stream_create(
            ctypes.byref(config), error, len(error)
        )
        if not handle:
            raise RuntimeError(error.value.decode("utf-8", errors="replace") or "native dcGC stream creation failed")
        self._handle = int(handle)

    @classmethod
    def from_center_frequencies(
        cls,
        sample_rate: int,
        input_channels: int,
        center_frequencies_hz: Sequence[float],
        max_chunk_samples: int = 4096,
        threads: int = 1,
    ) -> "DCGCStreamBank":
        """Build one stream for every input-channel/frequency combination."""
        if isinstance(input_channels, bool) or not isinstance(input_channels, (int, np.integer)) or input_channels < 1:
            raise ValueError("input_channels must be a positive integer")
        centers = np.asarray(center_frequencies_hz, dtype=np.float64)
        if centers.ndim != 1 or centers.size == 0:
            raise ValueError("center_frequencies_hz must be a non-empty vector")
        if np.any(~np.isfinite(centers)) or np.any(centers <= 0.0) or np.any(centers >= sample_rate / 2.0):
            raise ValueError("center frequencies must be finite and lie below Nyquist")
        specs = [
            (channel, DCGCChannel(sample_rate, float(center)))
            for channel in range(int(input_channels))
            for center in centers
        ]
        return cls(
            specs,
            input_channels=int(input_channels),
            max_chunk_samples=max_chunk_samples,
            threads=threads,
        )

    @property
    def finished(self) -> bool:
        with self._state_lock:
            return self._finished

    @property
    def closed(self) -> bool:
        return self._handle is None

    @property
    def samples_processed(self) -> int:
        """Number of input samples advanced since the latest reset."""
        with self._state_lock:
            handle = self._require_open()
            output = _U64()
            error = ctypes.create_string_buffer(512)
            status = self._library.kpm_dcgc_stream_get_processed_samples(
                ctypes.c_void_p(handle), ctypes.byref(output), error, len(error)
            )
            if status != 0:
                raise RuntimeError(error.value.decode("utf-8", errors="replace") or "native sample-counter query failed")
            return int(output.value)

    def _require_open(self) -> int:
        if self._handle is None:
            raise RuntimeError("DCGCStreamBank is closed")
        return self._handle

    def _process_native(self, chunk: FloatArray) -> FloatArray:
        count = int(chunk.shape[0])
        output = np.empty((count, self.stream_count), dtype=np.float64)
        error = ctypes.create_string_buffer(512)
        status = self._library.kpm_dcgc_stream_process(
            ctypes.c_void_p(self._require_open()),
            chunk.ctypes.data_as(_DoubleP),
            count,
            output.ctypes.data_as(_DoubleP),
            error,
            len(error),
        )
        if status != 0:
            raise RuntimeError(error.value.decode("utf-8", errors="replace") or f"native processing failed ({status})")
        return output

    def process(self, samples: ArrayLike) -> FloatArray:
        """Process an arbitrary-length chunk and preserve state for the next call."""
        with self._state_lock:
            self._require_open()
            if self._finished:
                raise RuntimeError("stream has been flushed; call reset() before processing more input")
            raw = np.asarray(samples)
            if np.iscomplexobj(raw):
                raise ValueError("dcGC input must be real-valued")
            x = np.asarray(raw, dtype=np.float64)
            if x.ndim == 1 and self.input_channels == 1:
                x = x[:, None]
            if x.ndim != 2 or x.shape[1] != self.input_channels:
                raise ValueError(f"input must have shape (samples, {self.input_channels})")
            if np.any(~np.isfinite(x)):
                raise ValueError("dcGC input must contain only finite values")
            x = np.ascontiguousarray(x, dtype=np.float64)
            if x.shape[0] == 0:
                return np.empty((0, self.stream_count), dtype=np.float64)
            output = np.empty((x.shape[0], self.stream_count), dtype=np.float64)
            for start in range(0, x.shape[0], self.max_chunk_samples):
                stop = min(start + self.max_chunk_samples, x.shape[0])
                output[start:stop] = self._process_native(x[start:stop])
            return output

    def flush(self, tail_samples: int = 0) -> FloatArray:
        """Finish input, optionally processing a caller-selected zero-input tail."""
        with self._state_lock:
            self._require_open()
            if self._finished:
                raise RuntimeError("stream has already been flushed")
            if isinstance(tail_samples, bool) or not isinstance(tail_samples, (int, np.integer)) or tail_samples < 0:
                raise ValueError("tail_samples must be a non-negative integer")
            tail = np.zeros((int(tail_samples), self.input_channels), dtype=np.float64)
            output = self.process(tail) if tail_samples else np.empty((0, self.stream_count), dtype=np.float64)
            self._finished = True
            return output

    def reset(self) -> None:
        """Clear all FIR, fixed-IIR and dynamic-control histories."""
        with self._state_lock:
            handle = self._require_open()
            error = ctypes.create_string_buffer(512)
            status = self._library.kpm_dcgc_stream_reset(ctypes.c_void_p(handle), error, len(error))
            if status != 0:
                raise RuntimeError(error.value.decode("utf-8", errors="replace") or f"native reset failed ({status})")
            self._finished = False

    def export_state(self) -> bytes:
        """Return a versioned, checksummed checkpoint of the complete stream state.

        The checkpoint contains native FIR/IIR/controller histories and the
        processed-sample counter. It is bound to the exact model coefficients,
        channel routing, sample rate and dcGC parameters. Thread count and
        maximum chunk size are intentionally not part of that identity.
        """
        with self._state_lock:
            handle = self._require_open()
            error = ctypes.create_string_buffer(512)
            payload_size = ctypes.c_size_t()
            status = self._library.kpm_dcgc_stream_checkpoint_size(
                ctypes.c_void_p(handle), ctypes.byref(payload_size), error, len(error)
            )
            if status != 0:
                raise RuntimeError(error.value.decode("utf-8", errors="replace") or "native checkpoint size query failed")
            native_buffer = (ctypes.c_uint8 * payload_size.value)()
            written = ctypes.c_size_t()
            status = self._library.kpm_dcgc_stream_export_checkpoint(
                ctypes.c_void_p(handle), native_buffer, payload_size.value,
                ctypes.byref(written), error, len(error)
            )
            if status != 0:
                raise RuntimeError(error.value.decode("utf-8", errors="replace") or "native checkpoint export failed")
            if written.value != payload_size.value:
                raise RuntimeError("native checkpoint export returned an unexpected length")
            payload = bytes(native_buffer)
            header = _CHECKPOINT_HEADER.pack(
                _CHECKPOINT_MAGIC,
                _CHECKPOINT_VERSION,
                1 if self._finished else 0,
                len(payload),
                hashlib.sha256(payload).digest(),
            )
            return header + payload

    def import_state(self, checkpoint: bytes | bytearray | memoryview) -> None:
        """Restore a checkpoint after verifying format, checksum and model identity."""
        try:
            raw = bytes(checkpoint)
        except Exception as exc:
            raise TypeError("checkpoint must be bytes-like") from exc
        if len(raw) < _CHECKPOINT_HEADER.size:
            raise ValueError("checkpoint is truncated")
        magic, version, flags, payload_length, checksum = _CHECKPOINT_HEADER.unpack_from(raw)
        if magic != _CHECKPOINT_MAGIC:
            raise ValueError("invalid checkpoint magic")
        if version != _CHECKPOINT_VERSION:
            raise ValueError(f"unsupported checkpoint version: {version}")
        if flags & ~1:
            raise ValueError("unsupported checkpoint flags")
        if payload_length != len(raw) - _CHECKPOINT_HEADER.size:
            raise ValueError("checkpoint payload length is invalid")
        payload = raw[_CHECKPOINT_HEADER.size:]
        if not hmac.compare_digest(hashlib.sha256(payload).digest(), checksum):
            raise ValueError("checkpoint SHA-256 verification failed")

        with self._state_lock:
            handle = self._require_open()
            error = ctypes.create_string_buffer(512)
            native_buffer = (ctypes.c_uint8 * len(payload)).from_buffer_copy(payload)
            status = self._library.kpm_dcgc_stream_import_checkpoint(
                ctypes.c_void_p(handle), native_buffer, len(payload), error, len(error)
            )
            if status != 0:
                message = error.value.decode("utf-8", errors="replace") or "native checkpoint import failed"
                raise ValueError(message)
            self._finished = bool(flags & 1)

    def save_checkpoint(self, path: str | os.PathLike[str]) -> Path:
        """Atomically write a checkpoint file and return its destination path."""
        target = Path(path).expanduser()
        if not target.name:
            raise ValueError("checkpoint path must name a file")
        payload = self.export_state()
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
        temporary = Path(temporary_name)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
            try:
                directory_fd = os.open(target.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            except OSError:
                # The file replacement is already atomic; directory fsync is
                # an additional durability measure not supported everywhere.
                pass
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
        return target

    def load_checkpoint(self, path: str | os.PathLike[str]) -> None:
        """Load a checkpoint file into this already-configured stream bank."""
        target = Path(path).expanduser()
        with self._state_lock:
            handle = self._require_open()
            error = ctypes.create_string_buffer(512)
            expected_size = ctypes.c_size_t()
            status = self._library.kpm_dcgc_stream_checkpoint_size(
                ctypes.c_void_p(handle), ctypes.byref(expected_size), error, len(error)
            )
            if status != 0:
                raise RuntimeError(error.value.decode("utf-8", errors="replace") or "native checkpoint size query failed")
            expected_file_size = _CHECKPOINT_HEADER.size + expected_size.value
            actual_file_size = target.stat().st_size
            if actual_file_size != expected_file_size:
                raise ValueError("checkpoint file size does not match this stream bank")
            with target.open("rb") as stream:
                checkpoint = stream.read(expected_file_size + 1)
            if len(checkpoint) != expected_file_size:
                raise ValueError("checkpoint file is truncated or changed while being read")
            self.import_state(checkpoint)

    def close(self) -> None:
        lock = getattr(self, "_state_lock", None)
        if lock is None:
            handle = getattr(self, "_handle", None)
            if handle is not None:
                self._library.kpm_dcgc_stream_destroy(ctypes.c_void_p(handle))
                self._handle = None
            return
        with lock:
            if self._handle is not None:
                self._library.kpm_dcgc_stream_destroy(ctypes.c_void_p(self._handle))
                self._handle = None
                self._finished = True

    def __enter__(self) -> "DCGCStreamBank":
        self._require_open()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass
