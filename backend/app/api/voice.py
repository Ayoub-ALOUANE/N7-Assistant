import base64, io, logging, os, re, time
from functools import lru_cache

import httpx
from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.auth import User, get_current_user

router = APIRouter(prefix="/api")
log = logging.getLogger(__name__)
timing_log = logging.getLogger("n7.timing")


class Speak(BaseModel):
    text: str = Field(min_length=1, max_length=1500)


@router.post("/tts")
async def tts(body: Speak, user: User = Depends(get_current_user)):
    t0 = time.perf_counter()
    clean_text = " ".join(re.sub(r"\[\d+\]", "", body.text).split())
    if not re.search(r"[^\W_]", clean_text, re.UNICODE):
        return {"audio": "", "alignment": None}
    key = os.getenv("ELEVENLABS_API_KEY")
    if key:
        voice = os.getenv("ELEVENLABS_VOICE_ID") or "EXAVITQu4vr4xnSDxMaL"
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{voice}/with-timestamps",
                headers={"xi-api-key": key},
                json={"text": clean_text, "model_id": "eleven_multilingual_v2"})
        if r.is_success:
            data = r.json()
            a = data.get("alignment")
            timing_log.info("tts=elevenlabs %.1fms chars=%d", (time.perf_counter() - t0) * 1000, len(clean_text))
            return {"audio": data["audio_base64"], "alignment": a and {
                "chars": a["characters"], "starts": a["character_start_times_seconds"]}}
    try:  # free neural voice
        import edge_tts
        talk = edge_tts.Communicate(clean_text, os.getenv("EDGE_VOICE") or "fr-FR-VivienneMultilingualNeural")
        audio = b"".join([c["data"] async for c in talk.stream() if c["type"] == "audio"])
    except Exception as error:
        log.exception("TTS edge-tts failed")
        raise HTTPException(503, f"Voix indisponible : {error}")
    timing_log.info("tts=edge_tts %.1fms chars=%d", (time.perf_counter() - t0) * 1000, len(clean_text))
    return {"audio": base64.b64encode(audio).decode(), "alignment": None}


def _cuda_runtime_ready() -> bool:
    import ctypes

    import ctranslate2

    try:
        if ctranslate2.get_cuda_device_count() <= 0:
            return False
    except Exception:
        return False
    for lib in ("libcublas.so.12", "libcublas.so", "cublas64_12.dll"):
        try:
            ctypes.CDLL(lib)
            return True
        except OSError:
            continue
    return False


@lru_cache
def _cpu_whisper():
    from faster_whisper import WhisperModel

    model_id = os.getenv("WHISPER_CPU_MODEL") or "base"
    timing_log.info("whisper_load model=%s device=cpu compute=int8", model_id)
    return WhisperModel(model_id, device="cpu", compute_type="int8")


@lru_cache
def whisper():
    from faster_whisper import WhisperModel

    use_cuda = _cuda_runtime_ready() and os.getenv("WHISPER_DEVICE", "").lower() != "cpu"
    device = "cuda" if use_cuda else "cpu"
    compute = os.getenv("WHISPER_COMPUTE_TYPE") or ("float16" if device == "cuda" else "int8")
    model_id = os.getenv("WHISPER_MODEL") or ("large-v3-turbo" if device == "cuda" else "base")
    if device == "cpu":
        return _cpu_whisper()
    try:
        timing_log.info("whisper_load model=%s device=%s compute=%s", model_id, device, compute)
        return WhisperModel(model_id, device=device, compute_type=compute)
    except Exception as error:
        timing_log.warning("Whisper GPU indisponible (%s) : repli sur CPU (base/int8).", error)
        return _cpu_whisper()


def _decode_audio(raw: bytes, rate: int = 16000):
    import av
    import numpy as np

    # PyAV >= 14 removed the `metadata_errors` kwarg that faster-whisper passes to `av.open`.
    resampler = av.audio.resampler.AudioResampler(format="s16", layout="mono", rate=rate)
    chunks = []
    with av.open(io.BytesIO(raw), mode="r") as container:
        for frame in container.decode(audio=0):
            for resampled in resampler.resample(frame):
                chunks.append(resampled.to_ndarray().reshape(-1))
        for resampled in resampler.resample(None):
            chunks.append(resampled.to_ndarray().reshape(-1))
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32) / 32768.0


@router.post("/stt")
def stt(file: UploadFile, user: User = Depends(get_current_user)):
    t0 = time.perf_counter()
    audio = file.file.read(10_000_001)
    if len(audio) > 10_000_000:
        raise HTTPException(413, "Enregistrement trop long")
    if not audio:
        return {"text": ""}
    try:
        samples = _decode_audio(audio)
        if not samples.size:
            return {"text": ""}
        try:
            parts, _ = whisper().transcribe(samples, language="fr", vad_filter=True, beam_size=1)
            text = " ".join(p.text.strip() for p in parts)
        except Exception as gpu_err:
            if any(k in str(gpu_err).lower() for k in ("cublas", "cudnn", "cuda")):
                log.warning("Whisper GPU runtime error (%s) : repli sur CPU.", gpu_err)
                parts, _ = _cpu_whisper().transcribe(samples, language="fr", vad_filter=True, beam_size=1)
                text = " ".join(p.text.strip() for p in parts)
            else:
                raise
        timing_log.info("stt=%.1fms audio_s=%.2f", (time.perf_counter() - t0) * 1000, len(samples) / 16000)
        return {"text": text}
    except Exception as error:
        raise HTTPException(503, f"Transcription impossible : {error}")
