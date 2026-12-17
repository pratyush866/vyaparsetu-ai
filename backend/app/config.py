import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"


def _load_dotenv_if_present() -> None:
    """Load key=value pairs from backend/.env if present without overwriting existing env vars."""
    env_path = BASE_DIR.parent / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


_load_dotenv_if_present()


@dataclass(frozen=True)
class AppConfig:
    sarvam_api_key: str = os.getenv("SARVAM_API_KEY", "")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    stt_confidence_threshold: float = float(os.getenv("STT_CONFIDENCE_THRESHOLD", "0.65"))
    active_rule_pack: str = os.getenv("ACTIVE_RULE_PACK", "rule_pack_fssai.json")
    active_clauses_pack: str = os.getenv("ACTIVE_CLAUSES_PACK", "official_clauses.json")

    # Unit economics rates in INR (for live telemetry transparency)
    inr_per_1k_tokens: float = 0.035
    inr_per_stt_second: float = 0.008
    inr_per_tts_1k_chars: float = 0.025


CONFIG = AppConfig()
