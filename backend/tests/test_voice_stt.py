import io
from unittest.mock import MagicMock, patch

import av
import numpy as np
from fastapi.testclient import TestClient

from app.api.voice import _decode_audio
from app.main import app


def _make_wav_bytes(duration_s: float = 0.5, sample_rate: int = 48000) -> bytes:
    buf = io.BytesIO()
    n_samples = int(duration_s * sample_rate)
    with av.open(buf, mode="w", format="wav") as out:
        stream = out.add_stream("pcm_s16le", rate=sample_rate, layout="stereo")
        frame = av.AudioFrame.from_ndarray(
            np.zeros((1, n_samples * 2), dtype=np.int16),
            format="s16",
            layout="stereo",
        )
        frame.sample_rate = sample_rate
        for pkt in stream.encode(frame):
            out.mux(pkt)
        for pkt in stream.encode(None):
            out.mux(pkt)
    return buf.getvalue()


def test_decode_audio_resamples_to_16k_mono_float32():
    samples = _decode_audio(_make_wav_bytes(0.5, 48000))
    assert samples.dtype == np.float32
    assert samples.ndim == 1
    assert samples.shape == (8000,)


def test_stt_passes_decoded_array_to_whisper():
    fake_model = MagicMock()
    fake_model.transcribe.return_value = ([MagicMock(text=" Bonjour ")], None)

    client = TestClient(app)
    with patch("app.api.voice.whisper", return_value=fake_model):
        res = client.post(
            "/api/stt",
            files={"file": ("question.wav", _make_wav_bytes(), "audio/wav")},
        )

    assert res.status_code == 200
    assert res.json() == {"text": "Bonjour"}
    passed_audio = fake_model.transcribe.call_args.args[0]
    assert isinstance(passed_audio, np.ndarray)
    assert passed_audio.dtype == np.float32


def test_stt_empty_file_returns_empty_text():
    client = TestClient(app)
    res = client.post("/api/stt", files={"file": ("empty.wav", b"", "audio/wav")})
    assert res.status_code == 200
    assert res.json() == {"text": ""}


def test_tts_strips_citations_and_handles_punctuation_only():
    client = TestClient(app)
    res = client.post("/api/tts", json={"text": "... [1]"})
    assert res.status_code == 200
    assert res.json() == {"audio": "", "alignment": None}
