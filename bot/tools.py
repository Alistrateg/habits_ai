"""Claude uchun toollar — foydalanuvchi holatini o'qish va yozish.

Har bir tool joriy foydalanuvchini `CURRENT_USER_ID` contextvar orqali topadi.
Shu sababli tool ta'riflari (schema) har so'rovda bir xil bo'ladi — bu prompt
cache uchun muhim, chunki toollar promptning eng boshida render qilinadi.
"""

from __future__ import annotations

import uuid
from contextvars import ContextVar
from datetime import date, timedelta
from typing import Any, Optional

from anthropic import beta_async_tool

from . import storage
from .storage import day_of, mutate, normalize_hhmm, today_key, valid_date

CURRENT_USER_ID: ContextVar[int] = ContextVar("current_user_id")

VALID_TONES = {"senpai", "quvnoq", "tinch"}


def _uid() -> int:
    return CURRENT_USER_ID.get()


@beta_async_tool
async def save_daily_tasks(tasks: list[str]) -> str:
    """Replace today's priority task list with the given tasks.

    This REPLACES the whole list — to add one task, pass the existing tasks plus
    the new one. Maximum 3 tasks; each must be concrete and finishable today.
    Tasks already marked done keep their done status if the text is unchanged.

    Args:
        tasks: Task descriptions in Uzbek, at most 3, each concrete and finishable.
    """
    cleaned = [t.strip() for t in tasks if t and t.strip()][:3]
    if not cleaned:
        return "Xato: kamida bitta vazifa kerak."

    def apply(user: dict[str, Any]) -> str:
        day = day_of(user)
        previous = {t.get("text"): bool(t.get("done")) for t in day.get("tasks") or []}
        day["tasks"] = [{"text": t, "done": previous.get(t, False)} for t in cleaned]
        storage.prune_old_days(user)
        return "Saqlandi: " + "; ".join(
            f"{i}) {t}" for i, t in enumerate(cleaned, 1)
        )

    return await mutate(_uid(), apply)


@beta_async_tool
async def complete_task(task_number: int) -> str:
    """Mark one of today's tasks as done.

    Args:
        task_number: 1-based position of the task in today's list.
    """

    def apply(user: dict[str, Any]) -> str:
        day = day_of(user)
        tasks = day.get("tasks") or []
        if not tasks:
            return "Xato: bugunga vazifa saqlanmagan."
        if not 1 <= task_number <= len(tasks):
            return f"Xato: {task_number}-vazifa yo'q. Jami {len(tasks)} ta vazifa bor."
        tasks[task_number - 1]["done"] = True
        done = sum(1 for t in tasks if t.get("done"))
        return (
            f"'{tasks[task_number - 1]['text']}' bajarildi deb belgilandi. "
            f"Jami {done}/{len(tasks)}."
        )

    return await mutate(_uid(), apply)


@beta_async_tool
async def log_wellbeing(
    mood: Optional[int] = None,
    stress: Optional[int] = None,
    sleep_hours: Optional[float] = None,
) -> str:
    """Record today's mood, stress level and/or hours slept.

    Pass only the values the user actually mentioned; leave the rest empty.

    Args:
        mood: Mood on a 1-10 scale, where 10 is best.
        stress: Stress on a 1-10 scale, where 10 is most stressed.
        sleep_hours: Hours slept last night, e.g. 7.5.
    """
    if mood is None and stress is None and sleep_hours is None:
        return "Xato: kamida bitta qiymat kerak."
    for name, value in (("mood", mood), ("stress", stress)):
        if value is not None and not 1 <= value <= 10:
            return f"Xato: {name} 1 dan 10 gacha bo'lishi kerak."
    if sleep_hours is not None and not 0 <= sleep_hours <= 24:
        return "Xato: uyqu 0 dan 24 soatgacha bo'lishi kerak."

    def apply(user: dict[str, Any]) -> str:
        day = day_of(user)
        saved = []
        if mood is not None:
            day["mood"] = mood
            saved.append(f"kayfiyat {mood}/10")
        if stress is not None:
            day["stress"] = stress
            saved.append(f"stress {stress}/10")
        if sleep_hours is not None:
            day["sleep_hours"] = sleep_hours
            saved.append(f"uyqu {sleep_hours} soat")
        return "Saqlandi: " + ", ".join(saved)

    return await mutate(_uid(), apply)


@beta_async_tool
async def track_habit(habit: str, stayed_clean: bool) -> str:
    """Record today's result for a habit the user is trying to quit or build.

    Increments the streak when the user stayed on track, resets it to 0 otherwise.
    Calling this twice for the same habit on the same day updates, not double-counts.

    Args:
        habit: Short habit name in Uzbek, e.g. "telefon", "chekish", "kech yotish".
        stayed_clean: True if the user stayed on track today, False if they slipped.
    """
    name = habit.strip().lower()
    if not name:
        return "Xato: odat nomi bo'sh."

    def apply(user: dict[str, Any]) -> str:
        habits = user.setdefault("habits", {})
        today = today_key(user)
        entry = habits.setdefault(name, {"streak": 0, "best": 0, "last_date": None})

        if entry.get("last_date") == today:
            # Bugun allaqachon yozilgan — qayta hisoblamaymiz, ustiga yozamiz.
            base = entry.get("streak_before_today", entry.get("streak", 0))
        else:
            base = entry.get("streak", 0)
            entry["streak_before_today"] = base
            yesterday = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
            if entry.get("last_date") not in (None, yesterday, today):
                base = 0
                entry["streak_before_today"] = 0

        entry["streak"] = base + 1 if stayed_clean else 0
        entry["last_date"] = today
        entry["best"] = max(entry.get("best", 0), entry["streak"])

        if stayed_clean:
            return f"'{name}' — seriya {entry['streak']} kun (rekord {entry['best']})."
        return f"'{name}' — bugun uzildi, seriya 0 dan boshlanadi. Rekord {entry['best']} kun."

    return await mutate(_uid(), apply)


@beta_async_tool
async def schedule_reminder(
    time_hhmm: str, message: str, day_offset: int = 0
) -> str:
    """Schedule a one-off reminder to be sent to the user at a specific local time.

    Only call this when a concrete time was agreed. A promise made in chat text
    alone will NOT be delivered — the reminder must be scheduled here.

    Args:
        time_hhmm: Local 24-hour time as "HH:MM", e.g. "14:25".
        message: The reminder text in Uzbek, written in your normal voice.
        day_offset: 0 for today, 1 for tomorrow, and so on. Maximum 30.
    """
    when = normalize_hhmm(time_hhmm)
    if when is None:
        return "Xato: vaqt formati 'HH:MM' bo'lishi kerak, masalan '14:25'."
    if not message.strip():
        return "Xato: eslatma matni bo'sh."
    if not 0 <= day_offset <= 30:
        return "Xato: day_offset 0 dan 30 gacha bo'lishi kerak."

    def apply(user: dict[str, Any]) -> str:
        target = (
            date.fromisoformat(today_key(user)) + timedelta(days=day_offset)
        ).isoformat()
        now = storage.user_now(user)
        if target == now.date().isoformat() and when <= now.strftime("%H:%M"):
            return (
                f"Xato: {when} allaqachon o'tib ketdi (hozir "
                f"{now.strftime('%H:%M')}). Kechroq vaqt yoki day_offset=1 tanla."
            )
        reminders = user.setdefault("reminders", [])
        reminders[:] = [r for r in reminders if not r.get("sent")][-49:]
        reminders.append(
            {
                "id": uuid.uuid4().hex[:8],
                "date": target,
                "time": when,
                "message": message.strip(),
                "sent": False,
            }
        )
        return f"Eslatma qo'yildi: {target} {when} — {message.strip()}"

    return await mutate(_uid(), apply)


@beta_async_tool
async def cancel_reminder(time_hhmm: str, day_offset: int = 0) -> str:
    """Cancel a pending one-off reminder at the given local date and time.

    Args:
        time_hhmm: Local 24-hour time of the reminder to cancel, as "HH:MM".
        day_offset: 0 for today, 1 for tomorrow, and so on.
    """
    when = normalize_hhmm(time_hhmm)
    if when is None:
        return "Xato: vaqt formati 'HH:MM' bo'lishi kerak."

    def apply(user: dict[str, Any]) -> str:
        target = (
            date.fromisoformat(today_key(user)) + timedelta(days=day_offset)
        ).isoformat()
        reminders = user.setdefault("reminders", [])
        before = len(reminders)
        reminders[:] = [
            r
            for r in reminders
            if not (r.get("date") == target and r.get("time") == when and not r.get("sent"))
        ]
        if len(reminders) == before:
            return f"Xato: {target} {when} da kutilayotgan eslatma topilmadi."
        return f"{target} {when} dagi eslatma o'chirildi."

    return await mutate(_uid(), apply)


@beta_async_tool
async def update_settings(
    assistant_name: Optional[str] = None,
    tone: Optional[str] = None,
    timezone: Optional[str] = None,
    morning_time: Optional[str] = None,
    evening_time: Optional[str] = None,
    breakfast_time: Optional[str] = None,
    lunch_time: Optional[str] = None,
    dinner_time: Optional[str] = None,
    reminders_enabled: Optional[bool] = None,
) -> str:
    """Persist the user's preferences. Call this as soon as something is agreed.

    Settings are read from storage on every turn, not from chat history, so an
    agreement that is not saved here will be forgotten.

    Args:
        assistant_name: The name the user chose for you, e.g. "Aki".
        tone: One of "senpai", "quvnoq", "tinch".
        timezone: IANA timezone name, e.g. "Asia/Tashkent".
        morning_time: Local "HH:MM" for the morning check-in.
        evening_time: Local "HH:MM" for the end-of-day review.
        breakfast_time: Local "HH:MM" for the breakfast reminder.
        lunch_time: Local "HH:MM" for the lunch reminder.
        dinner_time: Local "HH:MM" for the dinner reminder.
        reminders_enabled: False turns off all scheduled reminders.
    """
    raw_times = {
        "morning": morning_time,
        "evening": evening_time,
        "breakfast": breakfast_time,
        "lunch": lunch_time,
        "dinner": dinner_time,
    }
    times: dict[str, str | None] = {}
    for key, value in raw_times.items():
        if value is None:
            times[key] = None
            continue
        normalized = normalize_hhmm(value)
        if normalized is None:
            return f"Xato: {key} vaqti 'HH:MM' formatida bo'lishi kerak."
        times[key] = normalized
    if tone is not None and tone.strip().lower() not in VALID_TONES:
        return "Xato: ohang 'senpai', 'quvnoq' yoki 'tinch' bo'lishi kerak."
    if timezone is not None:
        try:
            storage.ZoneInfo(timezone)
        except Exception:
            return f"Xato: '{timezone}' — noto'g'ri vaqt mintaqasi nomi."

    def apply(user: dict[str, Any]) -> str:
        profile = user.setdefault("profile", {})
        settings = user.setdefault("settings", {})
        changed = []
        if assistant_name is not None and assistant_name.strip():
            profile["assistant_name"] = assistant_name.strip()[:40]
            changed.append(f"ism = {profile['assistant_name']}")
        if tone is not None:
            profile["tone"] = tone.strip().lower()
            changed.append(f"ohang = {profile['tone']}")
        if timezone is not None:
            profile["tz"] = timezone
            changed.append(f"vaqt mintaqasi = {timezone}")
        for key, value in times.items():
            if value is not None:
                settings[key] = value
                changed.append(f"{key} = {value}")
        if reminders_enabled is not None:
            settings["reminders_enabled"] = reminders_enabled
            changed.append(
                "eslatmalar = " + ("yoqilgan" if reminders_enabled else "o'chirilgan")
            )
        if profile.get("assistant_name") and profile.get("tone"):
            profile["onboarded"] = True
        if not changed:
            return "Hech narsa o'zgarmadi."
        return "Sozlandi: " + ", ".join(changed)

    return await mutate(_uid(), apply)


@beta_async_tool
async def get_recent_days(days: int = 7) -> str:
    """Read the user's recent daily records to spot patterns.

    Use this when the user asks about trends, or when you want to check whether a
    problem (lost evenings, poor sleep, repeated unfinished tasks) is recurring.

    Args:
        days: How many recent days to read, 1 to 30.
    """
    count = max(1, min(int(days), 30))

    def apply(user: dict[str, Any]) -> str:
        today = date.fromisoformat(today_key(user))
        stored = user.get("days", {})
        lines = []
        for offset in range(count):
            key = (today - timedelta(days=offset)).isoformat()
            record = stored.get(key)
            if not record:
                continue
            tasks = record.get("tasks") or []
            done = sum(1 for t in tasks if t.get("done"))
            parts = [f"{key}: vazifa {done}/{len(tasks)}"]
            if tasks:
                parts.append(
                    "["
                    + "; ".join(
                        ("✓ " if t.get("done") else "✗ ") + str(t.get("text", ""))
                        for t in tasks
                    )
                    + "]"
                )
            if record.get("mood") is not None:
                parts.append(f"kayfiyat {record['mood']}")
            if record.get("stress") is not None:
                parts.append(f"stress {record['stress']}")
            if record.get("sleep_hours") is not None:
                parts.append(f"uyqu {record['sleep_hours']}s")
            lines.append(", ".join(parts))

        habits = user.get("habits") or {}
        if habits:
            lines.append(
                "Odatlar: "
                + "; ".join(
                    f"{n} seriya {h.get('streak', 0)} (rekord {h.get('best', 0)})"
                    for n, h in habits.items()
                )
            )
        if not lines:
            return "Hali saqlangan kunlik yozuv yo'q."
        return "\n".join(lines)

    return await mutate(_uid(), apply)


TOOLS = [
    save_daily_tasks,
    complete_task,
    log_wellbeing,
    track_habit,
    schedule_reminder,
    cancel_reminder,
    update_settings,
    get_recent_days,
]

__all__ = ["TOOLS", "CURRENT_USER_ID", "valid_date"]
