import numpy as np
import pytest

from kpm.dcgc import DCGCChannel
from kpm.dcgc_stream import DCGCStreamBank


def _models(fs=48000):
    return [
        (0, DCGCChannel(fs, 300.0)),
        (0, DCGCChannel(fs, 1000.0)),
        (1, DCGCChannel(fs, 300.0)),
        (1, DCGCChannel(fs, 1000.0)),
    ]


def _reference(sources, specs):
    return np.column_stack([
        model.process(sources[:, channel])["output"]
        for channel, model in specs
    ])


def test_native_stream_matches_python_for_full_chunk_and_irregular_chunks():
    fs = 48000
    rng = np.random.default_rng(20261203)
    source = rng.normal(0.0, 10 ** (45 / 20), size=(7200, 2))
    specs = _models(fs)
    expected = _reference(source, specs)

    with DCGCStreamBank(specs, input_channels=2, max_chunk_samples=257, threads=2) as bank:
        actual = bank.process(source)
        assert actual.shape == (len(source), len(specs))
        assert not bank.closed
        assert not bank.finished

    np.testing.assert_allclose(actual, expected, rtol=2e-8, atol=2e-8)

    specs_chunked = _models(fs)
    pieces = []
    rng_sizes = np.random.default_rng(991)
    with DCGCStreamBank(specs_chunked, input_channels=2, max_chunk_samples=193, threads=1) as bank:
        offset = 0
        while offset < len(source):
            amount = int(rng_sizes.integers(1, 733))
            pieces.append(bank.process(source[offset:offset + amount]))
            offset += amount
        chunked = np.concatenate(pieces, axis=0)
    np.testing.assert_allclose(chunked, expected, rtol=2e-8, atol=2e-8)
    np.testing.assert_allclose(chunked, actual, rtol=2e-9, atol=2e-9)


def test_stream_flush_tail_matches_python_zero_advance_and_marks_finished():
    fs = 48000
    rng = np.random.default_rng(81)
    source = rng.normal(0.0, 10 ** (42 / 20), size=(1400, 2))
    tail_samples = 211
    extended = np.vstack([source, np.zeros((tail_samples, 2))])
    expected = _reference(extended, _models(fs))

    with DCGCStreamBank(_models(fs), input_channels=2, max_chunk_samples=128) as bank:
        first = bank.process(source)
        tail = bank.flush(tail_samples)
        assert bank.finished
        with pytest.raises(RuntimeError, match="flushed"):
            bank.process(source[:1])
        with pytest.raises(RuntimeError, match="already been flushed"):
            bank.flush()
    np.testing.assert_allclose(first, expected[:len(source)], rtol=2e-8, atol=2e-8)
    np.testing.assert_allclose(tail, expected[len(source):], rtol=2e-8, atol=2e-8)


def test_stream_reset_reproduces_initial_output_after_flush():
    fs = 48000
    rng = np.random.default_rng(7)
    source = rng.normal(0.0, 10 ** (40 / 20), size=(900, 2))
    with DCGCStreamBank(_models(fs), input_channels=2, max_chunk_samples=111) as bank:
        first = bank.process(source)
        bank.flush(100)
        bank.reset()
        assert not bank.finished
        second = bank.process(source)
    np.testing.assert_array_equal(second, first)


def test_stream_validation_empty_input_and_single_channel_vector():
    model = DCGCChannel(48000, 700.0)
    with DCGCStreamBank([(0, model)], input_channels=1, max_chunk_samples=64) as bank:
        empty = bank.process(np.empty(0, dtype=np.float64))
        assert empty.shape == (0, 1)
        data = np.linspace(-1.0, 1.0, 300)
        output = bank.process(data)
        assert output.shape == (300, 1)
        with pytest.raises(ValueError, match="finite"):
            bank.process(np.asarray([0.0, np.nan]))
        with pytest.raises(ValueError, match="shape"):
            bank.process(np.zeros((5, 2)))
        with pytest.raises(ValueError, match="real-valued"):
            bank.process(np.asarray([1.0 + 2.0j]))


def test_stream_constructor_rejects_inconsistent_models_and_channel_mapping():
    with pytest.raises(ValueError, match="same sample rate"):
        DCGCStreamBank([(0, DCGCChannel(48000, 300.0)), (0, DCGCChannel(44100, 500.0))], 1)
    with pytest.raises(ValueError, match="outside input_channels"):
        DCGCStreamBank([(1, DCGCChannel(48000, 300.0))], 1)


def test_stream_factory_builds_channel_major_frequency_order_and_close_is_idempotent():
    source = np.arange(160, dtype=np.float64).reshape(80, 2) * 1e-4
    bank = DCGCStreamBank.from_center_frequencies(
        sample_rate=48000, input_channels=2, center_frequencies_hz=(300.0, 1000.0),
        max_chunk_samples=31, threads=1,
    )
    assert bank.stream_count == 4
    output = bank.process(source)
    assert output.shape == (80, 4)
    expected = np.column_stack([
        DCGCChannel(48000, center).process(source[:, channel])["output"]
        for channel in range(2)
        for center in (300.0, 1000.0)
    ])
    np.testing.assert_allclose(output, expected, rtol=2e-8, atol=2e-8)
    bank.close()
    assert bank.closed
    bank.close()
    with pytest.raises(RuntimeError, match="closed"):
        bank.process(source[:1])
