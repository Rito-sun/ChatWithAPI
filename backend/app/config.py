import os
import sys
from pathlib import Path

from dotenv import load_dotenv


def _runtime_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


runtime_root = _runtime_root()
dotenv_path = runtime_root / ".env"
load_dotenv(dotenv_path=dotenv_path, encoding="utf-8-sig")


def _as_bool(value: str, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_csv_list(value: str | None, fallback: list[str]) -> list[str]:
    if value is None:
        return fallback
    items = [item.strip() for item in value.split(",")]
    cleaned = [item for item in items if item]
    if not cleaned:
        return fallback
    uniq = []
    for item in cleaned:
        if item not in uniq:
            uniq.append(item)
    return uniq


class Settings:
    openai_api_key = os.getenv("OPENAI_API_KEY", "")
    openai_image_api_key = os.getenv("OPENAI_IMAGE_API_KEY", openai_api_key)
    openai_base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    openai_image_base_url = os.getenv("OPENAI_IMAGE_BASE_URL", openai_base_url)
    openai_model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    chat_model_options = _as_csv_list(
        os.getenv("CHAT_MODEL_OPTIONS"),
        ["gpt-5.4", "gpt-5.4-mini", "gpt-4o-mini"],
    )
    openai_image_model = os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-2")
    system_prompt = os.getenv("SYSTEM_PROMPT", "You are a helpful multimodal assistant.")
    database_path = os.getenv("DATABASE_PATH", str(runtime_root / "chat.db"))
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))

    auto_memory_enabled = _as_bool(os.getenv("AUTO_MEMORY_ENABLED", "true"), True)
    auto_memory_max_items = int(os.getenv("AUTO_MEMORY_MAX_ITEMS", "3"))
    auto_memory_min_confidence = float(os.getenv("AUTO_MEMORY_MIN_CONFIDENCE", "0.9"))

    token_trim_enabled = _as_bool(os.getenv("TOKEN_TRIM_ENABLED", "true"), True)
    summary_enabled = _as_bool(os.getenv("SUMMARY_ENABLED", "true"), True)
    context_window_tokens = int(os.getenv("CONTEXT_WINDOW_TOKENS", "128000"))
    context_response_reserved_tokens = int(os.getenv("CONTEXT_RESPONSE_RESERVED_TOKENS", "4096"))
    summary_trigger_ratio = float(os.getenv("SUMMARY_TRIGGER_RATIO", "0.65"))
    summary_recent_messages = int(os.getenv("SUMMARY_RECENT_MESSAGES", "12"))


settings = Settings()
