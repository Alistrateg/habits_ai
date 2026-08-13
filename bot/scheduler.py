"""Eslatmalar rejalashtiruvchisi.

Har daqiqada bir marta ishga tushib, har bir foydalanuvchining mahalliy
vaqtini tekshiradi. Shu sababli har xil vaqt mintaqasidagi foydalanuvchilar
uchun alohida cron job kerak emas.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from aiogram import Bot

from . import storage
from .brain import respond
from .storage import all_user_ids, get_user, mutate, today_key, user_now

log = logging.getLogger(__name__)

TICK_SECONDS = 60

# Har bir kunlik trigger uchun: sozlama kaliti -> modelga beriladigan ko'rsatma.
DAILY_TRIGGERS: dict[str, str] = {
    "morning": (
        "Ertalabki eslatma vaqti keldi. Qisqa salomlash, uyqu haqida bitta savol "
        "ber va bugungi 3 ta ustuvor vazifani birga aniqlashni taklif qil. "
        "Vazifalar kelishilgach save_daily_tasks chaqir."
    ),
    "breakfast": "Nonushta vaqti. Juda qisqa (1-2 jumla) eslatma ber, suv ichishni ham esla.",
    "lunch": "Tushlik vaqti. Juda qisqa eslatma ber va vazifalar qanday ketayotganini so'ra.",
    "dinner": "Kechki ovqat vaqti. Juda qisqa eslatma ber.",
    "evening": (
        "Kun yakuni vaqti keldi. Joriy holatdagi vazifalardan nechtasi bajarilganini "
        "ko'r va kun yakunini boshla: farq nima uchun bo'ldi, kayfiyat va stress "
        "1-10, ertangi kunga bitta fikr. Ayblama."
    ),
}

FALLBACK_TEXTS: dict[str, str] = {
    "morning": "Xayrli tong! ☀️ Bugungi 3 ta asosiy vazifani belgilaymizmi?",
    "breakfast": "Nonushta vaqti bo'ldi. Ovqatlanishni unutmang, suv ham iching. 🍵",
    "lunch": "Tushlik vaqti! Bir tanaffus qiling. 🍲",
    "dinner": "Kechki ovqat vaqti. 🌙",
    "evening": "Kun yakuni. Bugungi vazifalardan nechtasi bajarildi?",
}


def _split(text: str, limit: int = 4000) -> list[str]:
    """Telegram 4096 belgi cheklovi uchun matnni bo'lish."""
    text = text.strip()
    if len(text) <= limit:
        return [text] if text else []
    chunks: list[str] = []
    while text:
        if len(text) <= limit:
            chunks.append(text)
            break
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = text.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        chunks.append(text[:cut].strip())
        text = text[cut:].strip()
    return [c for c in chunks if c]


async def send(bot: Bot, chat_id: int, text: str) -> None:
    for chunk in _split(text):
        try:
            await bot.send_message(chat_id, chunk)
        except Exception as exc:  # bloklangan bot, o'chirilgan chat va h.k.
            log.warning("Xabar yuborilmadi (%s): %s", chat_id, exc)
            return


async def _fire(bot: Bot, user_id: int, user: dict[str, Any], note: str, fallback: str) -> None:
    try:
        text = await respond(
            user_id,
            user,
            "(tizim eslatmasi)",
            system_note=note,
            persist=True,
        )
    except Exception:
        log.exception("Eslatma matnini yaratib bo'lmadi")
        text = fallback
    await send(bot, user_id, text or fallback)


async def _check_user(bot: Bot, user_id: int) -> None:
    user = await get_user(user_id)
    if not user.get("profile", {}).get("onboarded"):
        return

    now = user_now(user)
    hhmm = now.strftime("%H:%M")
    today = today_key(user)
    settings = user.get("settings", {})

    # --- kunlik triggerlar ---
    if settings.get("reminders_enabled", True):
        for key, note in DAILY_TRIGGERS.items():
            if settings.get(key) != hhmm:
                continue

            def claim(u: dict[str, Any], _k=key, _t=today) -> bool:
                fired = u.setdefault("fired", {})
                if fired.get(_k) == _t:
                    return False
                fired[_k] = _t
                return True

            if await mutate(user_id, claim):
                await _fire(bot, user_id, user, note, FALLBACK_TEXTS[key])
                user = await get_user(user_id)

    # --- bir martalik eslatmalar (reminders_enabled'dan qat'i nazar) ---
    def claim_due(u: dict[str, Any]) -> list[dict[str, Any]]:
        due = []
        for item in u.get("reminders", []):
            if item.get("sent"):
                continue
            if item.get("date") == today and item.get("time", "") <= hhmm:
                item["sent"] = True
                due.append(dict(item))
            elif item.get("date", "") < today:
                # O'tkazib yuborilgan eslatma — jimgina yopamiz.
                item["sent"] = True
        return due

    for item in await mutate(user_id, claim_due):
        await send(bot, user_id, f"⏰ {item.get('message', '')}")


async def tick(bot: Bot) -> None:
    for user_id in await all_user_ids():
        try:
            await _check_user(bot, user_id)
        except Exception:
            log.exception("Foydalanuvchi %s uchun tekshiruv xatosi", user_id)


async def run(bot: Bot) -> None:
    """Doimiy ishlaydigan tsikl — daqiqa boshiga tekislangan."""
    log.info("Eslatmalar rejalashtiruvchisi ishga tushdi")
    while True:
        started = asyncio.get_running_loop().time()
        try:
            await tick(bot)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Scheduler tick xatosi")
        elapsed = asyncio.get_running_loop().time() - started
        await asyncio.sleep(max(5.0, TICK_SECONDS - elapsed))


__all__ = ["run", "send", "_split", "storage"]
