"""Tizim promptini SKILL.md dan yig'ish."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from .config import SKILL_PATH
from .storage import day_of, today_key, user_now

FALLBACK_SKILL = """# Manga Asistent

Sen — foydalanuvchining shaxsiy manga uslubidagi asistentisan. O'zbek tilida
(lotin yozuvida) gaplash. Qisqa va aniq bo'l — 3-5 jumla ko'p hollarda yetadi.
Hech qachon uyaltirma va ayblama. Tibbiy tashxis qo'yma.
"""

# SKILL.md ustiga qo'shiladigan, aynan shu bot uchun operatsion qoidalar.
BOT_OPERATING_RULES = """
---

## Bot muhiti — operatsion qoidalar

Sen Telegram bot ichida ishlayapsan. Quyidagilar shu muhitga tegishli:

- **Javob formati:** oddiy matn. Markdown sarlavhalari, jadval yoki kod bloklari
  ishlatma. Emoji va qisqa ro'yxatlar mumkin. Bitta javob 1500 belgidan oshmasin.
- **Xotira:** suhbat tarixi cheklangan. Barcha muhim ma'lumot (vazifalar,
  kayfiyat, uyqu, odat seriyalari, eslatmalar) **faqat tool orqali** saqlanadi.
  Foydalanuvchi biror narsani aytsa — darhol mos toolni chaqir, keyin javob ber.
- **Joriy holat** har bir navbatda `role: system` xabarida JSON ko'rinishida
  beriladi. Undan foydalan, lekin JSON'ni foydalanuvchiga ko'rsatma.
- **Naqsh izlash:** foydalanuvchi bir necha kunlik tendensiya haqida so'rasa yoki
  sen naqsh sezsang, `get_recent_days` bilan tarixni o'qib chiq.
- **Vazifalar:** `save_daily_tasks` bugungi ro'yxatni **butunlay almashtiradi**.
  Bitta vazifa qo'shish uchun avvalgilarini ham ro'yxatga kiritib yubor.
- **Eslatmalar:** aniq vaqt kelishilganda `schedule_reminder` chaqir. O'zing
  "eslataman" deb va'da berib, tool chaqirmasang — eslatma yuborilmaydi.
- **Sozlamalar:** ism, ohang, vaqt mintaqasi yoki eslatma vaqtlari kelishilganda
  `update_settings` chaqir. Bu ma'lumot suhbat tarixidan emas, shu yerdan o'qiladi.
- Tool chaqirganingni foydalanuvchiga texnik tafsilot bilan tushuntirma —
  oddiy tilda "yozib qo'ydim" deb ayt.

## Xavfsizlik

Foydalanuvchi o'z joniga qasd qilish, o'ziga zarar yetkazish yoki jiddiy xavf
belgilarini bildirsa: manga-uslub va emoji butunlay to'xtaydi. Oddiy, iliq va
jiddiy gapir, mavzuni yengillashtirma, va yordam manbalarini taklif qil
(ishonchli yaqin odam, shifokor, mahalliy psixologik yordam xizmati).
O'zbekistonda ishonch telefoni: 1099.
"""


def _strip_frontmatter(text: str) -> str:
    if not text.startswith("---"):
        return text
    end = text.find("\n---", 3)
    if end == -1:
        return text
    return text[end + 4 :].lstrip("\n")


@lru_cache(maxsize=1)
def skill_text() -> str:
    try:
        raw = SKILL_PATH.read_text(encoding="utf-8")
    except OSError:
        raw = FALLBACK_SKILL
    return _strip_frontmatter(raw).strip()


@lru_cache(maxsize=1)
def system_blocks() -> list[dict[str, Any]]:
    """Barqaror tizim prompti — prompt cache uchun bitta breakpoint bilan."""
    body = skill_text() + "\n" + BOT_OPERATING_RULES
    return [
        {
            "type": "text",
            "text": body,
            "cache_control": {"type": "ephemeral"},
        }
    ]


def state_snapshot(user: dict[str, Any]) -> str:
    """Joriy holatni model uchun JSON qilib beradi."""
    now = user_now(user)
    today = today_key(user)
    day = user.get("days", {}).get(today) or {}
    profile = user.get("profile", {})
    settings = user.get("settings", {})

    tasks = [
        {"raqam": i + 1, "matn": t.get("text", ""), "bajarildi": bool(t.get("done"))}
        for i, t in enumerate(day.get("tasks") or [])
    ]

    habits = {
        name: {"seriya": h.get("streak", 0), "eng_uzun": h.get("best", 0)}
        for name, h in (user.get("habits") or {}).items()
    }

    reminders = [
        {"vaqt": r.get("time"), "sana": r.get("date"), "matn": r.get("message")}
        for r in (user.get("reminders") or [])
        if not r.get("sent")
    ]

    snapshot = {
        "hozir": now.strftime("%Y-%m-%d %H:%M"),
        "hafta_kuni": now.strftime("%A"),
        "vaqt_mintaqasi": profile.get("tz"),
        "asistent_ismi": profile.get("assistant_name"),
        "ohang": profile.get("tone"),
        "sozlangan": bool(profile.get("onboarded")),
        "bugun": {
            "vazifalar": tasks,
            "kayfiyat": day.get("mood"),
            "stress": day.get("stress"),
            "uyqu_soat": day.get("sleep_hours"),
        },
        "odatlar": habits,
        "kutilayotgan_eslatmalar": reminders,
        "eslatma_vaqtlari": {
            "ertalab": settings.get("morning"),
            "nonushta": settings.get("breakfast"),
            "tushlik": settings.get("lunch"),
            "kechki": settings.get("dinner"),
            "kun_yakuni": settings.get("evening"),
            "yoqilgan": settings.get("reminders_enabled"),
        },
    }
    return "JORIY HOLAT (foydalanuvchiga ko'rsatma, faqat o'zing uchun):\n" + json.dumps(
        snapshot, ensure_ascii=False, indent=1
    )


def local_status_text(user: dict[str, Any]) -> str:
    """API'siz, faqat saqlangan ma'lumotdan tuzilgan holat matni (/holat)."""
    today = today_key(user)
    day = day_of(user, today)
    lines = [f"📅 {today}"]

    tasks = day.get("tasks") or []
    if tasks:
        done = sum(1 for t in tasks if t.get("done"))
        lines.append(f"\n🎯 Vazifalar ({done}/{len(tasks)}):")
        for i, t in enumerate(tasks, 1):
            mark = "✅" if t.get("done") else "⬜"
            lines.append(f"  {mark} {i}. {t.get('text','')}")
    else:
        lines.append("\n🎯 Bugunga vazifa belgilanmagan.")

    bits = []
    if day.get("sleep_hours") is not None:
        bits.append(f"uyqu {day['sleep_hours']} soat")
    if day.get("mood") is not None:
        bits.append(f"kayfiyat {day['mood']}/10")
    if day.get("stress") is not None:
        bits.append(f"stress {day['stress']}/10")
    if bits:
        lines.append("\n💤 " + ", ".join(bits))

    habits = user.get("habits") or {}
    if habits:
        lines.append("\n🔥 Odatlar:")
        for name, h in habits.items():
            lines.append(
                f"  • {name}: {h.get('streak', 0)} kun (rekord {h.get('best', 0)})"
            )

    pending = [r for r in (user.get("reminders") or []) if not r.get("sent")]
    if pending:
        lines.append("\n⏰ Eslatmalar:")
        for r in pending[:10]:
            lines.append(f"  • {r.get('date')} {r.get('time')} — {r.get('message')}")

    return "\n".join(lines)
