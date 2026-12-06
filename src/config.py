"""Central configuration for the 100% Free Tech Reel Automator."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables and defaults."""

    base_dir: Path = BASE_DIR
    output_dir: Path = BASE_DIR / "output"
    assets_dir: Path = BASE_DIR / "assets"
    music_dir: Path = BASE_DIR / "assets" / "music"
    sfx_dir: Path = BASE_DIR / "assets" / "sfx"

    # LLM settings
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    ollama_url: str = os.getenv("OLLAMA_URL", "http://localhost:11434/api/generate").strip()
    ollama_model: str = os.getenv("OLLAMA_MODEL", "llama3.1").strip()

    # Voice & Branding
    tts_engine: str = os.getenv("TTS_ENGINE", "auto").strip().lower()  # auto | elevenlabs | gemini | edge
    elevenlabs_api_key: str = os.getenv("ELEVENLABS_API_KEY", "").strip()
    elevenlabs_voice_id: str = os.getenv("ELEVENLABS_VOICE_ID", "rotate").strip()
    elevenlabs_voice_pool: str = os.getenv(
        "ELEVENLABS_VOICE_POOL",
        "pNInz6obpgDQGcFmaJgB,nPczCjzI2devNBz1zQrb,TX3LPaxmHKxFdv7VOQHJ,IKne3meq5aSn9XLyUdCD",
    ).strip()
    elevenlabs_model_id: str = os.getenv("ELEVENLABS_MODEL_ID", "eleven_multilingual_v2").strip()
    gemini_tts_voice: str = os.getenv("GEMINI_TTS_VOICE", "Puck").strip()
    tts_voice: str = os.getenv("TTS_VOICE", "hi-IN-MadhurNeural").strip()
    tts_rate: str = os.getenv("TTS_RATE", "+8%").strip()
    music_track: str = os.getenv("MUSIC_TRACK", "rotate").strip()  # rotate | auto | 01 | 02 | 03 | 04 | 05
    brand_handle: str = os.getenv("BRAND_HANDLE", "@tech.in.hindi").strip()

    # Video canvas & style ("story" = 2D mascot + UI storytelling | "road" = 3D dark road)
    reel_style: str = os.getenv("REEL_STYLE", "story").strip().lower()
    width: int = 1080
    height: int = 1920
    fps: int = 30

    # Cloudinary (temporary free hosting for Instagram Graph API)
    cloudinary_cloud_name: str = os.getenv("CLOUDINARY_CLOUD_NAME", "").strip()
    cloudinary_api_key: str = os.getenv("CLOUDINARY_API_KEY", "").strip()
    cloudinary_api_secret: str = os.getenv("CLOUDINARY_API_SECRET", "").strip()

    # Instagram Graph API (Instagram Login needs no Facebook Page)
    ig_user_id: str = os.getenv("IG_USER_ID", "").strip()
    ig_access_token: str = os.getenv("IG_ACCESS_TOKEN", "").strip()
    ig_graph_base_url: str = os.getenv("IG_GRAPH_BASE_URL", "https://graph.facebook.com").strip().rstrip("/")
    ig_graph_version: str = os.getenv("IG_GRAPH_VERSION", "v22.0").strip()

    # Telegram Phone Approval Bot (100% Free)
    telegram_bot_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    telegram_chat_id: str = os.getenv("TELEGRAM_CHAT_ID", "").strip()


def load_settings() -> Settings:
    """Ensure required directories exist and return loaded settings."""
    settings = Settings()
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    settings.music_dir.mkdir(parents=True, exist_ok=True)
    settings.sfx_dir.mkdir(parents=True, exist_ok=True)
    return settings
