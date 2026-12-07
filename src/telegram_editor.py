"""4:30 PM IST Telegram interactive video editor for moody letterboxed quote Reels."""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

from .config import Settings
from .quote_renderer import edit_uploaded_clip
from .script_generator import generate_quote_pack
from .telegram_approval import _tg_url, detect_chat_id, send_text

MAX_TG_FILE_BYTES = 20 * 1024 * 1024  # Telegram standard Bot API getFile limit


def _drain_updates(token: str) -> int:
    resp = requests.get(_tg_url(token, "getUpdates"), params={"timeout": 0}, timeout=15)
    if resp.ok:
        results = resp.json().get("result", [])
        if results:
            return int(results[-1]["update_id"]) + 1
    return 0


def _answer_callback(token: str, callback_id: str, text: str) -> None:
    try:
        requests.post(
            _tg_url(token, "answerCallbackQuery"),
            json={"callback_query_id": callback_id, "text": text},
            timeout=10,
        )
    except Exception:
        pass


def _download_tg_file(token: str, file_id: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    meta = requests.get(
        _tg_url(token, "getFile"),
        params={"file_id": file_id},
        timeout=30,
    )
    meta.raise_for_status()
    file_path = meta.json()["result"]["file_path"]
    dl_url = f"https://api.telegram.org/file/bot{token}/{file_path}"
    with requests.get(dl_url, stream=True, timeout=120) as resp:
        resp.raise_for_status()
        with dest.open("wb") as fh:
            for chunk in resp.iter_content(chunk_size=65536):
                if chunk:
                    fh.write(chunk)
    return dest


def _extract_video_info(msg: dict[str, Any]) -> tuple[str, str, int] | None:
    """Return (file_id, extension, file_size) if message contains a video clip."""
    video = msg.get("video")
    if isinstance(video, dict) and video.get("file_id"):
        mime = str(video.get("mime_type", ""))
        ext = ".mov" if "quicktime" in mime else ".mp4"
        return str(video["file_id"]), ext, int(video.get("file_size") or 0)

    doc = msg.get("document")
    if isinstance(doc, dict) and doc.get("file_id"):
        mime = str(doc.get("mime_type", "")).lower()
        fname = str(doc.get("file_name", "")).lower()
        if mime.startswith("video/") or fname.endswith((".mp4", ".mov", ".mkv", ".webm")):
            ext = Path(fname).suffix or ".mp4"
            return str(doc["file_id"]), ext, int(doc.get("file_size") or 0)
    return None


def _extract_audio_info(msg: dict[str, Any]) -> tuple[str, str, int] | None:
    """Return (file_id, extension, file_size) if message contains an audio/song file."""
    for key, default_ext in (("audio", ".mp3"), ("voice", ".ogg")):
        item = msg.get(key)
        if isinstance(item, dict) and item.get("file_id"):
            fname = str(item.get("file_name", ""))
            ext = Path(fname).suffix if fname else default_ext
            return str(item["file_id"]), ext, int(item.get("file_size") or 0)

    doc = msg.get("document")
    if isinstance(doc, dict) and doc.get("file_id"):
        mime = str(doc.get("mime_type", "")).lower()
        fname = str(doc.get("file_name", "")).lower()
        if mime.startswith("audio/") or fname.endswith((".mp3", ".wav", ".m4a", ".aac", ".ogg")):
            ext = Path(fname).suffix or ".mp3"
            return str(doc["file_id"]), ext, int(doc.get("file_size") or 0)
    return None


def run_telegram_quote_editor(
    settings: Settings,
    wait_minutes: int = 25,
    work_dir: Path | None = None,
) -> int:
    """Remind user at 4:30 PM IST, receive raw clip (+ optional audio), return edited quote Reel."""
    token = settings.telegram_bot_token
    if not token:
        raise ValueError("TELEGRAM_BOT_TOKEN is missing in environment / .env.")

    chat_id = str(settings.telegram_chat_id or detect_chat_id(token))
    run_id = datetime.now().strftime("q%H%M%S")
    session_dir = work_dir or (settings.output_dir / f"quote_{datetime.now().strftime('%Y-%m-%d_%H%M%S')}")
    session_dir.mkdir(parents=True, exist_ok=True)

    offset = _drain_updates(token)

    reminder_keyboard = {
        "inline_keyboard": [
            [{"text": "❌ Skip Today", "callback_data": f"qskip:{run_id}"}],
        ]
    }
    requests.post(
        _tg_url(token, "sendMessage"),
        json={
            "chat_id": chat_id,
            "text": (
                "🎬 4:30 PM Evening Quote Reel Reminder!\n\n"
                "Send your raw video clip here (MP4/MOV, under 20 MB) — I'll trim it (<=12s), "
                "apply the dark 16:9 letterbox look, write a matching Hinglish quote, and send back the ready-to-post Reel + IG caption.\n\n"
                "Tip: Add a short caption with your video if you want a specific mood/topic.\n"
                f"Waiting up to {wait_minutes} min (or tap Skip Today):"
            ),
            "reply_markup": json.dumps(reminder_keyboard),
        },
        timeout=20,
    ).raise_for_status()

    deadline = time.time() + max(1, wait_minutes) * 60
    hint_parts: list[str] = []
    video_info: tuple[str, str, int] | None = None
    audio_info: tuple[str, str, int] | None = None

    print(f"[quote_editor] Waiting up to {wait_minutes} min for user video clip on Telegram...")
    while time.time() < deadline and video_info is None:
        poll_sec = min(25, max(5, int(deadline - time.time())))
        try:
            resp = requests.get(
                _tg_url(token, "getUpdates"),
                params={"offset": offset, "timeout": poll_sec},
                timeout=poll_sec + 10,
            )
            if not resp.ok:
                time.sleep(3)
                continue
            updates = resp.json().get("result", [])
        except Exception:
            time.sleep(3)
            continue

        for upd in updates:
            offset = max(offset, int(upd["update_id"]) + 1)

            cb = upd.get("callback_query") or {}
            cb_chat = str((cb.get("message") or {}).get("chat", {}).get("id", ""))
            if cb and cb_chat == chat_id and cb.get("data") == f"qskip:{run_id}":
                _answer_callback(token, str(cb["id"]), "Skipped today's quote Reel.")
                send_text(token, chat_id, "⏭️ Skipped today's evening Quote Reel.")
                return 0

            msg = upd.get("message") or {}
            if str((msg.get("chat") or {}).get("id", "")) != chat_id:
                continue

            v = _extract_video_info(msg)
            if v is not None:
                _, _, fsize = v
                if fsize > MAX_TG_FILE_BYTES:
                    mb = fsize / (1024 * 1024)
                    send_text(
                        token,
                        chat_id,
                        f"⚠️ That video is {mb:.1f} MB, which exceeds Telegram's 20 MB bot download limit.\n"
                        "Please trim or compress it under 20 MB and send it again!",
                    )
                    continue
                cap = str(msg.get("caption") or "").strip()
                if cap:
                    hint_parts.append(cap)
                video_info = v
                break

            # Allow user to send a song/hint before the video too
            a = _extract_audio_info(msg)
            if a is not None and a[2] <= MAX_TG_FILE_BYTES:
                audio_info = a
                send_text(token, chat_id, "🎵 Song saved! Now send your raw video clip.")
                continue

            txt = str(msg.get("text") or "").strip()
            if txt and not txt.startswith("/"):
                hint_parts.append(txt)
                send_text(token, chat_id, "📝 Vibe/hint saved! Now send your raw video clip.")

    if video_info is None:
        send_text(
            token,
            chat_id,
            "⌛ Timed out waiting for your video clip today. Trigger 'Quote Reel Editor' in GitHub Actions anytime!",
        )
        return 0

    raw_video_path = session_dir / f"raw_input{video_info[1]}"
    _download_tg_file(token, video_info[0], raw_video_path)

    # Offer 45s window to attach optional audio unless already sent
    if audio_info is None:
        audio_keyboard = {
            "inline_keyboard": [
                [{"text": "✨ Edit Silent Now (For IG Music)", "callback_data": f"qsilent:{run_id}"}],
            ]
        }
        requests.post(
            _tg_url(token, "sendMessage"),
            json={
                "chat_id": chat_id,
                "text": (
                    "✅ Video received!\n"
                    "Send an MP3/audio file in the next 45s if you want me to mix a song — "
                    "or tap below to get a clean muted edit ready for adding trending music directly on Instagram:"
                ),
                "reply_markup": json.dumps(audio_keyboard),
            },
            timeout=20,
        ).raise_for_status()

        audio_deadline = time.time() + 45
        while time.time() < audio_deadline:
            poll_sec = min(15, max(2, int(audio_deadline - time.time())))
            try:
                resp = requests.get(
                    _tg_url(token, "getUpdates"),
                    params={"offset": offset, "timeout": poll_sec},
                    timeout=poll_sec + 10,
                )
                updates = resp.json().get("result", []) if resp.ok else []
            except Exception:
                break

            done_audio_wait = False
            for upd in updates:
                offset = max(offset, int(upd["update_id"]) + 1)
                cb = upd.get("callback_query") or {}
                cb_chat = str((cb.get("message") or {}).get("chat", {}).get("id", ""))
                if cb and cb_chat == chat_id and cb.get("data") == f"qsilent:{run_id}":
                    _answer_callback(token, str(cb["id"]), "Editing silent reel now!")
                    done_audio_wait = True
                    break

                msg = upd.get("message") or {}
                if str((msg.get("chat") or {}).get("id", "")) != chat_id:
                    continue
                a = _extract_audio_info(msg)
                if a is not None:
                    if a[2] > MAX_TG_FILE_BYTES:
                        send_text(token, chat_id, "⚠️ Audio file over 20 MB; continuing silent for IG music.")
                    else:
                        audio_info = a
                    done_audio_wait = True
                    break
                txt = str(msg.get("text") or "").strip()
                if txt and not txt.startswith("/"):
                    hint_parts.append(txt)
            if done_audio_wait:
                break

    audio_path: Path | None = None
    if audio_info is not None:
        audio_path = _download_tg_file(
            token, audio_info[0], session_dir / f"user_audio{audio_info[1]}"
        )

    send_text(token, chat_id, "⚙️ Trimming clip (<=12s), grading dark 16:9 letterbox & burning quote...")

    hint = " | ".join(hint_parts)
    quote = generate_quote_pack(settings, hint=hint)
    edited_mp4 = session_dir / "edited_reel.mp4"
    edit_uploaded_clip(
        raw_video_path=raw_video_path,
        out_mp4=edited_mp4,
        line1_gold=quote.line1_gold,
        line2_white=quote.line2_white,
        audio_path=audio_path,
        max_duration=12.0,
    )

    caption_text = quote.full_instagram_caption()
    (session_dir / "caption.txt").write_text(
        f"{quote.line1_gold}\n{quote.line2_white}\n\n{caption_text}",
        encoding="utf-8",
    )

    with edited_mp4.open("rb") as fh:
        requests.post(
            _tg_url(token, "sendVideo"),
            data={
                "chat_id": chat_id,
                "caption": (
                    "✨ Your 6:00 PM Quote Reel is ready!\n\n"
                    f"Gold: {quote.line1_gold}\n"
                    f"White: {quote.line2_white}\n\n"
                    "Save this video, open Instagram Reels at 6:00 PM, add your trending song"
                    + (" (already mixed with your audio!)" if audio_path else "")
                    + ", and paste the caption below 👇"
                ),
                "supports_streaming": "true",
            },
            files={"video": (edited_mp4.name, fh, "video/mp4")},
            timeout=120,
        ).raise_for_status()

    send_text(token, chat_id, caption_text)
    print(f"[quote_editor] Sent edited Reel & caption to Telegram: {edited_mp4}")
    return 0
