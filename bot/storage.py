"""JSON faylga asoslangan oddiy saqlash qatlami.

Butun holat bitta JSON faylda turadi. Yozish atomik (tmp + rename) va
asyncio.Lock bilan himoyalangan, shuning uchun bir vaqtda kelgan
xabarlar bir-birining yozuvini yo'q qilmaydi.
"""

from __future__ import annotations

import asyncio
import json
import os
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .config import config

_LOCK = asyncio.Lock()
_CACHE: dict[str, Any] | None = None

DEFAULT_SETTINGS: dict[str, Any] = {
    "morning": "08:00",
    "evening": "21:30",
    "breakfast": "08:30",
    "lunch": "13:00",
    "dinner": "19:00",
    "reminders_enabled": True,
}


def _empty_db() -> dict[str, Any]:
    return {"version": 1, "users": {}}


def _load_from_disk() -> dict[str, Any]:
    path: Path = config.data_file
    if not path.exists():
        return _empty_db()
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (json.JSONDecodeError, OSError):
        # Buzilgan faylni yo'qotmaymiz — nusxasini saqlab, toza baza bilan boshlaymiz.
        try:
            path.replace(path.with_suffix(path.suffix + ".bak"))
        except OSError:
            pass
        return _empty_db()
    if not isinstance(data, dict) or "users" not in data:
        return _empty_db()
    return data


def _write_to_disk(data: dict[str, Any]) -> None:
    path: Path = config.data_file
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.flush()
        os.fsync(fh.fileno())
    tmp.replace(path)


def _db() -> dict[str, Any]:
    global _CACHE
    if _CACHE is None:
        _CACHE = _load_from_disk()
    return _CACHE


def _flush() -> None:
    if _CACHE is not None:
        _write_to_disk(_CACHE)


def _blank_user() -> dict[str, Any]:
    return {
        "profile": {
            "assistant_name": None,
            "tone": None,
            "tz": config.default_tz,
            "onboarded": False,
        },
        "settings": dict(DEFAULT_SETTINGS),
        "days": {},
        "habits": {},
        "reminders": [],
        "history": [],
        "fired": {},
    }


def _blank_day() -> dict[str, Any]:
    return {
        "tasks": [],
        "mood": None,
        "stress": None,
        "sleep_hours": None,
        "notes": [],
    }


# --- vaqt yordamchilari -------------------------------------------------


def user_tz(user: dict[str, Any]) -> ZoneInfo:
    name = (user.get("profile") or {}).get("tz") or config.default_tz
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def user_now(user: dict[str, Any]) -> datetime:
    return datetime.now(user_tz(user))


def today_key(user: dict[str, Any]) -> str:
    return user_now(user).date().isoformat()


def normalize_hhmm(value: str) -> str | None:
    """'8:00' -> '08:00'. Noto'g'ri bo'lsa None.

    Nol bilan to'ldirish majburiy: scheduler mahalliy vaqtni doim
    `%H:%M` (nol bilan) formatida hosil qiladi, shuning uchun '8:00'
    saqlansa eslatma hech qachon ishlamaydi.
    """
    if not isinstance(value, str):
        return None
    parts = value.strip().split(":")
    if len(parts) != 2:
        return None
    try:
        hh, mm = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return None
    return f"{hh:02d}:{mm:02d}"


def valid_hhmm(value: str) -> bool:
    return normalize_hhmm(value) is not None


def valid_date(value: str) -> bool:
    try:
        date.fromisoformat(value)
        return True
    except (ValueError, TypeError):
        return False


# --- ommaviy API --------------------------------------------------------


async def get_user(user_id: int) -> dict[str, Any]:
    """Foydalanuvchi yozuvini qaytaradi (bo'lmasa yaratadi)."""
    async with _LOCK:
        db = _db()
        key = str(user_id)
        if key not in db["users"]:
            db["users"][key] = _blank_user()
            _flush()
        user = db["users"][key]
        # Eski yozuvlarga yangi maydonlarni qo'shib qo'yamiz.
        for field_name, default in _blank_user().items():
            user.setdefault(field_name, default)
        for skey, sval in DEFAULT_SETTINGS.items():
            user["settings"].setdefault(skey, sval)
        return user


async def all_user_ids() -> list[int]:
    async with _LOCK:
        db = _db()
        out = []
        for key in db["users"]:
            try:
                out.append(int(key))
            except ValueError:
                continue
        return out


async def mutate(user_id: int, fn) -> Any:
    """`fn(user)` ni lock ostida bajarib, natijani diskka yozadi."""
    async with _LOCK:
        db = _db()
        key = str(user_id)
        if key not in db["users"]:
            db["users"][key] = _blank_user()
        user = db["users"][key]
        for field_name, default in _blank_user().items():
            user.setdefault(field_name, default)
        for skey, sval in DEFAULT_SETTINGS.items():
            user["settings"].setdefault(skey, sval)
        result = fn(user)
        _flush()
        return result


def day_of(user: dict[str, Any], day: str | None = None) -> dict[str, Any]:
    """Berilgan kun yozuvini qaytaradi (bo'lmasa yaratadi)."""
    key = day or today_key(user)
    days = user.setdefault("days", {})
    if key not in days:
        days[key] = _blank_day()
    else:
        for field_name, default in _blank_day().items():
            days[key].setdefault(field_name, default)
    return days[key]


def trim_history(user: dict[str, Any]) -> None:
    limit = max(4, config.history_limit)
    history = user.get("history", [])
    if len(history) > limit:
        # Birinchi xabar doim "user" bo'lishi shart.
        history = history[-limit:]
        while history and history[0].get("role") != "user":
            history.pop(0)
        user["history"] = history


def prune_old_days(user: dict[str, Any], keep: int = 120) -> None:
    days = user.get("days", {})
    if len(days) <= keep:
        return
    for key in sorted(days)[: len(days) - keep]:
        days.pop(key, None)
