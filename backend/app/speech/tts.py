import base64
import uuid
from typing import Dict, Optional, Tuple

import edge_tts
import httpx

from app.config import CONFIG

INDIAN_NEURAL_VOICES: Dict[str, str] = {
    "hi-IN-SwaraNeural": "Hindi / Hinglish — Swara (Female Neural)",
    "hi-IN-MadhurNeural": "Hindi / Hinglish — Madhur (Male Neural)",
    "en-IN-NeerjaNeural": "Indian English — Neerja (Female Neural)",
    "en-IN-PrabhatNeural": "Indian English — Prabhat (Male Neural)",
}


class TTSAdapter:
    """Google-quality Indian Neural TTS adapter using edge-tts (Swara/Madhur/Neerja/Prabhat)
    with optional Sarvam Bulbul upgrade and zero-latency clip registration.
    """

    def __init__(self) -> None:
        self._clip_texts: Dict[str, str] = {}
        self._clips: Dict[Tuple[str, str], Tuple[bytes, str]] = {}

    def register_clip(self, text: str) -> Optional[str]:
        cleaned = text.strip()
        if not cleaned:
            return None
        clip_id = str(uuid.uuid4())[:10]
        self._clip_texts[clip_id] = cleaned[:900]
        return f"/api/audio/{clip_id}"

    async def synthesize_bytes(
        self, text: str, voice: str = "hi-IN-SwaraNeural"
    ) -> Tuple[bytes, str]:
        selected_voice = voice if voice in INDIAN_NEURAL_VOICES else "hi-IN-SwaraNeural"

        # 1. Optional Sarvam Bulbul API when key is configured
        if CONFIG.sarvam_api_key:
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    resp = await client.post(
                        "https://api.sarvam.ai/text-to-speech",
                        headers={"api-subscription-key": CONFIG.sarvam_api_key},
                        json={
                            "inputs": [text[:480]],
                            "target_language_code": "hi-IN",
                            "speaker": "meera",
                            "model": "bulbul:v1",
                        },
                    )
                    if resp.status_code == 200:
                        audios = resp.json().get("audios") or []
                        if audios:
                            return base64.b64decode(audios[0]), "audio/wav"
            except Exception:
                pass

        # 2. Cloud Neural Indian Voice via edge-tts (free, zero API key)
        communicate = edge_tts.Communicate(text=text[:900], voice=selected_voice, rate="+4%")
        audio_buf = bytearray()
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_buf.extend(chunk["data"])
        return bytes(audio_buf), "audio/mpeg"

    async def get_or_synthesize_clip(
        self, clip_id: str, voice: str = "hi-IN-SwaraNeural"
    ) -> Optional[Tuple[bytes, str]]:
        selected_voice = voice if voice in INDIAN_NEURAL_VOICES else "hi-IN-SwaraNeural"
        cache_key = (clip_id, selected_voice)
        if cache_key in self._clips:
            return self._clips[cache_key]

        text = self._clip_texts.get(clip_id)
        if not text:
            return None

        audio_bytes, media_type = await self.synthesize_bytes(text, selected_voice)
        if audio_bytes:
            self._clips[cache_key] = (audio_bytes, media_type)
            return audio_bytes, media_type
        return None
