import io
import math
import struct
import wave
from dataclasses import dataclass
from typing import Optional

import httpx

from app.config import CONFIG


@dataclass
class STTResult:
    transcript: str
    confidence: float
    audio_seconds: float
    provider: str


def _inspect_wav_quality(audio_bytes: bytes) -> tuple[float, float]:
    """Return (duration_seconds, normalized_rms) for PCM WAV files, or fallback estimate."""
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate() or 16000
            sampwidth = wf.getsampwidth()
            duration = frames / float(rate)
            raw = wf.readframes(min(frames, rate * 10))
            if sampwidth == 2 and len(raw) >= 2:
                count = len(raw) // 2
                samples = struct.unpack(f"<{count}h", raw[: count * 2])
                rms = math.sqrt(sum(s * s for s in samples) / max(count, 1)) / 32768.0
                return round(duration, 2), round(rms, 4)
            return round(duration, 2), 0.1
    except Exception:
        # Non-WAV container (e.g. webm/ogg/mp3): estimate duration from byte size (~4KB/sec)
        est_sec = max(1.0, round(len(audio_bytes) / 4000.0, 2))
        return est_sec, 0.1 if len(audio_bytes) > 512 else 0.001


def _guess_audio_mime(filename: str) -> str:
    low = filename.lower()
    if low.endswith(".webm"):
        return "audio/webm"
    if low.endswith(".mp3"):
        return "audio/mpeg"
    if low.endswith(".ogg"):
        return "audio/ogg"
    if low.endswith(".m4a"):
        return "audio/mp4"
    return "audio/wav"


class STTAdapter:
    """Code-mixed Indian Speech-to-Text adapter (Sarvam Saarika / OpenAI Whisper / Local safe fallback)."""

    def transcribe(
        self,
        audio_bytes: bytes,
        filename: str = "audio.wav",
        language_code: str = "hi-IN",
        hint_transcript: Optional[str] = None,
        hint_confidence: Optional[float] = None,
    ) -> STTResult:
        if not audio_bytes or len(audio_bytes) < 64:
            return STTResult(
                transcript=hint_transcript or "",
                confidence=0.25,
                audio_seconds=0.0,
                provider="audio_empty",
            )

        duration_sec, rms = _inspect_wav_quality(audio_bytes)
        mime_type = _guess_audio_mime(filename)

        # 1. Sarvam AI Saarika (code-mixed Indian languages)
        if CONFIG.sarvam_api_key:
            try:
                resp = httpx.post(
                    "https://api.sarvam.ai/speech-to-text",
                    headers={"api-subscription-key": CONFIG.sarvam_api_key},
                    files={"file": (filename, audio_bytes, mime_type)},
                    data={"language_code": language_code, "model": "saarika:v2"},
                    timeout=12.0,
                )
                if resp.status_code == 200:
                    payload = resp.json()
                    text = payload.get("transcript", "").strip()
                    conf = float(payload.get("confidence", 0.88 if text else 0.3))
                    return STTResult(
                        transcript=text,
                        confidence=conf,
                        audio_seconds=duration_sec,
                        provider="sarvam:saarika-v2",
                    )
            except Exception:
                pass

        # 2. OpenAI Whisper
        if CONFIG.openai_api_key:
            try:
                resp = httpx.post(
                    "https://api.openai.com/v1/audio/transcriptions",
                    headers={"Authorization": f"Bearer {CONFIG.openai_api_key}"},
                    files={"file": (filename, audio_bytes, mime_type)},
                    data={"model": "whisper-1", "language": "hi"},
                    timeout=15.0,
                )
                if resp.status_code == 200:
                    text = resp.json().get("text", "").strip()
                    conf = 0.88 if (text and rms >= 0.01) else 0.45
                    return STTResult(
                        transcript=text,
                        confidence=conf,
                        audio_seconds=duration_sec,
                        provider="openai:whisper-1",
                    )
            except Exception:
                pass

        # 3. Hybrid browser-mic / offline test mode with explicit signal quality check
        if hint_transcript is not None and hint_transcript.strip():
            # Penalize confidence if WAV signal is near-silent (< 0.005 RMS)
            base_conf = hint_confidence if hint_confidence is not None else 0.90
            if filename.lower().endswith(".wav") and rms < 0.005:
                base_conf = min(base_conf, 0.42)
            return STTResult(
                transcript=hint_transcript.strip(),
                confidence=round(base_conf, 3),
                audio_seconds=duration_sec,
                provider="hybrid_mic_local",
            )

        # 4. Safe uncertainty disclosure when no STT API key and no transcript hint
        return STTResult(
            transcript="",
            confidence=0.0,
            audio_seconds=duration_sec,
            provider="local_stt_unconfigured",
        )
