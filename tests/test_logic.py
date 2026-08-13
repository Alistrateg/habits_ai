"""API kalitisiz ishlaydigan mantiq testlari.

    python -m tests.test_logic
"""

from __future__ import annotations

import asyncio
import os
import pathlib
import tempfile

os.environ.setdefault("ANTHROPIC_API_KEY", "test")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test")

from bot import prompt, storage, tools  # noqa: E402
from bot.scheduler import _split  # noqa: E402

UID = 424242


def _use_temp_db() -> None:
    tmp = pathlib.Path(tempfile.mkdtemp()) / "test-data.json"
    object.__setattr__(storage.config, "data_file", tmp)
    storage._CACHE = None


async def run() -> None:
    _use_temp_db()
    tools.CURRENT_USER_ID.set(UID)

    # --- sozlamalar ---
    assert "Aki" in await tools.update_settings(assistant_name="Aki", tone="senpai")
    assert "Xato" in await tools.update_settings(tone="noaniq")
    assert "Xato" in await tools.update_settings(morning_time="25:00")
    assert "Xato" in await tools.update_settings(morning_time="ertalab")
    assert "Xato" in await tools.update_settings(timezone="Mars/Olympus")

    # Nol bilan to'ldirish: scheduler doim '%H:%M' bilan solishtiradi, shuning
    # uchun '8:00' saqlansa eslatma hech qachon ishlamaydi.
    await tools.update_settings(morning_time="8:05", dinner_time="9:0")
    settings = (await storage.get_user(UID))["settings"]
    assert settings["morning"] == "08:05", settings["morning"]
    assert settings["dinner"] == "09:00", settings["dinner"]
    assert storage.normalize_hhmm("23:59") == "23:59"
    assert storage.normalize_hhmm("24:00") is None

    user = await storage.get_user(UID)
    assert user["profile"]["onboarded"] is True

    # --- vazifalar ---
    await tools.save_daily_tasks(["A", "B", "C", "D"])  # 4-si kesiladi
    day = storage.day_of(await storage.get_user(UID))
    assert len(day["tasks"]) == 3, day["tasks"]

    assert "bajarildi" in await tools.complete_task(2)
    assert "Xato" in await tools.complete_task(7)
    assert "Xato" in await tools.save_daily_tasks([])

    # bajarilgan holat matn o'zgarmasa saqlanadi
    await tools.save_daily_tasks(["A", "B", "C"])
    day = storage.day_of(await storage.get_user(UID))
    assert day["tasks"][1]["done"] is True, "bajarilgan belgi yo'qoldi"

    # --- kayfiyat ---
    assert "Saqlandi" in await tools.log_wellbeing(mood=7, stress=3, sleep_hours=6.5)
    assert "Xato" in await tools.log_wellbeing(mood=0)
    assert "Xato" in await tools.log_wellbeing(sleep_hours=30)
    assert "Xato" in await tools.log_wellbeing()

    # --- odat seriyalari ---
    await tools.track_habit("telefon", True)
    first = (await storage.get_user(UID))["habits"]["telefon"]["streak"]
    await tools.track_habit("telefon", True)  # o'sha kun -> oshmasligi kerak
    second = (await storage.get_user(UID))["habits"]["telefon"]["streak"]
    assert first == second == 1, (first, second)
    await tools.track_habit("telefon", False)
    entry = (await storage.get_user(UID))["habits"]["telefon"]
    assert entry["streak"] == 0 and entry["best"] == 1, entry

    # --- eslatmalar ---
    # day_offset=1 — test soatning qaysi paytida ishga tushishidan qat'i nazar.
    assert "qo'yildi" in await tools.schedule_reminder("14:30", "Suv ich", day_offset=1)
    assert "Xato" in await tools.schedule_reminder("aa:bb", "x", day_offset=1)
    assert "Xato" in await tools.schedule_reminder("14:30", "", day_offset=1)
    assert "Xato" in await tools.schedule_reminder("14:30", "x", day_offset=99)
    assert "o'chirildi" in await tools.cancel_reminder("14:30", day_offset=1)
    assert "Xato" in await tools.cancel_reminder("14:30", day_offset=1)
    # o'tib ketgan vaqt rad etilishi kerak
    assert "o'tib ketdi" in await tools.schedule_reminder("00:00", "kech", day_offset=0)

    # --- tarix o'qish ---
    recent = await tools.get_recent_days(7)
    assert "vazifa" in recent, recent

    # --- diskka yozish / qayta o'qish ---
    storage._CACHE = None
    reloaded = await storage.get_user(UID)
    assert reloaded["profile"]["assistant_name"] == "Aki"
    assert reloaded["days"], "kunlar diskda saqlanmadi"

    # --- tarixni qirqish ---
    def fill(u):
        u["history"] = [
            {"role": "assistant" if i % 2 else "user", "content": f"m{i}"}
            for i in range(200)
        ]
        storage.trim_history(u)

    await storage.mutate(UID, fill)
    hist = (await storage.get_user(UID))["history"]
    assert len(hist) <= storage.config.history_limit, len(hist)
    assert hist[0]["role"] == "user", "tarix 'user' bilan boshlanmadi"

    # --- prompt qatlamlari ---
    blocks = prompt.system_blocks()
    assert blocks[0]["cache_control"] == {"type": "ephemeral"}
    assert "Manga Asistent" in blocks[0]["text"]
    assert "Bot muhiti" in blocks[0]["text"]
    snap = prompt.state_snapshot(reloaded)
    assert "JORIY HOLAT" in snap and "vazifalar" in snap
    assert "Vazifalar" in prompt.local_status_text(reloaded)

    # --- model bo'yicha xabar tuzilishi ---
    # Suhbat o'rtasidagi role:"system" xabari faqat ba'zi modellarda ishlaydi.
    # Sonnet 5'da u 400 beradi, shuning uchun <system-reminder> ga o'tish shart.
    from bot import brain

    saved = brain._system_messages_ok
    try:
        brain._system_messages_ok = True
        msgs = brain._build_messages([], "salom", "HOLAT")
        assert [m["role"] for m in msgs] == ["user", "system"], msgs

        brain._system_messages_ok = False
        msgs = brain._build_messages([], "salom", "HOLAT")
        assert [m["role"] for m in msgs] == ["user"], msgs
        assert "<system-reminder>" in msgs[-1]["content"]
        assert msgs[-1]["content"].startswith("salom")
    finally:
        brain._system_messages_ok = saved

    assert "claude-sonnet-5" not in brain.SYSTEM_MESSAGE_MODELS
    assert "claude-opus-5" in brain.SYSTEM_MESSAGE_MODELS

    # --- xabarni bo'lish ---
    for size in (10, 4000, 4001, 9000):
        parts = _split("a" * size)
        assert sum(len(p) for p in parts) == size
        assert all(len(p) <= 4000 for p in parts)
    assert _split("   ") == []

    print("Barcha testlar o'tdi ✅")


if __name__ == "__main__":
    asyncio.run(run())
