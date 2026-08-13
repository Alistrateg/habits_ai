"""Claude bilan muloqot qatlami."""

from __future__ import annotations

import logging
from typing import Any

import anthropic

from .config import config
from .prompt import state_snapshot, system_blocks
from .storage import mutate, trim_history
from .tools import CURRENT_USER_ID, TOOLS

log = logging.getLogger(__name__)

_client = anthropic.AsyncAnthropic(
    api_key=config.anthropic_api_key or None,
    max_retries=3,
)

# Fallback beta akkauntda yoqilmagan bo'lsa, birinchi xatodan keyin o'chiriladi.
_fallbacks_enabled = config.enable_fallbacks

# Suhbat o'rtasida `role: "system"` xabari faqat bir nechta modelda ishlaydi.
# Qolganlarida (masalan claude-sonnet-5) API 400 qaytaradi, shuning uchun
# joriy holatni user xabari ichiga <system-reminder> blokida joylaymiz.
SYSTEM_MESSAGE_MODELS = frozenset(
    {"claude-opus-5", "claude-opus-4-8", "claude-fable-5", "claude-mythos-5"}
)
_system_messages_ok = config.model in SYSTEM_MESSAGE_MODELS


def _build_messages(
    history: list[dict[str, Any]], user_text: str, note: str
) -> list[dict[str, Any]]:
    """Tarix + yangi xabar + joriy holat."""
    if _system_messages_ok:
        return [
            *history,
            {"role": "user", "content": user_text},
            {"role": "system", "content": note},
        ]
    return [
        *history,
        {
            "role": "user",
            "content": f"{user_text}\n\n<system-reminder>\n{note}\n</system-reminder>",
        },
    ]

GENERIC_ERROR = (
    "Hozir javob bera olmadim — texnik nosozlik. Bir ozdan keyin qayta yozing. 🙏"
)
REFUSAL_TEXT = (
    "Bu mavzuda javob bera olmayman. Kunlik reja, vaqt boshqaruvi yoki "
    "kayfiyat haqida gaplashsak bo'ladi."
)


def _extract_text(message: Any) -> str:
    parts = []
    for block in getattr(message, "content", []) or []:
        if getattr(block, "type", None) == "text":
            text = (getattr(block, "text", "") or "").strip()
            if text:
                parts.append(text)
    return "\n\n".join(parts).strip()


async def _drain(params: dict[str, Any]) -> Any:
    runner = _client.beta.messages.tool_runner(**params)
    final = None
    async for message in runner:
        final = message
    return final


async def _run(messages: list[dict[str, Any]]) -> Any:
    """Tool runner'ni oxirigacha aylantirib, yakuniy xabarni qaytaradi."""
    global _fallbacks_enabled

    params: dict[str, Any] = {
        "model": config.model,
        "max_tokens": config.max_tokens,
        "system": system_blocks(),
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": config.effort},
        "tools": TOOLS,
        "messages": messages,
        "max_iterations": 8,
    }
    if _fallbacks_enabled:
        params["betas"] = ["server-side-fallback-2026-07-01"]
        params["fallbacks"] = "default"

    try:
        return await _drain(params)
    except anthropic.BadRequestError as exc:
        text = str(exc).lower()
        if _fallbacks_enabled and ("fallback" in text or "beta" in text):
            log.warning("Fallback beta qabul qilinmadi, o'chirildi: %s", exc)
            _fallbacks_enabled = False
            params.pop("betas", None)
            params.pop("fallbacks", None)
            return await _drain(params)
        raise


async def respond(
    user_id: int,
    user: dict[str, Any],
    user_text: str,
    *,
    system_note: str | None = None,
    persist: bool = True,
) -> str:
    """Foydalanuvchi xabariga (yoki tizim turtkisiga) javob matnini qaytaradi.

    `system_note` — eslatma triggeri kabi ichki ko'rsatma. U `role: system`
    xabari sifatida yuboriladi va cache prefiksini buzmaydi.
    """
    global _system_messages_ok

    history = list(user.get("history") or [])
    note = state_snapshot(user)
    if system_note:
        note += "\n\nICHKI KO'RSATMA:\n" + system_note

    token = CURRENT_USER_ID.set(user_id)
    try:
        try:
            final = await _run(_build_messages(history, user_text, note))
        except anthropic.BadRequestError as exc:
            if _system_messages_ok and "system" in str(exc).lower():
                # Model suhbat o'rtasidagi system xabarini qabul qilmadi —
                # <system-reminder> ko'rinishiga o'tamiz va shu holda qolamiz.
                log.warning(
                    "Model '%s' mid-conversation system xabarini qo'llamaydi, "
                    "<system-reminder> rejimiga o'tildi: %s",
                    config.model,
                    exc,
                )
                _system_messages_ok = False
                final = await _run(_build_messages(history, user_text, note))
            else:
                raise
    except anthropic.APIStatusError as exc:
        log.error("Anthropic API xatosi (%s): %s", getattr(exc, "status_code", "?"), exc)
        return GENERIC_ERROR
    except anthropic.APIConnectionError as exc:
        log.error("Anthropic ulanish xatosi: %s", exc)
        return GENERIC_ERROR
    except Exception:
        log.exception("Kutilmagan xato")
        return GENERIC_ERROR
    finally:
        CURRENT_USER_ID.reset(token)

    if final is None:
        return GENERIC_ERROR

    if getattr(final, "stop_reason", None) == "refusal":
        details = getattr(final, "stop_details", None)
        log.info("Refusal: %s", getattr(details, "category", None))
        return REFUSAL_TEXT

    reply = _extract_text(final)
    if not reply:
        if getattr(final, "stop_reason", None) == "max_tokens":
            return "Javobim juda uzun bo'lib ketdi. Savolni qisqaroq berib ko'ring."
        return GENERIC_ERROR

    if persist:

        def apply(u: dict[str, Any]) -> None:
            hist = u.setdefault("history", [])
            hist.append({"role": "user", "content": user_text})
            hist.append({"role": "assistant", "content": reply})
            trim_history(u)

        await mutate(user_id, apply)

    return reply
