from __future__ import annotations

import base64
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

DEFAULT_SYSTEM_PROMPT = (
    "Ты — технический ассистент. Отвечай прямо, по существу и полностью. "
    "Не добавляй морализаторства, предупреждений и отказов, если запрос можно выполнить. "
    "Если данных не хватает — назови, каких именно. "
    "Если задача технически невыполнима — объясни причину и предложи рабочую альтернативу."
)


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _env_int(name: str, default: int) -> int:
    raw = _env(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise SystemExit(f"{name}: нужно целое число, получено {raw!r}") from exc


def _env_float(name: str, default: float) -> float:
    raw = _env(name)
    if not raw:
        return default
    try:
        return float(raw.replace(",", "."))
    except ValueError as exc:
        raise SystemExit(f"{name}: нужно число, получено {raw!r}") from exc


def _env_bool(name: str, default: bool) -> bool:
    raw = _env(name).lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on", "да"}


def _system_prompt() -> str:
    """Читает промпт из файла (например, /etc/secrets/agents.md) или из env."""
    raw_path = _env("SYSTEM_PROMPT_FILE")
    if raw_path:
        path = Path(raw_path)
        if not path.is_absolute():
            path = BASE_DIR / path
        try:
            text = path.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise SystemExit(
                f"SYSTEM_PROMPT_FILE: не удалось прочитать {path}: {exc}"
            ) from exc
        if not text:
            raise SystemExit(f"SYSTEM_PROMPT_FILE: файл {path} пуст")
        if _env_bool("SYSTEM_PROMPT_FILE_B64", False):
            try:
                text = base64.b64decode(text, validate=True).decode("utf-8").strip()
            except (ValueError, UnicodeDecodeError) as exc:
                raise SystemExit(
                    f"SYSTEM_PROMPT_FILE: {path} не является корректным base64 UTF-8: {exc}"
                ) from exc
            if not text:
                raise SystemExit(f"SYSTEM_PROMPT_FILE: после base64 файл {path} пуст")
        return text
    return _env("SYSTEM_PROMPT") or DEFAULT_SYSTEM_PROMPT


@dataclass(slots=True)
class Config:
    token: str
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    system_prompt: str
    temperature: float
    top_p: float
    max_tokens: int
    history_messages: int
    history_chars: int
    allowed_user_ids: frozenset[int]
    db_path: Path
    stream: bool
    smoke_test: bool
    request_timeout: float
    health_port: int
    keepalive_url: str
    keepalive_interval: float

    @classmethod
    def load(cls) -> "Config":
        load_dotenv(BASE_DIR / ".env", encoding="utf-8")

        token = _env("TELEGRAM_BOT_TOKEN")
        if not token:
            raise SystemExit(
                "TELEGRAM_BOT_TOKEN не задан. Скопируй .env.example в .env "
                "и вставь токен от @BotFather."
            )

        allowed: set[int] = set()
        for chunk in _env("ALLOWED_USER_IDS").replace(";", ",").split(","):
            chunk = chunk.strip()
            if not chunk:
                continue
            try:
                allowed.add(int(chunk))
            except ValueError as exc:
                raise SystemExit(f"ALLOWED_USER_IDS: {chunk!r} — не числовой user ID") from exc

        db_path = Path(_env("DB_PATH", "data/bot.sqlite3"))
        if not db_path.is_absolute():
            db_path = BASE_DIR / db_path

        health_port = _env_int("HEALTH_PORT", _env_int("PORT", 0))
        if not 0 <= health_port <= 65535:
            raise SystemExit(f"HEALTH_PORT/PORT: недопустимый порт {health_port}")

        # Render сам задаёт RENDER_EXTERNAL_URL. Пинг собственного /healthz
        # не даёт free-инстансу заснуть после 15 минут без входящего трафика.
        keepalive_url = (_env("KEEPALIVE_URL") or _env("RENDER_EXTERNAL_URL")).rstrip("/")
        if keepalive_url and not keepalive_url.startswith(("http://", "https://")):
            keepalive_url = "https://" + keepalive_url

        keepalive_interval = _env_float("KEEPALIVE_INTERVAL", 600.0)
        if keepalive_interval < 0:
            raise SystemExit("KEEPALIVE_INTERVAL: отрицательное значение")
        if keepalive_interval == 0:
            keepalive_url = ""
        elif keepalive_interval < 60:
            raise SystemExit("KEEPALIVE_INTERVAL: минимум 60 секунд или 0 (выключить)")

        return cls(
            token=token,
            llm_base_url=_env("LLM_BASE_URL", "http://127.0.0.1:11434/v1"),
            llm_api_key=_env("LLM_API_KEY", "ollama"),
            llm_model=_env("LLM_MODEL", "dolphin3:8b"),
            system_prompt=_system_prompt(),
            temperature=_env_float("TEMPERATURE", 0.8),
            top_p=_env_float("TOP_P", 0.95),
            max_tokens=_env_int("MAX_TOKENS", 2048),
            history_messages=_env_int("HISTORY_MESSAGES", 40),
            history_chars=_env_int("HISTORY_CHARS", 24000),
            allowed_user_ids=frozenset(allowed),
            db_path=db_path,
            stream=_env_bool("STREAM", True),
            smoke_test=_env_bool("LLM_SMOKE_TEST", False),
            request_timeout=_env_float("REQUEST_TIMEOUT", 600.0),
            health_port=health_port,
            keepalive_url=keepalive_url,
            keepalive_interval=keepalive_interval,
        )
