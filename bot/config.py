"""Muhit o'zgaruvchilaridan sozlamalarni o'qish."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# override=True: CLAUDE_MODEL/CLAUDE_EFFORT kabi umumiy nomlar tashqi muhitda
# (masalan Claude Code ichida) band bo'lishi mumkin — .env doim ustun turadi.
# Konteynerda .env yo'q (.dockerignore), shuning uchun Docker'ga ta'sir qilmaydi.
load_dotenv(override=True)

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_PATH = REPO_ROOT / ".claude" / "skills" / "manga-asistent" / "SKILL.md"


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on", "ha"}


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _ids(name: str) -> set[int]:
    raw = os.getenv(name, "")
    out: set[int] = set()
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            out.add(int(part))
        except ValueError:
            continue
    return out


@dataclass(frozen=True)
class Config:
    telegram_token: str = field(default_factory=lambda: os.getenv("TELEGRAM_BOT_TOKEN", ""))
    anthropic_api_key: str = field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY", ""))
    data_file: Path = field(
        default_factory=lambda: (REPO_ROOT / os.getenv("DATA_FILE", "data.json"))
    )
    default_tz: str = field(default_factory=lambda: os.getenv("DEFAULT_TZ", "Asia/Tashkent"))
    allowed_user_ids: set[int] = field(default_factory=lambda: _ids("ALLOWED_USER_IDS"))

    model: str = field(default_factory=lambda: os.getenv("CLAUDE_MODEL", "claude-sonnet-5"))
    effort: str = field(default_factory=lambda: os.getenv("CLAUDE_EFFORT", "low"))
    max_tokens: int = field(default_factory=lambda: _int("CLAUDE_MAX_TOKENS", 4096))
    enable_fallbacks: bool = field(default_factory=lambda: _bool("ENABLE_FALLBACKS", True))

    history_limit: int = field(default_factory=lambda: _int("HISTORY_LIMIT", 40))

    def validate(self) -> None:
        missing = []
        if not self.telegram_token:
            missing.append("TELEGRAM_BOT_TOKEN")
        if not self.anthropic_api_key and not os.getenv("ANTHROPIC_AUTH_TOKEN"):
            # Anthropic SDK `ant auth login` profilini ham qabul qiladi, shuning
            # uchun bu qat'iy xato emas — faqat ogohlantirish darajasida tekshiramiz.
            pass
        if missing:
            raise SystemExit(
                "Quyidagi muhit o'zgaruvchilari to'ldirilmagan: "
                + ", ".join(missing)
                + "\n.env.example faylidan nusxa olib .env yarating."
            )


config = Config()
