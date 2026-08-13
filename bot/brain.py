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


async def _run(user: dict[str, Any], messages: list[dict[str, Any]]) -> Any:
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
        runner = _client.beta.messages.tool_runner(**params)
        final = None
        async for message in runner:
            final = message
        return final
    except anthropic.BadRequestError as exc:
        text = str(exc).lower()
        if _fallbacks_enabled and ("fallback" in text or "beta" in text):
            log.warning("Fallback beta qabul qilinmadi, o'chirildi: %s", exc)
            _fallbacks_enabled = False
            params.pop("betas", None)
            params.pop("fallbacks", None)
            runner = _client.beta.messages.tool_runner(**params)
            final = None
            async for message in runner:
                final = message
            return final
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
    history = list(user.get("history") or [])
    messages: list[dict[str, Any]] = [*history, {"role": "user", "content": user_text}]

    # Joriy holat va (bo'lsa) trigger — oxirgi user xabaridan keyin, system rolida.
    note = state_snapshot(user)
    if system_note:
        note += "\n\nICHKI KO'RSATMA:\n" + system_note
    messages.append({"role": "system", "content": note})

    token = CURRENT_USER_ID.set(user_id)
    try:
        final = await _run(user, messages)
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
