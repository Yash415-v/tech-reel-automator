"""CLI entry point for the 100% Free Hindi Tech Reel Automator."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path

from .config import Settings, load_settings
from .instagram_poster import fetch_media_permalink, publish_reel_to_instagram
from .quote_renderer import edit_uploaded_clip
from .script_generator import CATEGORIES, generate_quote_pack, generate_script
from .story_renderer import render_story_reel_video
from .telegram_approval import detect_chat_id, send_reel_for_approval, send_text
from .telegram_editor import run_telegram_quote_editor
from .video_renderer import render_reel_video
from .voice_generator import generate_voiceover, list_hindi_voices


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return slug[:40] or "tech-reel"


def _render_once(
    settings: Settings,
    category: str,
    topic: str | None,
    voice_override: str | None,
    exclude_topics: set[str],
    style: str = "story",
) -> tuple[Path, str, str]:
    """Generate script, voiceover, and MP4; return (output_mp4, full_caption, topic)."""
    print(f"[1/4] Generating Hindi Reel script (category={category})...")
    script = generate_script(
        settings,
        category=category,
        topic=topic,
        exclude_topics=exclude_topics,
    )

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir: Path = settings.output_dir / f"{stamp}_{script.category}_{_slugify(script.topic)}"
    audio_dir = run_dir / "_audio"
    run_dir.mkdir(parents=True, exist_ok=True)

    (run_dir / "script.json").write_text(
        json.dumps(script.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    full_caption = script.full_instagram_caption()
    (run_dir / "caption.txt").write_text(full_caption, encoding="utf-8")

    print(f"[2/4] Generating expressive Hindi voiceover (engine={settings.tts_engine})...")
    voice_bundle = generate_voiceover(
        script=script,
        work_dir=audio_dir,
        settings=settings,
        voice_override=voice_override,
    )
    print(f"      Voiceover ready ({voice_bundle.total_duration:.2f}s via {voice_bundle.engine_used}).")

    output_mp4 = run_dir / "reel.mp4"
    print(f"[3/4] Rendering 1080x1920 Reel (style={style})...")
    if style == "road":
        render_reel_video(
            script=script,
            voice_bundle=voice_bundle,
            output_mp4=output_mp4,
            settings=settings,
        )
    else:
        render_story_reel_video(
            script=script,
            voice_bundle=voice_bundle,
            output_mp4=output_mp4,
            settings=settings,
        )
    print(f"      Rendered Reel: {output_mp4}")
    print(f"      Saved Caption: {run_dir / 'caption.txt'}")
    return output_mp4, full_caption, script.topic


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="100% Free Automated Hindi Tech Reel Generator & Instagram Publisher"
    )
    parser.add_argument(
        "--category",
        choices=(*CATEGORIES, "auto"),
        default="auto",
        help="Tech Reel category: coding, ai, market, news, or auto to rotate daily (default: auto)",
    )
    parser.add_argument(
        "--topic",
        type=str,
        default=None,
        help="Optional custom topic (e.g. 'Python Decorators' or 'Nvidia AI Chips')",
    )
    parser.add_argument(
        "--voice",
        type=str,
        default=None,
        help="Override Edge TTS Hindi voice (e.g. hi-IN-MadhurNeural or hi-IN-SwaraNeural)",
    )
    parser.add_argument(
        "--style",
        choices=("story", "road"),
        default=None,
        help="Visual style: 'story' (@aiexposd 2D mascot + UI) or 'road' (3D dark road)",
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Auto-publish directly to Instagram after rendering",
    )
    parser.add_argument(
        "--ask-telegram",
        action="store_true",
        help="Send Reel preview to your phone on Telegram and wait for Yes/Regenerate/Skip tap",
    )
    parser.add_argument(
        "--wait-minutes",
        type=int,
        default=20,
        help="Minutes to wait for Telegram phone approval (default: 20)",
    )
    parser.add_argument(
        "--telegram-init",
        action="store_true",
        help="Detect your TELEGRAM_CHAT_ID after sending /start to your Telegram bot",
    )
    parser.add_argument(
        "--list-voices",
        action="store_true",
        help="List available free Hindi voices and exit",
    )
    parser.add_argument(
        "--quote-editor",
        action="store_true",
        help="Run the 4:30 PM Telegram interactive video quote editor",
    )
    parser.add_argument(
        "--quote-wait-minutes",
        type=int,
        default=25,
        help="Minutes to wait for user video clip on Telegram (default: 25)",
    )
    parser.add_argument(
        "--edit-video",
        type=str,
        default="",
        help="Local raw MP4 path to edit offline with AI quote + letterbox look",
    )
    parser.add_argument(
        "--edit-audio",
        type=str,
        default="",
        help="Optional local audio/MP3 path to mix with --edit-video",
    )
    parser.add_argument(
        "--hint",
        type=str,
        default="",
        help="Optional topic/mood hint for --edit-video quote generation",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    settings = load_settings()

    if args.list_voices:
        for v in list_hindi_voices():
            print(f"{v['ShortName']:25s} ({v['Gender']}, {v['Locale']})")
        return 0

    if args.telegram_init:
        if not settings.telegram_bot_token:
            print("Set TELEGRAM_BOT_TOKEN in .env first.")
            return 1
        chat_id = detect_chat_id(settings.telegram_bot_token)
        print(f"Detected TELEGRAM_CHAT_ID={chat_id}")
        send_text(
            settings.telegram_bot_token,
            chat_id,
            "✅ Tech Reel Automator connected! You will receive daily Reel previews here.",
        )
        return 0

    if args.quote_editor:
        return run_telegram_quote_editor(
            settings=settings,
            wait_minutes=args.quote_wait_minutes,
        )

    if args.edit_video:
        raw_path = Path(args.edit_video)
        if not raw_path.exists():
            print(f"Input video not found: {raw_path}")
            return 1
        audio_path = Path(args.edit_audio) if args.edit_audio else None
        quote = generate_quote_pack(settings, hint=args.hint)
        out_dir = settings.output_dir / f"quote_edit_{datetime.now().strftime('%Y-%m-%d_%H%M%S')}"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_mp4 = out_dir / "edited_reel.mp4"
        edit_uploaded_clip(
            raw_video_path=raw_path,
            out_mp4=out_mp4,
            line1_gold=quote.line1_gold,
            line2_white=quote.line2_white,
            audio_path=audio_path,
        )
        (out_dir / "caption.txt").write_text(
            f"{quote.line1_gold}\n{quote.line2_white}\n\n{quote.full_instagram_caption()}",
            encoding="utf-8",
        )
        print(f"Edited Reel saved: {out_mp4}")
        print(f"Quote: {quote.line1_gold} / {quote.line2_white}")
        return 0

    chosen_category = (
        CATEGORIES[datetime.now().timetuple().tm_yday % len(CATEGORIES)]
        if args.category == "auto"
        else args.category
    )

    chosen_style = (args.style or settings.reel_style or "story").lower()
    if chosen_style not in ("story", "road"):
        chosen_style = "story"

    used_topics: set[str] = set()
    max_attempts = 3 if args.ask_telegram else 1

    for attempt in range(max_attempts):
        # Rotate category if user tapped Regenerate
        cur_cat = (
            CATEGORIES[(CATEGORIES.index(chosen_category) + attempt) % len(CATEGORIES)]
            if attempt > 0 and args.category == "auto"
            else chosen_category
        )
        output_mp4, full_caption, topic_name = _render_once(
            settings=settings,
            category=cur_cat,
            topic=args.topic if attempt == 0 else None,
            voice_override=args.voice,
            exclude_topics=used_topics,
            style=chosen_style,
        )
        used_topics.add(topic_name)

        if args.ask_telegram:
            run_id = f"{datetime.now().strftime('%H%M%S')}_{attempt}"
            decision = send_reel_for_approval(
                video_path=output_mp4,
                caption=full_caption,
                run_id=run_id,
                settings=settings,
                wait_minutes=args.wait_minutes,
            )
            print(f"[4/4] Telegram decision: {decision}")
            if decision == "regen" and attempt < max_attempts - 1:
                continue
            if decision != "approve":
                print("      Upload skipped by user or timed out.")
                return 0

            print("      Uploading approved Reel to Instagram...")
            media_id = publish_reel_to_instagram(
                video_path=output_mp4,
                caption=full_caption,
                settings=settings,
            )
            permalink = fetch_media_permalink(media_id, settings)
            chat_id = settings.telegram_chat_id or detect_chat_id(settings.telegram_bot_token)
            msg = f"🚀 Uploaded to @codemarket.daily!\nMedia ID: {media_id}"
            if permalink:
                msg += f"\n{permalink}"
            send_text(settings.telegram_bot_token, chat_id, msg)
            print(f"      Published! Instagram Media ID: {media_id} {permalink}")
            return 0

        if args.publish:
            print("[4/4] Publishing Reel to Instagram via official Graph API...")
            media_id = publish_reel_to_instagram(
                video_path=output_mp4,
                caption=full_caption,
                settings=settings,
            )
            permalink = fetch_media_permalink(media_id, settings)
            print(f"      Published! Instagram Media ID: {media_id} {permalink}")
            return 0

        print("[4/4] Skipped auto-posting (use --ask-telegram or --publish).")
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
