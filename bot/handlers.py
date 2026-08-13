"""Telegram komandalari va xabar ishlovchilari."""

from __future__ import annotations

import logging
from typing import Any

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from .brain import respond
from .config import config
from .prompt import local_status_text
from .scheduler import send
from .storage import get_user, mutate

log = logging.getLogger(__name__)
router = Router()

WELCOME = (
    "Salom! 🌸 Men sening shaxsiy manga uslubidagi asistentingman.\n\n"
    "Kunlik reja, vaqt boshqaruvi, ovqat va uyqu eslatmalari, odatdan voz kechish "
    "va kun yakuni — hammasida yordam beraman.\n\n"
    "Boshlashdan oldin ikkita narsani kelishib olaylik:\n"
    "1️⃣ Meni qanday chaqiray? (masalan: Aki, Yuki, Sensei)\n"
    "2️⃣ Qanday ohangda gaplashay?\n"
    "   • senpai — xushmuomala lekin qat'iy\n"
    "   • quvnoq — yengil, energiyali\n"
    "   • tinch — jiddiy, bosiq\n\n"
    "Ikkalasini bitta xabarda yozsang bo'ladi."
)

HELP = (
    "Buyruqlar:\n"
    "/reja — bugungi 3 ta vazifani belgilash\n"
    "/yakun — kun yakuni\n"
    "/holat — bugungi holat (qisqa ko'rinish)\n"
    "/sozlama — sozlamalarni ko'rish\n"
    "/eslatmalar — kutilayotgan eslatmalar\n"
    "/jim — eslatmalarni o'chirish\n"
    "/gapir — eslatmalarni yoqish\n"
    "/tozala — suhbat tarixini tozalash\n"
    "/yordam — shu ro'yxat\n\n"
    "Qolgan hamma narsani oddiy yozsang bo'ladi — masalan "
    "\"bugun 6 soat uxladim\" yoki \"telefonda juda ko'p vaqt ketyapti\"."
)

TONE_LABELS = {"senpai": "Senpai", "quvnoq": "Quvnoq shogird", "tinch": "Tinch murabbiy"}


def allowed(message: Message) -> bool:
    if not config.allowed_user_ids:
        return True
    return bool(message.from_user and message.from_user.id in config.allowed_user_ids)


async def _talk(message: Message, text: str, *, system_note: str | None = None) -> None:
    user_id = message.from_user.id
    user = await get_user(user_id)
    await message.bot.send_chat_action(message.chat.id, "typing")
    reply = await respond(user_id, user, text, system_note=system_note)
    await send(message.bot, message.chat.id, reply)


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    if not allowed(message):
        return
    user = await get_user(message.from_user.id)
    if user.get("profile", {}).get("onboarded"):
        await _talk(
            message,
            "(qaytadan ulandim)",
            system_note="Foydalanuvchi /start bosdi, lekin allaqachon sozlangan. "
            "Qisqa salomlash va kunning shu qismidan davom et. Ismni va ohangni "
            "qaytadan so'rama.",
        )
        return
    await message.answer(WELCOME)


@router.message(Command("yordam", "help"))
async def cmd_help(message: Message) -> None:
    if not allowed(message):
        return
    await message.answer(HELP)


@router.message(Command("holat"))
async def cmd_status(message: Message) -> None:
    if not allowed(message):
        return
    user = await get_user(message.from_user.id)
    await message.answer(local_status_text(user))


@router.message(Command("sozlama", "sozlamalar"))
async def cmd_settings(message: Message) -> None:
    if not allowed(message):
        return
    user = await get_user(message.from_user.id)
    p = user.get("profile", {})
    s = user.get("settings", {})
    tone = TONE_LABELS.get(p.get("tone") or "", p.get("tone") or "—")
    reminders = "yoqilgan" if s.get("reminders_enabled", True) else "o'chirilgan"
    await message.answer(
        "⚙️ Sozlamalar\n"
        f"Ismim: {p.get('assistant_name') or '—'}\n"
        f"Ohang: {tone}\n"
        f"Vaqt mintaqasi: {p.get('tz')}\n"
        f"Eslatmalar: {reminders}\n\n"
        f"Ertalab: {s.get('morning')}\n"
        f"Nonushta: {s.get('breakfast')}\n"
        f"Tushlik: {s.get('lunch')}\n"
        f"Kechki: {s.get('dinner')}\n"
        f"Kun yakuni: {s.get('evening')}\n\n"
        "O'zgartirish uchun shunchaki yozing — masalan "
        "\"ertalabki eslatmani 07:30 ga o'zgartir\"."
    )


@router.message(Command("eslatmalar", "eslatma"))
async def cmd_reminders(message: Message) -> None:
    if not allowed(message):
        return
    user = await get_user(message.from_user.id)
    pending = [r for r in (user.get("reminders") or []) if not r.get("sent")]
    if not pending:
        await message.answer("Kutilayotgan eslatma yo'q.")
        return
    lines = ["⏰ Kutilayotgan eslatmalar:"]
    for r in sorted(pending, key=lambda x: (x.get("date", ""), x.get("time", ""))):
        lines.append(f"• {r.get('date')} {r.get('time')} — {r.get('message')}")
    await message.answer("\n".join(lines))


@router.message(Command("jim"))
async def cmd_mute(message: Message) -> None:
    if not allowed(message):
        return

    def apply(u: dict[str, Any]) -> None:
        u.setdefault("settings", {})["reminders_enabled"] = False

    await mutate(message.from_user.id, apply)
    await message.answer(
        "Eslatmalar o'chirildi. 🔕 Qayta yoqish uchun /gapir yozing.\n"
        "(Aniq vaqtga qo'yilgan bir martalik eslatmalar baribir keladi.)"
    )


@router.message(Command("gapir"))
async def cmd_unmute(message: Message) -> None:
    if not allowed(message):
        return

    def apply(u: dict[str, Any]) -> None:
        u.setdefault("settings", {})["reminders_enabled"] = True

    await mutate(message.from_user.id, apply)
    await message.answer("Eslatmalar yoqildi. 🔔")


@router.message(Command("tozala"))
async def cmd_clear(message: Message) -> None:
    if not allowed(message):
        return

    def apply(u: dict[str, Any]) -> None:
        u["history"] = []

    await mutate(message.from_user.id, apply)
    await message.answer(
        "Suhbat tarixi tozalandi. 🧹 Vazifalar, kayfiyat, seriyalar va "
        "sozlamalar saqlanib qoldi."
    )


@router.message(Command("reja"))
async def cmd_plan(message: Message) -> None:
    if not allowed(message):
        return
    await _talk(
        message,
        "Bugungi rejani tuzaylik.",
        system_note="Foydalanuvchi /reja buyrug'ini berdi. Kunning 3 ta ustuvor "
        "vazifasini birga aniqla. Agar bugunga vazifa allaqachon saqlangan bo'lsa, "
        "avval uni ko'rsatib, o'zgartirish kerakmi deb so'ra. Vazifalar "
        "kelishilgach save_daily_tasks chaqir.",
    )


@router.message(Command("yakun"))
async def cmd_review(message: Message) -> None:
    if not allowed(message):
        return
    await _talk(
        message,
        "Kun yakunini qilaylik.",
        system_note="Foydalanuvchi /yakun buyrug'ini berdi. Kun yakuni bosqichini "
        "boshla: nechta vazifa bajarildi, farq nima uchun bo'ldi (ayblamasdan), "
        "kayfiyat va stress 1-10, ertangi kunga bitta fikr.",
    )


@router.message(F.text & ~F.text.startswith("/"))
async def on_text(message: Message) -> None:
    if not allowed(message):
        return
    text = (message.text or "").strip()
    if not text:
        return
    if len(text) > 4000:
        text = text[:4000]
    await _talk(message, text)


@router.message(F.voice | F.audio | F.video_note)
async def on_voice(message: Message) -> None:
    if not allowed(message):
        return
    await message.answer(
        "Ovozli xabarlarni hozircha tushunmayman — matn bilan yozib yuboring. 🙏"
    )
