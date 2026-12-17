from app.config import CONFIG
from app.models.schemas import TelemetryData


def estimate_cost_inr(tokens_used: int = 0, audio_seconds: float = 0.0, tts_chars: int = 0) -> float:
    """Compute transparent unit-economics cost in INR for a turn."""
    token_cost = (tokens_used / 1000.0) * CONFIG.inr_per_1k_tokens
    stt_cost = audio_seconds * CONFIG.inr_per_stt_second
    tts_cost = (tts_chars / 1000.0) * CONFIG.inr_per_tts_1k_chars
    return round(token_cost + stt_cost + tts_cost, 4)


def build_telemetry(
    latency_ms: float,
    stt_confidence: float = 1.0,
    tokens_used: int = 0,
    audio_seconds: float = 0.0,
    tts_chars: int = 0,
    stt_provider: str = "text",
    rag_mode: str = "grounded_local",
) -> TelemetryData:
    return TelemetryData(
        latency_ms=round(latency_ms, 2),
        stt_confidence=round(stt_confidence, 3),
        tokens_used=tokens_used,
        estimated_cost_inr=estimate_cost_inr(tokens_used, audio_seconds, tts_chars),
        stt_provider=stt_provider,
        rag_mode=rag_mode,
    )
