"""@aiexposd-inspired 2D vector storytelling Reel renderer (1080x1920 @ 30fps).

Features:
- Royal cobalt-blue & night gradient backdrop with subtle bokeh dots
- Top-left monospace section tags (// true story, // the enemy, // live demo)
- Progressive word-by-word lighting-up Hinglish subtitles
- Bold white + bright yellow two-tone uppercase headlines
- Animated vector UI mockups (AI prompt typing, live browser + toast, flow steps, code, comparison, stat)
- Recurring 2D vector mascot in bottom-left lip-synced to the voiceover WAV waveform
"""

from __future__ import annotations

import math
import subprocess
import wave
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .config import Settings
from .script_generator import ReelScene, ReelScript
from .sound_design import ensure_sound_assets
from .video_renderer import (
    _draw_code_line,
    _ease_out_cubic,
    _find_active_segment,
    _load_font,
    _wrap_text,
)
from .voice_generator import SegmentTiming, VoiceBundle

STORY_THEMES: dict[str, dict[str, tuple[int, int, int]]] = {
    "coding": {
        "bg_top": (7, 36, 152),
        "bg_mid": (10, 56, 214),
        "bg_bot": (5, 13, 48),
        "accent": (56, 189, 248),
        "yellow": (250, 204, 21),
        "tag": (147, 197, 253),
    },
    "ai": {
        "bg_top": (12, 30, 148),
        "bg_mid": (22, 46, 205),
        "bg_bot": (8, 12, 46),
        "accent": (34, 211, 238),
        "yellow": (250, 204, 21),
        "tag": (165, 180, 252),
    },
    "market": {
        "bg_top": (6, 48, 132),
        "bg_mid": (12, 74, 178),
        "bg_bot": (5, 16, 44),
        "accent": (52, 211, 153),
        "yellow": (250, 204, 21),
        "tag": (110, 231, 183),
    },
    "news": {
        "bg_top": (15, 28, 138),
        "bg_mid": (28, 48, 192),
        "bg_bot": (8, 10, 42),
        "accent": (251, 146, 60),
        "yellow": (250, 204, 21),
        "tag": (191, 219, 254),
    },
}


class StoryFontPack:
    """Cross-platform typography matching bold social-storytelling Reels."""

    def __init__(self) -> None:
        bold = ["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"]
        semi = ["segoeuisl.ttf", "segoeui.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"]
        mono = ["consolab.ttf", "consola.ttf", "DejaVuSansMono-Bold.ttf", "LiberationMono-Bold.ttf"]

        self.tag = _load_font(mono, 30)
        self.watermark = _load_font(semi, 26)
        self.word_sub = _load_font(bold, 44)
        self.headline = _load_font(bold, 74)
        self.card_title = _load_font(bold, 40)
        self.body = _load_font(semi, 34)
        self.body_bold = _load_font(bold, 36)
        self.small = _load_font(semi, 28)
        self.mono = _load_font(mono, 30)
        self.stat_big = _load_font(bold, 136)


def _make_cobalt_bg(
    width: int,
    height: int,
    theme: dict[str, tuple[int, int, int]],
) -> Image.Image:
    """Create rich royal-cobalt gradient backdrop with subtle top/center glow."""
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]
    top = np.array(theme["bg_top"], dtype=np.float32)[None, None, :]
    mid = np.array(theme["bg_mid"], dtype=np.float32)[None, None, :]
    bot = np.array(theme["bg_bot"], dtype=np.float32)[None, None, :]

    upper = y < 0.45
    t1 = np.clip(y / 0.45, 0.0, 1.0)
    t2 = np.clip((y - 0.45) / 0.55, 0.0, 1.0)
    bg = np.where(upper, top * (1.0 - t1) + mid * t1, mid * (1.0 - t2) + bot * t2)

    yy, xx = np.mgrid[0:height, 0:width]
    dx = (xx - width * 0.55) / (width * 0.6)
    dy = (yy - height * 0.35) / (height * 0.42)
    glow = np.exp(-(dx * dx + dy * dy) * 2.1).astype(np.float32)[:, :, None]
    accent = np.array(theme["accent"], dtype=np.float32)[None, None, :]
    bg = np.clip(bg + glow * accent * 0.14, 0, 255).astype(np.uint8)
    return Image.fromarray(bg, mode="RGB")


def _compute_frame_mouth_levels(wav_path: Path, fps: int, total_frames: int) -> list[float]:
    """Compute smoothed [0..1] mouth openness per frame directly from voiceover WAV."""
    try:
        with wave.open(str(wav_path), "rb") as wf:
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            framerate = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
        if sampwidth != 2:
            return [0.0] * total_frames
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        if n_channels > 1:
            samples = samples.reshape(-1, n_channels).mean(axis=1)

        spf = max(1, int(framerate / fps))
        levels: list[float] = []
        ema = 0.0
        for f in range(total_frames):
            s0 = f * spf
            s1 = min(len(samples), s0 + spf)
            if s0 >= len(samples):
                rms = 0.0
            else:
                chunk = samples[s0:s1]
                rms = float(np.sqrt(np.mean(chunk * chunk))) if len(chunk) else 0.0
            norm = min(1.0, max(0.0, (rms - 0.015) / 0.16))
            ema = ema * 0.45 + norm * 0.55
            levels.append(ema)
        return levels
    except Exception:
        return [0.25 if (i % 8) < 4 else 0.0 for i in range(total_frames)]


def _draw_progressive_captions(
    draw: ImageDraw.ImageDraw,
    text: str,
    local_t: float,
    seg_dur: float,
    fonts: StoryFontPack,
    max_width: int,
) -> None:
    """Draw word-by-word lighting-up Hinglish subtitles in the top-left."""
    words = text.split()
    if not words:
        return
    # Spoken word index based on progress through segment
    progress = max(0.0, min(1.0, local_t / max(0.4, seg_dur * 0.92)))
    active_idx = int(progress * len(words))

    x_start = 68
    y = 148
    line_h = 56
    cx = x_start
    lines_drawn = 1

    space_w = draw.textbbox((0, 0), " ", font=fonts.word_sub)[2]
    for i, word in enumerate(words):
        wb = draw.textbbox((0, 0), word, font=fonts.word_sub)
        ww = wb[2] - wb[0]
        if cx + ww > x_start + max_width and cx > x_start:
            cx = x_start
            y += line_h
            lines_drawn += 1
            if lines_drawn > 3:
                break

        if i < active_idx:
            col = (248, 250, 252)  # already spoken: crisp white
        elif i == active_idx:
            col = (250, 204, 21)   # active spoken word: bright yellow highlight
        else:
            col = (147, 178, 255)  # upcoming words: soft blue-dimmed

        draw.text((cx, y), word, font=fonts.word_sub, fill=col)
        cx += ww + space_w


def _draw_two_tone_headline(
    draw: ImageDraw.ImageDraw,
    white_line: str,
    yellow_line: str,
    local_t: float,
    fonts: StoryFontPack,
    theme: dict[str, tuple[int, int, int]],
    width: int,
) -> int:
    """Render giant white + yellow condensed-style uppercase headline; returns bottom Y."""
    anim = _ease_out_cubic(local_t / 0.28)
    y_shift = int((1.0 - anim) * 32)
    y_cur = 342 + y_shift

    for line in _wrap_text(draw, white_line.upper(), fonts.headline, width - 136)[:2]:
        draw.text((68, y_cur), line, font=fonts.headline, fill=(255, 255, 255))
        y_cur += 82

    for line in _wrap_text(draw, yellow_line.upper(), fonts.headline, width - 136)[:2]:
        draw.text((68, y_cur), line, font=fonts.headline, fill=theme["yellow"])
        y_cur += 82

    return y_cur + 18


def _draw_mascot(
    draw: ImageDraw.ImageDraw,
    t: float,
    mouth_level: float,
    theme: dict[str, tuple[int, int, int]],
) -> None:
    """Draw signature 2D vector tech character in bottom-left with live lip-sync."""
    bob = int(math.sin(t * 2.8) * 5)
    cx, cy = 205, 1520 + bob  # Safely above Instagram's bottom UI bar

    # Soft glow behind character
    draw.ellipse([(cx - 135, cy - 145), (cx + 135, cy + 165)], fill=(12, 42, 148))

    # Hoodie torso (electric cobalt blue with dark collar)
    draw.rounded_rectangle(
        [(cx - 110, cy + 48), (cx + 110, cy + 215)],
        radius=58,
        fill=(29, 78, 216),
        outline=(96, 165, 250),
        width=4,
    )
    # Hoodie zipper / center line & strings
    draw.line([(cx, cy + 75), (cx, cy + 210)], fill=(15, 36, 108), width=4)
    draw.line([(cx - 24, cy + 82), (cx - 26, cy + 148)], fill=(226, 232, 240), width=5)
    draw.line([(cx + 24, cy + 82), (cx + 26, cy + 148)], fill=(226, 232, 240), width=5)

    # Neck
    draw.rectangle([(cx - 24, cy + 18), (cx + 24, cy + 70)], fill=(234, 179, 142))

    # Head
    draw.ellipse(
        [(cx - 66, cy - 88), (cx + 66, cy + 44)],
        fill=(243, 192, 156),
        outline=(20, 24, 48),
        width=4,
    )

    # Cap (signature vibrant orange-amber cap!)
    draw.pieslice(
        [(cx - 70, cy - 108), (cx + 70, cy - 10)],
        start=180,
        end=360,
        fill=(249, 115, 22),
        outline=(20, 24, 48),
        width=4,
    )
    # Cap brim pointing slightly right
    draw.rounded_rectangle(
        [(cx - 18, cy - 64), (cx + 96, cy - 42)],
        radius=10,
        fill=(234, 88, 12),
        outline=(20, 24, 48),
        width=3,
    )

    # Eyes (blink briefly every 3.4s)
    blink = (t % 3.4) > 3.27
    eye_y = cy - 26
    for ex in (cx - 24, cx + 22):
        if blink:
            draw.line([(ex - 9, eye_y), (ex + 9, eye_y)], fill=(15, 23, 42), width=4)
        else:
            draw.ellipse([(ex - 7, eye_y - 7), (ex + 7, eye_y + 7)], fill=(15, 23, 42))
            draw.ellipse([(ex - 3, eye_y - 4), (ex, eye_y - 1)], fill=(255, 255, 255))

    # Stylish glasses frames
    draw.rounded_rectangle(
        [(cx - 46, cy - 44), (cx - 4, cy - 8)],
        radius=8,
        outline=(15, 23, 42),
        width=5,
    )
    draw.rounded_rectangle(
        [(cx + 4, cy - 44), (cx + 46, cy - 8)],
        radius=8,
        outline=(15, 23, 42),
        width=5,
    )
    draw.line([(cx - 4, cy - 28), (cx + 4, cy - 28)], fill=(15, 23, 42), width=5)

    # Audio-amplitude lip-synced mouth
    mouth_y = cy + 16
    if mouth_level < 0.08:
        # Friendly subtle smile
        draw.arc([(cx - 16, mouth_y - 8), (cx + 16, mouth_y + 10)], start=10, end=170, fill=(120, 40, 30), width=4)
    else:
        open_h = int(4 + mouth_level * 16)
        open_w = int(12 + mouth_level * 6)
        draw.ellipse(
            [(cx - open_w, mouth_y - open_h // 2), (cx + open_w, mouth_y + open_h)],
            fill=(127, 29, 29),
            outline=(20, 24, 48),
            width=3,
        )
        # Subtle tongue/teeth highlight
        if open_h > 9:
            draw.rectangle([(cx - 8, mouth_y - open_h // 2 + 2), (cx + 8, mouth_y - open_h // 2 + 6)], fill=(248, 250, 252))

    # Subtle animated gesturing hand when speaking
    if mouth_level > 0.15:
        hand_y = cy + 105 - int(mouth_level * 22)
        draw.ellipse(
            [(cx + 86, hand_y), (cx + 126, hand_y + 40)],
            fill=(243, 192, 156),
            outline=(20, 24, 48),
            width=3,
        )


def _draw_story_card(
    draw: ImageDraw.ImageDraw,
    scene: ReelScene,
    top_y: int,
    local_t: float,
    seg_dur: float,
    fonts: StoryFontPack,
    theme: dict[str, tuple[int, int, int]],
    width: int,
) -> None:
    """Draw animated vector UI mockups or visual storytelling cards."""
    anim = _ease_out_cubic(local_t / 0.30)
    y_off = int((1.0 - anim) * 45)
    card_y = max(560, top_y + 16) + y_off
    x0, x1 = 68, width - 68

    if scene.card_type == "prompt_demo":
        # Stylized AI Prompt Typing Window
        box_h = 460
        draw.rounded_rectangle([(x0, card_y), (x1, card_y + box_h)], radius=28, fill=(11, 18, 42), outline=theme["accent"], width=3)
        draw.text((x0 + 36, card_y + 28), "AI PROMPT", font=fonts.tag, fill=theme["accent"])

        # Typing box
        draw.rounded_rectangle(
            [(x0 + 32, card_y + 84), (x1 - 32, card_y + 290)],
            radius=20,
            fill=(19, 29, 64),
            outline=(71, 85, 105),
            width=2,
        )
        prompt_text = scene.ui_prompt or scene.caption or scene.heading
        chars = int(min(len(prompt_text), max(1, (local_t / 1.6) * len(prompt_text))))
        cursor = "|" if int(local_t * 3) % 2 == 0 else ""
        typed = prompt_text[:chars] + cursor
        t_lines = _wrap_text(draw, typed, fonts.body_bold, (x1 - x0) - 120)[:3]
        ty = card_y + 112
        for tl in t_lines:
            draw.text((x0 + 58, ty), tl, font=fonts.body_bold, fill=(248, 250, 252))
            ty += 50

        # Generate button + status pill
        btn_col = theme["yellow"] if local_t > 1.5 else theme["accent"]
        draw.rounded_rectangle(
            [(x0 + 32, card_y + 324), (x0 + 340, card_y + 402)],
            radius=20,
            fill=btn_col,
        )
        btn_txt = ">> GENERATED!" if local_t > 1.65 else ">> GENERATING..."
        draw.text((x0 + 58, card_y + 346), btn_txt, font=fonts.body_bold, fill=(10, 14, 30))

    elif scene.card_type == "browser_live":
        # Browser window transitioning to LIVE URL + toast notification
        box_h = 560
        draw.rounded_rectangle([(x0, card_y), (x1, card_y + box_h)], radius=28, fill=(11, 18, 42))
        draw.rounded_rectangle([(x0, card_y), (x1, card_y + 72)], radius=28, fill=(22, 34, 72))
        draw.rectangle([(x0, card_y + 40), (x1, card_y + 72)], fill=(22, 34, 72))
        draw.rounded_rectangle([(x0, card_y), (x1, card_y + box_h)], radius=28, outline=theme["accent"], width=3)

        for i, c in enumerate([(239, 68, 68), (245, 158, 11), (34, 197, 94)]):
            draw.ellipse([(x0 + 30 + i * 32, card_y + 26), (x0 + 50 + i * 32, card_y + 46)], fill=c)

        is_live = local_t > 1.1
        url_txt = (scene.ui_url or "app.netlify.app") if is_live else "localhost:3000"
        draw.rounded_rectangle([(x0 + 150, card_y + 16), (x1 - 150, card_y + 56)], radius=14, fill=(10, 16, 36))
        draw.text((x0 + 172, card_y + 22), url_txt[:28], font=fonts.small, fill=(226, 232, 240))

        # LIVE badge
        badge_col = (34, 197, 94) if is_live else (100, 116, 139)
        draw.rounded_rectangle([(x1 - 130, card_y + 16), (x1 - 24, card_y + 56)], radius=14, fill=badge_col)
        draw.text((x1 - 110, card_y + 21), "LIVE" if is_live else "DEV", font=fonts.small, fill=(10, 14, 24))

        # Inner UI preview items with drawn vector checkmark circle
        iy = card_y + 110
        items = scene.bullets or [scene.heading, scene.caption or "Ready in seconds"]
        for b_idx, item in enumerate(items[:3]):
            if local_t < b_idx * 0.45:
                continue
            draw.rounded_rectangle([(x0 + 36, iy), (x1 - 36, iy + 86)], radius=18, fill=(20, 32, 70))
            cx_chk, cy_chk = x0 + 74, iy + 43
            draw.ellipse([(cx_chk - 16, cy_chk - 16), (cx_chk + 16, cy_chk + 16)], fill=(16, 185, 129))
            draw.line([(cx_chk - 8, cy_chk), (cx_chk - 2, cy_chk + 7), (cx_chk + 9, cy_chk - 7)], fill=(10, 14, 24), width=4)
            for bl in _wrap_text(draw, item, fonts.body_bold, (x1 - x0) - 160)[:1]:
                draw.text((x0 + 106, iy + 22), bl, font=fonts.body_bold, fill=(248, 250, 252))
            iy += 104

        # Sliding notification toast
        if local_t > 1.3 and scene.ui_toast:
            toast_anim = _ease_out_cubic((local_t - 1.3) / 0.3)
            tx = int((1.0 - toast_anim) * 160)
            ty = card_y + box_h - 118
            draw.rounded_rectangle(
                [(x0 + 40 + tx, ty), (x1 - 40 + tx, ty + 86)],
                radius=20,
                fill=(16, 185, 129),
                outline=(255, 255, 255),
                width=2,
            )
            draw.ellipse([(x0 + 66 + tx, ty + 28), (x0 + 96 + tx, ty + 58)], fill=(250, 204, 21))
            draw.text((x0 + 112 + tx, ty + 24), scene.ui_toast[:34], font=fonts.body_bold, fill=(6, 20, 14))

    elif scene.card_type == "flow_steps":
        steps = scene.flow_items or scene.bullets or [scene.heading, scene.caption]
        step_h = 132
        gap = 46
        for idx, st in enumerate(steps[:3]):
            delay = idx * 0.5
            if local_t < delay:
                continue
            sa = _ease_out_cubic((local_t - delay) / 0.28)
            sx = int((1.0 - sa) * 60)
            sy = card_y + idx * (step_h + gap)
            draw.rounded_rectangle(
                [(x0 + sx, sy), (x1 + sx, sy + step_h)],
                radius=24,
                fill=(11, 18, 42),
                outline=theme["yellow"] if idx == len(steps[:3]) - 1 else theme["accent"],
                width=3,
            )
            draw.rounded_rectangle([(x0 + 24 + sx, sy + 32), (x0 + 102 + sx, sy + 98)], radius=16, fill=theme["yellow"])
            draw.text((x0 + 42 + sx, sy + 44), f"0{idx + 1}", font=fonts.card_title, fill=(10, 14, 28))
            for bl in _wrap_text(draw, st, fonts.body_bold, (x1 - x0) - 160)[:2]:
                draw.text((x0 + 126 + sx, sy + 42), bl, font=fonts.body_bold, fill=(248, 250, 252))
            if idx < len(steps[:3]) - 1:
                ax = width // 2
                draw.text((ax - 12, sy + step_h + 4), "↓", font=fonts.card_title, fill=theme["yellow"])

    elif scene.card_type == "code":
        box_h = 540
        draw.rounded_rectangle([(x0, card_y), (x1, card_y + box_h)], radius=28, fill=(11, 16, 32))
        draw.rounded_rectangle([(x0, card_y), (x1, card_y + 60)], radius=28, fill=(22, 31, 56))
        draw.rectangle([(x0, card_y + 34), (x1, card_y + 60)], fill=(22, 31, 56))
        draw.rounded_rectangle([(x0, card_y), (x1, card_y + box_h)], radius=28, outline=theme["accent"], width=3)
        for i, c in enumerate([(239, 68, 68), (245, 158, 11), (34, 197, 94)]):
            draw.ellipse([(x0 + 28 + i * 32, card_y + 20), (x0 + 48 + i * 32, card_y + 40)], fill=c)
        lines = scene.code_lines[:7]
        vis = int(min(len(lines), 1 + (local_t / max(1.0, seg_dur * 0.65)) * max(1, len(lines))))
        cy = card_y + 88
        for cline in lines[:vis]:
            _draw_code_line(draw, x0 + 36, cy, cline[:42], fonts.mono)
            cy += 58

    elif scene.card_type == "comparison":
        ph = 240
        gap = 44
        for idx, (title, pts, col) in enumerate([
            (scene.left_title or "BEFORE", scene.left_points, (248, 113, 113)),
            (scene.right_title or "WITH AI", scene.right_points, theme["yellow"]),
        ]):
            py = card_y + idx * (ph + gap)
            draw.rounded_rectangle([(x0, py), (x1, py + ph)], radius=24, fill=(11, 18, 42), outline=col, width=3)
            draw.text((x0 + 32, py + 22), title, font=fonts.card_title, fill=col)
            iy = py + 82
            for pt in pts[:3]:
                draw.text((x0 + 36, iy), f"• {pt[:36]}", font=fonts.body, fill=(241, 245, 249))
                iy += 46

    elif scene.card_type == "stat":
        box_h = 440
        draw.rounded_rectangle([(x0, card_y), (x1, card_y + box_h)], radius=32, fill=(11, 18, 42), outline=theme["yellow"], width=4)
        sv = scene.stat_value or "10x"
        sb = draw.textbbox((0, 0), sv, font=fonts.stat_big)
        draw.text(((width - (sb[2] - sb[0])) // 2, card_y + 85), sv, font=fonts.stat_big, fill=theme["yellow"])
        ly = card_y + 265
        for ll in _wrap_text(draw, scene.stat_label, fonts.card_title, width - 220)[:2]:
            lb = draw.textbbox((0, 0), ll, font=fonts.card_title)
            draw.text(((width - (lb[2] - lb[0])) // 2, ly), ll, font=fonts.card_title, fill=(248, 250, 252))
            ly += 52

    else:
        items = scene.bullets or [scene.heading]
        ch, gap = 132, 24
        for idx, b in enumerate(items[:4]):
            if local_t < idx * 0.45:
                continue
            by = card_y + idx * (ch + gap)
            draw.rounded_rectangle([(x0, by), (x1, by + ch)], radius=22, fill=(11, 18, 42), outline=theme["accent"], width=3)
            draw.text((x0 + 30, by + 40), "→", font=fonts.card_title, fill=theme["yellow"])
            b_lines = _wrap_text(draw, b, fonts.body_bold, (x1 - x0) - 130)[:2]
            ty = by + (42 if len(b_lines) == 1 else 24)
            for bl in b_lines:
                draw.text((x0 + 88, ty), bl, font=fonts.body_bold, fill=(248, 250, 252))
                ty += 46


def render_story_reel_video(
    script: ReelScript,
    voice_bundle: VoiceBundle,
    output_mp4: Path,
    settings: Settings,
) -> Path:
    """Render @aiexposd-inspired 2D storytelling Reel with lip-synced mascot & SFX."""
    width, height, fps = settings.width, settings.height, settings.fps
    total_dur = max(voice_bundle.total_duration + 0.35, 3.0)
    total_frames = int(math.ceil(total_dur * fps))

    theme = STORY_THEMES.get(script.category, STORY_THEMES["ai"])
    fonts = StoryFontPack()
    base_bg = _make_cobalt_bg(width, height, theme)
    mouth_levels = _compute_frame_mouth_levels(voice_bundle.master_audio_path, fps, total_frames)

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    tracks, sfx = ensure_sound_assets(settings.music_dir, settings.sfx_dir)
    custom = [
        p
        for p in sorted(settings.music_dir.glob("*.mp3"))
        if p.name not in ("coding_lofi_tech.mp3", "ai_cyber_pulse.mp3", "market_tech_drive.mp3")
    ]
    bg_music = custom[0] if custom else tracks.get(script.category, tracks["ai"])

    cmd = [
        ffmpeg_exe,
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-s",
        f"{width}x{height}",
        "-pix_fmt",
        "rgb24",
        "-r",
        str(fps),
        "-i",
        "-",
        "-i",
        str(voice_bundle.master_audio_path),
    ]

    filter_parts: list[str] = ["[1:a]volume=1.0[voice]"]
    mix_labels: list[str] = ["[voice]"]
    next_idx = 2

    if bg_music and bg_music.exists():
        cmd.extend(["-stream_loop", "-1", "-t", f"{total_dur:.3f}", "-i", str(bg_music)])
        filter_parts.append(f"[{next_idx}:a]volume=0.13[bgm]")
        mix_labels.append("[bgm]")
        next_idx += 1

    # Add pop / whoosh / typing / notification chime SFX at exact scene moments
    for seg in voice_bundle.segments:
        base_sfx = sfx["pop"] if seg.kind in ("hook", "cta") else sfx["whoosh"]
        if base_sfx.exists():
            delay_ms = max(0, int(seg.start_sec * 1000))
            cmd.extend(["-i", str(base_sfx)])
            lbl = f"[sfx{next_idx}]"
            vol = "0.26" if seg.kind in ("hook", "cta") else "0.30"
            filter_parts.append(f"[{next_idx}:a]volume={vol},adelay={delay_ms}|{delay_ms}{lbl}")
            mix_labels.append(lbl)
            next_idx += 1

        if seg.kind == "scene" and 0 <= seg.scene_index < len(script.scenes):
            sc = script.scenes[seg.scene_index]
            if sc.card_type == "prompt_demo" and sfx["typing"].exists():
                t_ms = max(0, int((seg.start_sec + 0.15) * 1000))
                cmd.extend(["-i", str(sfx["typing"])])
                lbl = f"[typ{next_idx}]"
                filter_parts.append(f"[{next_idx}:a]volume=0.25,adelay={t_ms}|{t_ms}{lbl}")
                mix_labels.append(lbl)
                next_idx += 1
            elif sc.card_type == "browser_live" and sc.ui_toast and sfx["chime"].exists():
                c_ms = max(0, int((seg.start_sec + 1.3) * 1000))
                cmd.extend(["-i", str(sfx["chime"])])
                lbl = f"[chm{next_idx}]"
                filter_parts.append(f"[{next_idx}:a]volume=0.28,adelay={c_ms}|{c_ms}{lbl}")
                mix_labels.append(lbl)
                next_idx += 1

    if len(mix_labels) > 1:
        filter_parts.append(
            f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0,"
            f"alimiter=limit=0.95[aout]"
        )
        cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", "0:v:0", "-map", "[aout]"])
    else:
        cmd.extend(["-map", "0:v:0", "-map", "1:a:0"])

    cmd.extend(
        [
            "-loglevel",
            "error",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            "-shortest",
            str(output_mp4),
        ]
    )

    log_path = output_mp4.with_suffix(".ffmpeg.log")
    with log_path.open("wb") as log_file:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=log_file,
        )
        assert proc.stdin is not None
        try:
            for frame_idx in range(total_frames):
                t = frame_idx / fps
                frame = base_bg.copy()
                draw = ImageDraw.Draw(frame)

                # Subtle ambient stars/dots
                for di in range(18):
                    dx = int((di * 197 + t * 14) % (width - 60)) + 30
                    dy = int(120 + (di * 163 - t * 18) % (height - 260))
                    draw.ellipse([(dx, dy), (dx + 4, dy + 4)], fill=(147, 197, 253))

                # Top progress bar
                draw.rounded_rectangle([(68, 62), (width - 68, 70)], radius=4, fill=(30, 58, 138))
                fill_x = int(68 + (width - 136) * max(0.02, min(1.0, t / total_dur)))
                draw.rounded_rectangle([(68, 62), (fill_x, 70)], radius=4, fill=theme["yellow"])

                seg = _find_active_segment(voice_bundle.segments, t)
                local_t = max(0.0, t - seg.start_sec)
                seg_dur = max(0.5, seg.end_sec - seg.start_sec)

                # Monospace tag top-left + watermark top-right
                if seg.kind == "hook":
                    tag = "// true story"
                    spoken_h = script.hook_hinglish or script.hook_subtitle
                    hw, hy = script.hook_title, script.hook_subtitle
                elif seg.kind == "scene" and 0 <= seg.scene_index < len(script.scenes):
                    sc = script.scenes[seg.scene_index]
                    tag = sc.tag
                    spoken_h = sc.spoken_hinglish or sc.caption or sc.heading
                    hw, hy = sc.headline_white, sc.headline_yellow
                else:
                    tag = "// take action"
                    spoken_h = script.cta_hinglish or script.cta_text
                    hw, hy = "COMMENT NOW", script.cta_text

                draw.text((68, 92), tag, font=fonts.tag, fill=theme["tag"])
                if settings.brand_handle:
                    hb = draw.textbbox((0, 0), settings.brand_handle, font=fonts.watermark)
                    draw.text((width - 68 - (hb[2] - hb[0]), 94), settings.brand_handle, font=fonts.watermark, fill=(191, 219, 254))

                _draw_progressive_captions(draw, spoken_h, local_t, seg_dur, fonts, width - 136)
                head_bottom = _draw_two_tone_headline(draw, hw, hy, local_t, fonts, theme, width)

                if seg.kind == "hook":
                    # Hook scenario badge card
                    card_y = max(580, head_bottom + 24)
                    draw.rounded_rectangle([(68, card_y), (width - 68, card_y + 260)], radius=28, fill=(11, 18, 42), outline=theme["yellow"], width=3)
                    for i, line in enumerate(_wrap_text(draw, script.topic, fonts.card_title, width - 220)[:3]):
                        draw.text((108, card_y + 48 + i * 56), line, font=fonts.card_title, fill=(248, 250, 252))
                elif seg.kind == "scene" and 0 <= seg.scene_index < len(script.scenes):
                    _draw_story_card(draw, script.scenes[seg.scene_index], head_bottom, local_t, seg_dur, fonts, theme, width)
                else:
                    card_y = max(580, head_bottom + 24)
                    draw.rounded_rectangle([(68, card_y), (width - 68, card_y + 240)], radius=28, fill=(11, 18, 42), outline=theme["yellow"], width=4)
                    draw.text((108, card_y + 68), "SAVE • SHARE • FOLLOW", font=fonts.card_title, fill=theme["yellow"])
                    draw.text((108, card_y + 134), settings.brand_handle or "@codemarket.daily", font=fonts.body_bold, fill=(248, 250, 252))

                # Lip-synced 2D character anchored at bottom-left
                _draw_mascot(draw, t, mouth_levels[frame_idx], theme)
                proc.stdin.write(frame.tobytes())
        finally:
            proc.stdin.close()
        ret = proc.wait()

    if ret != 0:
        err_text = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
        raise RuntimeError(f"FFmpeg exited with code {ret}: {err_text}")
    log_path.unlink(missing_ok=True)
    return output_mp4
