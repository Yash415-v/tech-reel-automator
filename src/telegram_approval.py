"""100% Free Telegram Bot Phone Approval Flow for Tech Reel Automator."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Literal

import requests

from .config import Settings

ApprovalDecision = Literal["approve", "regen", "skip", "timeout"]


def _tg_url(token: str, method: str) -> str:
    return f"https://api.telegram.org/bot{token}/{method}"


def detect_chat_id(bot_token: str) -> str:
    """Fetch the latest chat_id from recent messages (/start) sent to the bot."""
    resp = requests.get(_tg_url(bot_token, "getUpdates"), timeout=20)
    resp.raise_for_status()
    data = resp.json()
    for upd in reversed(data.get("result", [])):
        msg = upd.get("message") or upd.get("edited_message") or {}
        chat = msg.get("chat") or {}
        if chat.get("id") is not None:
            return str(chat["id"])
        cb = upd.get("callback_query") or {}
        cb_msg = cb.get("message") or {}
        cb_chat = cb_msg.get("chat") or {}
        if cb_chat.get("id") is not None:
            return str(cb_chat["id"])
    raise RuntimeError(
        "No chat found yet. Open your bot in Telegram on your phone and send /start first."
    )


def send_text(bot_token: str, chat_id: str, text: str) -> None:
    """Send a plain notification message to Telegram."""
    requests.post(
        _tg_url(bot_token, "sendMessage"),
        json={"chat_id": chat_id, "text": text},
        timeout=20,
    ).raise_for_status()


def send_reel_for_approval(
    video_path: Path,
    caption: str,
    run_id: str,
    settings: Settings,
    wait_minutes: int = 20,
) -> ApprovalDecision:
    """Send rendered MP4 + caption + inline buttons to Telegram and wait for user tap."""
    token = settings.telegram_bot_token
    if not token:
        raise ValueError("TELEGRAM_BOT_TOKEN is missing in environment / .env.")

    chat_id = settings.telegram_chat_id or detect_chat_id(token)

    # Clear old pending updates so stale button taps aren't misread
    offset = 0
    drain = requests.get(
        _tg_url(token, "getUpdates"),
        params={"timeout": 0},
        timeout=15,
    )
    if drain.ok:
        results = drain.json().get("result", [])
        if results:
            offset = results[-1]["update_id"] + 1

    preview_caption = (
        f"🎬 New Tech Reel Ready!\n\n"
        f"{caption[:850]}\n\n"
        f"Tap below within {wait_minutes} min:"
    )

    keyboard = {
        "inline_keyboard": [
            [{"text": "✅ Upload to Instagram", "callback_data": f"approve:{run_id}"}],
            [
                {"text": "🔄 Regenerate New Topic", "callback_data": f"regen:{run_id}"},
                {"text": "❌ Skip Today", "callback_data": f"skip:{run_id}"},
            ],
        ]
    }

    with video_path.open("rb") as fh:
        resp = requests.post(
            _tg_url(token, "sendVideo"),
            data={
                "chat_id": chat_id,
                "caption": preview_caption,
                "supports_streaming": "true",
                "reply_markup": json.dumps(keyboard),
            },
            files={"video": (video_path.name, fh, "video/mp4")},
            timeout=120,
        )
    resp.raise_for_status()
    sent_msg = resp.json().get("result", {})
    message_id = sent_msg.get("message_id")

    deadline = time.time() + max(1, wait_minutes) * 60
    print(f"[telegram] Preview sent to chat {chat_id}. Waiting up to {wait_minutes} min for tap...")

    while time.time() < deadline:
        remaining = int(deadline - time.time())
        poll_sec = min(25, max(1, remaining))
        try:
            upd_resp = requests.get(
                _tg_url(token, "getUpdates"),
                params={
                    "offset": offset,
                    "timeout": poll_sec,
                    "allowed_updates": json.dumps(["callback_query", "message"]),
                },
                timeout=poll_sec + 10,
            )
            if not upd_resp.ok:
                time.sleep(3)
                continue
            updates = upd_resp.json().get("result", [])
        except Exception:
            time.sleep(3)
            continue

        for upd in updates:
            offset = upd["update_id"] + 1
            cb = upd.get("callback_query")
            if cb:
                cb_chat_id = str(cb.get("message", {}).get("chat", {}).get("id", ""))
                data_str = str(cb.get("data", ""))
                if cb_chat_id != str(chat_id) or not data_str.endswith(f":{run_id}"):
                    continue
                action = data_str.split(":", 1)[0]
                requests.post(
                    _tg_url(token, "answerCallbackQuery"),
                    json={"callback_query_id": cb["id"], "text": f"Got it: {action}!"},
                    timeout=15,
                )
                if message_id:
                    requests.post(
                        _tg_url(token, "editMessageReplyMarkup"),
                        json={"chat_id": chat_id, "message_id": message_id, "reply_markup": {"inline_keyboard": []}},
                        timeout=15,
                    )
                if action in ("approve", "regen", "skip"):
                    return action  # type: ignore[return-value]

            # Also accept simple text replies like "yes", "upload", "no", "skip", "regen"
            msg = upd.get("message")
            if msg and str(msg.get("chat", {}).get("id", "")) == str(chat_id):
                txt = str(msg.get("text", "")).strip().lower()
                if txt in ("yes", "y", "ok", "upload", "post"):
                    return "approve"
                if txt in ("no", "n", "skip", "cancel"):
                    return "skip"
                if txt in ("regen", "regenerate", "new"):
                    return "regen"

    send_text(
        token,
        chat_id,
        "⏰ Approval window timed out — skipped uploading today's Reel.",
    )
    return "timeout"
