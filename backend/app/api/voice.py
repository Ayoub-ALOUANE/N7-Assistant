import base64, io, os
from functools import lru_cache

import httpx
from fastapi import APIRouter, HTTPException, UploadFile
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api")


class Speak(BaseModel):
    text: str = Field(min_length=1, max_length=1500)


@router.post("/tts")
async def tts(body: Speak):
    key = os.getenv("ELEVENLABS_API_KEY")
    if key:
        voice = os.getenv("ELEVENLABS_VOICE_ID") or "EXAVITQu4vr4xnSDxMaL"
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{voice}/with-timestamps",
                headers={"xi-api-key": key},
                json={"text": body.text, "model_id": "eleven_multilingual_v2"})
        if r.is_success:
            data = r.json()
            a = data.get("alignment")
            return {"audio": data["audio_base64"], "alignment": a and {
                "chars": a["characters"], "starts": a["character_start_times_seconds"]}}
    try:  # free neural voice
        import edge_tts
        talk = edge_tts.Communicate(body.text, os.getenv("EDGE_VOICE") or "fr-FR-VivienneMultilingualNeural")
        audio = b"".join([c["data"] async for c in talk.stream() if c["type"] == "audio"])
    except Exception as error:
        raise HTTPException(503, f"Voix indisponible : {error}")
    return {"audio": base64.b64encode(audio).decode(), "alignment": None}


@lru_cache
def whisper():
    from faster_whisper import WhisperModel
    return WhisperModel(os.getenv("WHISPER_MODEL") or "small", device="cpu", compute_type="int8")


@router.post("/stt")
def stt(file: UploadFile):
    audio = file.file.read(10_000_001)
    if len(audio) > 10_000_000:
        raise HTTPException(413, "Enregistrement trop long")
    try:
        parts, _ = whisper().transcribe(io.BytesIO(audio), language="fr", vad_filter=True)
        return {"text": " ".join(p.text.strip() for p in parts)}
    except Exception as error:
        raise HTTPException(503, f"Transcription impossible : {error}")
