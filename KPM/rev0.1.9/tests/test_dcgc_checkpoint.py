import hashlib
import struct

import numpy as np
import pytest

from kpm.dcgc import DCGCChannel
from kpm.dcgc_stream import DCGCStreamBank


def _specs(center=700.0):
    return [
        (0, DCGCChannel(48000, center)),
        (1, DCGCChannel(48000, 1600.0)),
    ]


def _source(seed=1203, count=6200):
    rng = np.random.default_rng(seed)
    return rng.normal(0.0, 10 ** (43 / 20), size=(count, 2))


def test_checkpoint_resume_matches_uninterrupted_stream_with_changed_execution_settings():
    source = _source()
    split = 2345
    with DCGCStreamBank(_specs(), 2, max_chunk_samples=257, threads=1) as uninterrupted:
        expected = uninterrupted.process(source)

    with DCGCStreamBank(_specs(), 2, max_chunk_samples=193, threads=1) as first:
        prefix = first.process(source[:split])
        assert first.samples_processed == split
        checkpoint = first.export_state()
        assert checkpoint.startswith(b"KPMCPY1\0")

    with DCGCStreamBank(_specs(), 2, max_chunk_samples=1024, threads=2) as resumed:
        resumed.import_state(checkpoint)
        assert resumed.samples_processed == split
        suffix = resumed.process(source[split:])
        assert resumed.samples_processed == len(source)

    actual = np.vstack([prefix, suffix])
    np.testing.assert_allclose(actual, expected, rtol=2e-9, atol=2e-9)


def test_checkpoint_file_roundtrip_and_finished_flag(tmp_path):
    source = _source(count=1400)
    path = tmp_path / "nested" / "audio.kpmstate"
    with DCGCStreamBank(_specs(), 2, max_chunk_samples=127) as original:
        original.process(source)
        original.flush(77)
        assert original.finished
        original.save_checkpoint(path)

    with DCGCStreamBank(_specs(), 2, max_chunk_samples=511, threads=2) as restored:
        restored.load_checkpoint(path)
        assert restored.finished
        assert restored.samples_processed == len(source) + 77
        with pytest.raises(RuntimeError, match="flushed"):
            restored.process(source[:1])
        restored.reset()
        assert restored.samples_processed == 0
        assert not restored.finished
        out = restored.process(source)

    with DCGCStreamBank(_specs(), 2, max_chunk_samples=511) as fresh:
        expected = fresh.process(source)
    np.testing.assert_array_equal(out, expected)


def test_checkpoint_rejects_wrong_model_without_changing_current_state():
    source = _source(count=1900)
    with DCGCStreamBank(_specs(center=700.0), 2, max_chunk_samples=223) as source_bank:
        source_bank.process(source[:800])
        checkpoint = source_bank.export_state()

    with DCGCStreamBank(_specs(center=710.0), 2, max_chunk_samples=223) as wrong_bank:
        before = wrong_bank.export_state()
        with pytest.raises(ValueError, match="configuration does not match"):
            wrong_bank.import_state(checkpoint)
        assert wrong_bank.export_state() == before
        assert wrong_bank.samples_processed == 0


def test_checkpoint_checksum_and_length_failures_are_non_mutating():
    source = _source(count=1000)
    with DCGCStreamBank(_specs(), 2, max_chunk_samples=199) as bank:
        bank.process(source[:300])
        before = bank.export_state()

        corrupt = bytearray(before)
        corrupt[-1] ^= 0x01
        with pytest.raises(ValueError, match="SHA-256"):
            bank.import_state(corrupt)
        with pytest.raises(ValueError, match="payload length"):
            bank.import_state(before[:-1])
        assert bank.export_state() == before


def test_checkpoint_rejects_unknown_wrapper_version_and_invalid_flags():
    source = _source(count=400)
    with DCGCStreamBank(_specs(), 2, max_chunk_samples=111) as bank:
        checkpoint = bank.export_state()
        header_size = struct.calcsize("<8sIIQ32s")
        magic, version, flags, payload_size, digest = struct.unpack_from("<8sIIQ32s", checkpoint)
        payload = checkpoint[header_size:]
        with pytest.raises(ValueError, match="unsupported checkpoint version"):
            bank.import_state(struct.pack("<8sIIQ32s", magic, version + 1, flags, payload_size, digest) + payload)
        with pytest.raises(ValueError, match="unsupported checkpoint flags"):
            bank.import_state(struct.pack("<8sIIQ32s", magic, version, flags | 0x2, payload_size, digest) + payload)



def test_native_checkpoint_version_and_nonfinite_state_are_rejected_atomically():
    with DCGCStreamBank(_specs(), 2, max_chunk_samples=97) as bank:
        bank.process(_source(count=500))
        original = bank.export_state()
        header_size = struct.calcsize("<8sIIQ32s")
        magic, version, flags, payload_size, _digest = struct.unpack_from("<8sIIQ32s", original)
        payload = bytearray(original[header_size:])

        bad_version_payload = bytearray(payload)
        struct.pack_into("<I", bad_version_payload, 8, 99)
        bad_version = struct.pack(
            "<8sIIQ32s", magic, version, flags, payload_size,
            hashlib.sha256(bad_version_payload).digest(),
        ) + bad_version_payload
        with pytest.raises(ValueError, match="unsupported native checkpoint version"):
            bank.import_state(bad_version)
        assert bank.export_state() == original

        # Native payload layout: 64-byte header, then an 8-byte first-array
        # length followed by IEEE-754 little-endian values.
        bad_state_payload = bytearray(payload)
        struct.pack_into("<d", bad_state_payload, 64 + 8, float("nan"))
        bad_state = struct.pack(
            "<8sIIQ32s", magic, version, flags, payload_size,
            hashlib.sha256(bad_state_payload).digest(),
        ) + bad_state_payload
        with pytest.raises(ValueError, match="non-finite state"):
            bank.import_state(bad_state)
        assert bank.export_state() == original

def test_checkpoint_file_size_is_checked_before_read(tmp_path):
    path = tmp_path / "truncated.kpmstate"
    path.write_bytes(b"KPMCPY1\0")
    with DCGCStreamBank(_specs(), 2, max_chunk_samples=127) as bank:
        before = bank.export_state()
        with pytest.raises(ValueError, match="file size"):
            bank.load_checkpoint(path)
        assert bank.export_state() == before
