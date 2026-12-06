"""Animated dark-mode tech motion-graphics Reel renderer (1080x1920 @ 30fps)."""

from __future__ import annotations

import math
import subprocess
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .config import Settings
from .script_generator import ReelScene, ReelScript
from .sound_design import select_music_track
from .voice_generator import SegmentTiming, VoiceBundle

# Category color themes: (bg_top, bg_horizon, primary_glow, secondary_glow, road_line)
THEMES: dict[str, dict[str, tuple[int, int, int]]] = {
    "coding": {
        "bg_top": (7, 10, 22),
        "bg_bottom": (14, 18, 38),
        "primary": (0, 229, 255),
        "secondary": (139, 92, 246),
        "road": (249, 115, 22),
        "badge": (14, 165, 233),
    },
    "ai": {
        "bg_top": (10, 7, 24),
        "bg_bottom": (22, 12, 42),
        "primary": (168, 85, 247),
        "secondary": (34, 211, 238),
        "road": (236, 72, 153),
        "badge": (168, 85, 247),
    },
    "market": {
        "bg_top": (6, 14, 14),
        "bg_bottom": (10, 26, 24),
        "primary": (16, 185, 129),
        "secondary": (245, 158, 11),
        "road": (245, 158, 11),
        "badge": (16, 185, 129),
    },
    "news": {
        "bg_top": (14, 9, 16),
        "bg_bottom": (28, 16, 28),
        "primary": (255, 107, 53),
        "secondary": (59, 130, 246),
        "road": (255, 115, 29),
        "badge": (239, 68, 68),
    },
}

CATEGORY_LABELS = {
    "coding": "CODING & DSA",
    "ai": "AI & AUTOMATION",
    "market": "TECH MARKET",
    "news": "TECH NEWS",
}


def _load_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    search_dirs = [
        Path(__file__).resolve().parent.parent / "assets" / "fonts",
        Path("C:/Windows/Fonts"),
        Path("/usr/share/fonts/truetype/dejavu"),
        Path("/usr/share/fonts/truetype/liberation"),
        Path("/usr/share/fonts/truetype/noto"),
    ]
    for name in candidates:
        for base in search_dirs:
            path = base / name
            if path.exists():
                try:
                    return ImageFont.truetype(str(path), size=size)
                except Exception:
                    continue
    return ImageFont.load_default()


class FontPack:
    """Preloaded cross-platform fonts (Windows + Linux/GitHub Actions)."""

    def __init__(self) -> None:
        bold = ["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"]
        regular = ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"]
        semi = ["segoeuisl.ttf", "segoeui.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"]
        mono = ["consolab.ttf", "consola.ttf", "DejaVuSansMono-Bold.ttf", "LiberationMono-Bold.ttf"]

        self.hook_title = _load_font(bold, 82)
        self.hook_sub = _load_font(semi, 42)
        self.scene_heading = _load_font(bold, 56)
        self.card_title = _load_font(bold, 42)
        self.body = _load_font(semi, 36)
        self.body_bold = _load_font(bold, 38)
        self.small = _load_font(semi, 28)
        self.badge = _load_font(bold, 28)
        self.code = _load_font(mono, 32)
        self.stat_big = _load_font(bold, 148)
        self.caption = _load_font(bold, 36)


def _ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        bbox = draw.textbbox((0, 0), candidate, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _make_base_background(
    width: int,
    height: int,
    theme: dict[str, tuple[int, int, int]],
) -> Image.Image:
    """Create vertical dark gradient + subtle ambient horizon glow."""
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]
    top = np.array(theme["bg_top"], dtype=np.float32)[None, None, :]
    bottom = np.array(theme["bg_bottom"], dtype=np.float32)[None, None, :]
    bg = top * (1.0 - y) + bottom * y

    # Ambient horizon glow centered at (width/2, 1140)
    yy, xx = np.mgrid[0:height, 0:width]
    dx = (xx - width * 0.5) / (width * 0.55)
    dy = (yy - 1140.0) / 420.0
    dist2 = dx * dx + dy * dy
    glow = np.exp(-dist2 * 1.8).astype(np.float32)[:, :, None]
    primary = np.array(theme["primary"], dtype=np.float32)[None, None, :]
    bg = np.clip(bg + glow * primary * 0.20, 0, 255).astype(np.uint8)
    return Image.fromarray(bg, mode="RGB")


def _draw_perspective_road(
    draw: ImageDraw.ImageDraw,
    t: float,
    width: int,
    height: int,
    theme: dict[str, tuple[int, int, int]],
) -> None:
    """Draw animated dark 3D perspective road & cyber-grid in lower canvas."""
    horizon_y = 1140
    vx = width // 2

    # Subtle horizon line
    p_col = theme["primary"]
    r_col = theme["road"]
    dim_grid = (
        int(p_col[0] * 0.25),
        int(p_col[1] * 0.25),
        int(p_col[2] * 0.25),
    )

    # Dark road trapezoid
    road_top_half = 48
    road_bot_half = 520
    draw.polygon(
        [
            (vx - road_top_half, horizon_y),
            (vx + road_top_half, horizon_y),
            (vx + road_bot_half, height),
            (vx - road_bot_half, height),
        ],
        fill=(10, 12, 20),
    )

    # Scrolling perspective horizontal grid lines
    speed = 0.9
    num_bands = 10
    for i in range(num_bands):
        phase = ((i / num_bands) + (t * speed)) % 1.0
        # Exponential depth projection for realistic perspective speed-up
        depth = phase ** 2.4
        y = int(horizon_y + depth * (height - horizon_y))
        if y <= horizon_y + 2:
            continue
        half_w = int(road_top_half + depth * (road_bot_half - road_top_half))
        # Side grid ticks outside road
        draw.line([(0, y), (vx - half_w, y)], fill=dim_grid, width=2)
        draw.line([(vx + half_w, y), (width, y)], fill=dim_grid, width=2)

    # Glowing road edges (orange/neon accent like road.to.offer style)
    draw.line(
        [(vx - road_top_half, horizon_y), (vx - road_bot_half, height)],
        fill=r_col,
        width=5,
    )
    draw.line(
        [(vx + road_top_half, horizon_y), (vx + road_bot_half, height)],
        fill=r_col,
        width=5,
    )

    # Animated dashed center lane markings
    num_dashes = 9
    for i in range(num_dashes):
        p0 = ((i / num_dashes) + (t * speed)) % 1.0
        p1 = min(1.0, p0 + 0.045)
        if p1 <= p0:
            continue
        d0 = p0 ** 2.4
        d1 = p1 ** 2.4
        y0 = int(horizon_y + d0 * (height - horizon_y))
        y1 = int(horizon_y + d1 * (height - horizon_y))
        if y1 - y0 < 4:
            continue
        w_half = max(3, int(3 + d0 * 9))
        draw.polygon(
            [(vx - w_half, y0), (vx + w_half, y0), (vx + w_half + 2, y1), (vx - w_half - 2, y1)],
            fill=(226, 232, 240),
        )

    # Subtle ambient floating particles above horizon
    for idx in range(14):
        px = int(((idx * 173 + t * (28 + (idx % 4) * 10)) % (width - 80)) + 40)
        py = int(200 + ((idx * 137 - t * (35 + (idx % 3) * 14)) % 880))
        rad = 2 + (idx % 3)
        draw.ellipse(
            [(px - rad, py - rad), (px + rad, py + rad)],
            fill=theme["secondary"] if idx % 2 else theme["primary"],
        )


def _draw_hud(
    draw: ImageDraw.ImageDraw,
    script: ReelScript,
    progress: float,
    fonts: FontPack,
    theme: dict[str, tuple[int, int, int]],
    width: int,
    brand_handle: str,
) -> None:
    """Draw top progress bar, category pill, and watermark inside IG safe zone."""
    # Progress bar track
    bar_x0, bar_x1, bar_y = 64, width - 64, 78
    draw.rounded_rectangle(
        [(bar_x0, bar_y), (bar_x1, bar_y + 8)],
        radius=4,
        fill=(30, 41, 59),
    )
    fill_x = int(bar_x0 + (bar_x1 - bar_x0) * max(0.02, min(1.0, progress)))
    draw.rounded_rectangle(
        [(bar_x0, bar_y), (fill_x, bar_y + 8)],
        radius=4,
        fill=theme["primary"],
    )

    # Category pill
    label = CATEGORY_LABELS.get(script.category, script.category.upper())
    bbox = draw.textbbox((0, 0), label, font=fonts.badge)
    pw = (bbox[2] - bbox[0]) + 44
    draw.rounded_rectangle(
        [(64, 114), (64 + pw, 168)],
        radius=27,
        fill=(18, 25, 42),
        outline=theme["primary"],
        width=2,
    )
    draw.text((86, 125), label, font=fonts.badge, fill=theme["primary"])

    # Brand handle on top-right
    if brand_handle:
        hb = draw.textbbox((0, 0), brand_handle, font=fonts.small)
        hw = hb[2] - hb[0]
        draw.text(
            (width - 64 - hw, 125),
            brand_handle,
            font=fonts.small,
            fill=(148, 163, 184),
        )


def _draw_hook_stage(
    draw: ImageDraw.ImageDraw,
    script: ReelScript,
    local_t: float,
    fonts: FontPack,
    theme: dict[str, tuple[int, int, int]],
    width: int,
) -> None:
    """Render bold animated hook title card."""
    anim = _ease_out_cubic(local_t / 0.45)
    y_shift = int((1.0 - anim) * 80)

    card_x0, card_x1 = 76, width - 76
    card_y0, card_y1 = 440 + y_shift, 960 + y_shift
    draw.rounded_rectangle(
        [(card_x0, card_y0), (card_x1, card_y1)],
        radius=36,
        fill=(14, 19, 34),
        outline=theme["primary"],
        width=4,
    )

    # Top accent bar inside card
    bar_w = int(220 * anim)
    if bar_w > 10:
        draw.rounded_rectangle(
            [(width // 2 - bar_w // 2, card_y0 + 52), (width // 2 + bar_w // 2, card_y0 + 62)],
            radius=5,
            fill=theme["road"],
        )

    # Wrapped hook title centered
    lines = _wrap_text(draw, script.hook_title, fonts.hook_title, width - 220)[:3]
    sub_lines = _wrap_text(draw, script.hook_subtitle, fonts.hook_sub, width - 240)[:2]
    total_text_h = len(lines) * 100 + (24 + len(sub_lines) * 54 if sub_lines else 0)
    card_inner_center = (card_y0 + 70 + card_y1) // 2
    y_cursor = max(card_y0 + 100, card_inner_center - total_text_h // 2)
    for line in lines:
        lb = draw.textbbox((0, 0), line, font=fonts.hook_title)
        lw = lb[2] - lb[0]
        lh = lb[3] - lb[1]
        draw.text(((width - lw) // 2, y_cursor), line, font=fonts.hook_title, fill=(248, 250, 252))
        y_cursor += lh + 24

    # Subtitle pill
    y_cursor += 18
    for sline in sub_lines:
        sb = draw.textbbox((0, 0), sline, font=fonts.hook_sub)
        sw = sb[2] - sb[0]
        draw.text(((width - sw) // 2, y_cursor), sline, font=fonts.hook_sub, fill=theme["primary"])
        y_cursor += 54


def _draw_code_line(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    line: str,
    font: ImageFont.ImageFont,
) -> None:
    """Lightweight syntax-colored code line rendering."""
    stripped = line.lstrip()
    if stripped.startswith("#") or stripped.startswith("//"):
        draw.text((x, y), line, font=font, fill=(100, 116, 139))
        return

    keywords = ("for ", "while ", "in ", "def ", "if ", "else:", "return ", "import ", "const ", "let ")
    color = (226, 232, 240)
    if any(stripped.startswith(k) for k in keywords):
        color = (56, 189, 248)
    elif "'" in line or '"' in line:
        color = (251, 191, 36)
    elif "=" in line:
        color = (167, 139, 250)
    draw.text((x, y), line, font=font, fill=color)


def _draw_scene_stage(
    draw: ImageDraw.ImageDraw,
    scene: ReelScene,
    scene_idx: int,
    total_scenes: int,
    local_t: float,
    seg_dur: float,
    fonts: FontPack,
    theme: dict[str, tuple[int, int, int]],
    width: int,
) -> None:
    """Render an animated dark glass scene card based on card_type."""
    anim = _ease_out_cubic(local_t / 0.35)
    y_shift = int((1.0 - anim) * 70)

    # Scene counter + heading
    counter = f"0{scene_idx + 1} / 0{total_scenes}"
    draw.text((76, 240 + y_shift), counter, font=fonts.badge, fill=theme["secondary"])

    h_lines = _wrap_text(draw, scene.heading, fonts.scene_heading, width - 152)[:2]
    hy = 282 + y_shift
    for hl in h_lines:
        draw.text((76, hy), hl, font=fonts.scene_heading, fill=(248, 250, 252))
        hy += 68

    card_top = hy + 28

    if scene.card_type == "comparison":
        # Two stacked dark glass panels + VS badge
        panel_h = 330
        gap = 56
        panels = [
            (card_top, scene.left_title or "OPTION A", scene.left_points, theme["primary"]),
            (card_top + panel_h + gap, scene.right_title or "OPTION B", scene.right_points, theme["secondary"]),
        ]
        for idx, (py, title, points, accent) in enumerate(panels):
            reveal = _ease_out_cubic((local_t - idx * 0.25) / 0.35)
            px_shift = int((1.0 - reveal) * (60 if idx == 0 else -60))
            draw.rounded_rectangle(
                [(72 + px_shift, py), (width - 72 + px_shift, py + panel_h)],
                radius=28,
                fill=(15, 21, 38),
                outline=accent,
                width=3,
            )
            draw.text((108 + px_shift, py + 28), title, font=fonts.card_title, fill=accent)
            iy = py + 95
            for p_idx, pt in enumerate(points[:3]):
                if local_t < idx * 0.25 + p_idx * 0.35:
                    continue
                wrapped = _wrap_text(draw, f"• {pt}", fonts.body, width - 220)[:2]
                for wl in wrapped:
                    draw.text((112 + px_shift, iy), wl, font=fonts.body, fill=(226, 232, 240))
                    iy += 46

        # Glowing VS badge centered accurately
        vs_y = card_top + panel_h + gap // 2
        draw.ellipse(
            [(width // 2 - 44, vs_y - 44), (width // 2 + 44, vs_y + 44)],
            fill=(15, 23, 42),
            outline=theme["road"],
            width=4,
        )
        vs_box = draw.textbbox((0, 0), "VS", font=fonts.card_title)
        vs_w = vs_box[2] - vs_box[0]
        vs_h = vs_box[3] - vs_box[1]
        draw.text(
            (width // 2 - vs_w // 2 - vs_box[0], vs_y - vs_h // 2 - vs_box[1]),
            "VS",
            font=fonts.card_title,
            fill=theme["road"],
        )

    elif scene.card_type == "code":
        box_h = 620
        # Window fill + header bar first, then clean outer border on top
        draw.rounded_rectangle(
            [(72, card_top), (width - 72, card_top + box_h)],
            radius=28,
            fill=(13, 17, 28),
        )
        draw.rounded_rectangle(
            [(72, card_top), (width - 72, card_top + 64)],
            radius=28,
            fill=(24, 31, 48),
        )
        draw.rectangle(
            [(72, card_top + 36), (width - 72, card_top + 64)],
            fill=(24, 31, 48),
        )
        draw.rounded_rectangle(
            [(72, card_top), (width - 72, card_top + box_h)],
            radius=28,
            outline=theme["primary"],
            width=3,
        )
        for dot_i, dot_col in enumerate([(239, 68, 68), (245, 158, 11), (34, 197, 94)]):
            cx = 114 + dot_i * 34
            cy = card_top + 32
            draw.ellipse([(cx - 10, cy - 10), (cx + 10, cy + 10)], fill=dot_col)
        lang_label = scene.code_lang.upper()
        lb = draw.textbbox((0, 0), lang_label, font=fonts.small)
        draw.text(
            (width - 104 - (lb[2] - lb[0]), card_top + 17),
            lang_label,
            font=fonts.small,
            fill=theme["primary"],
        )

        # Reveal code lines progressively
        lines = scene.code_lines[:8]
        total_lines = max(1, len(lines))
        visible_count = int(min(total_lines, 1 + (local_t / max(1.2, seg_dur * 0.65)) * total_lines))
        cy = card_top + 98
        for cline in lines[:visible_count]:
            _draw_code_line(draw, 108, cy, cline[:44], fonts.code)
            cy += 60

    elif scene.card_type == "stat":
        box_h = 560
        draw.rounded_rectangle(
            [(72, card_top), (width - 72, card_top + box_h)],
            radius=36,
            fill=(15, 21, 38),
            outline=theme["primary"],
            width=4,
        )
        stat_val = scene.stat_value or "10x"
        sb = draw.textbbox((0, 0), stat_val, font=fonts.stat_big)
        sw = sb[2] - sb[0]
        draw.text(
            ((width - sw) // 2, card_top + 115),
            stat_val,
            font=fonts.stat_big,
            fill=theme["primary"],
        )
        label_lines = _wrap_text(draw, scene.stat_label, fonts.card_title, width - 220)[:3]
        ly = card_top + 320
        for ll in label_lines:
            lb = draw.textbbox((0, 0), ll, font=fonts.card_title)
            draw.text(
                ((width - (lb[2] - lb[0])) // 2, ly),
                ll,
                font=fonts.card_title,
                fill=(241, 245, 249),
            )
            ly += 56

    else:
        # "bullets": staggered animated cards
        items = scene.bullets[:4]
        card_h = 152
        gap = 28
        for idx, bullet in enumerate(items):
            delay = idx * 0.55
            if local_t < delay:
                continue
            item_anim = _ease_out_cubic((local_t - delay) / 0.30)
            x_off = int((1.0 - item_anim) * 70)
            by = card_top + idx * (card_h + gap)
            draw.rounded_rectangle(
                [(72 + x_off, by), (width - 72 + x_off, by + card_h)],
                radius=24,
                fill=(15, 21, 38),
                outline=theme["primary"] if idx % 2 == 0 else theme["secondary"],
                width=3,
            )
            draw.text(
                (106 + x_off, by + 48),
                "→",
                font=fonts.card_title,
                fill=theme["road"],
            )
            b_lines = _wrap_text(draw, bullet, fonts.body_bold, width - 250)[:2]
            ty = by + (48 if len(b_lines) == 1 else 28)
            for bl in b_lines:
                draw.text((168 + x_off, ty), bl, font=fonts.body_bold, fill=(241, 245, 249))
                ty += 48


def _draw_cta_stage(
    draw: ImageDraw.ImageDraw,
    script: ReelScript,
    local_t: float,
    fonts: FontPack,
    theme: dict[str, tuple[int, int, int]],
    width: int,
) -> None:
    """Render closing Call-To-Action card."""
    anim = _ease_out_cubic(local_t / 0.35)
    y_shift = int((1.0 - anim) * 60)
    pulse = 3 + int(2 * math.sin(local_t * 6.0))

    card_y0, card_y1 = 460 + y_shift, 940 + y_shift
    draw.rounded_rectangle(
        [(84, card_y0), (width - 84, card_y1)],
        radius=36,
        fill=(15, 21, 38),
        outline=theme["primary"],
        width=pulse,
    )

    lines = _wrap_text(draw, script.cta_text, fonts.scene_heading, width - 240)[:3]
    y_cur = card_y0 + 115
    for line in lines:
        lb = draw.textbbox((0, 0), line, font=fonts.scene_heading)
        draw.text(
            ((width - (lb[2] - lb[0])) // 2, y_cur),
            line,
            font=fonts.scene_heading,
            fill=(248, 250, 252),
        )
        y_cur += 72

    pill = "SAVE  •  SHARE  •  FOLLOW"
    pb = draw.textbbox((0, 0), pill, font=fonts.badge)
    pw = pb[2] - pb[0] + 64
    px0 = (width - pw) // 2
    draw.rounded_rectangle(
        [(px0, card_y1 - 120), (px0 + pw, card_y1 - 58)],
        radius=31,
        fill=theme["road"],
    )
    draw.text((px0 + 32, card_y1 - 106), pill, font=fonts.badge, fill=(10, 12, 20))


def _draw_caption_bar(
    draw: ImageDraw.ImageDraw,
    caption_text: str,
    fonts: FontPack,
    theme: dict[str, tuple[int, int, int]],
    width: int,
) -> None:
    """Draw crisp high-contrast bottom caption pill safely above IG overlay UI."""
    if not caption_text:
        return
    lines = _wrap_text(draw, caption_text, fonts.caption, width - 190)[:2]
    if not lines:
        return

    line_h = 48
    box_h = len(lines) * line_h + 44
    box_y0 = 1430
    draw.rounded_rectangle(
        [(68, box_y0), (width - 68, box_y0 + box_h)],
        radius=26,
        fill=(9, 13, 24),
        outline=theme["secondary"],
        width=2,
    )
    ty = box_y0 + 22
    for line in lines:
        lb = draw.textbbox((0, 0), line, font=fonts.caption)
        lw = lb[2] - lb[0]
        draw.text(((width - lw) // 2, ty), line, font=fonts.caption, fill=(248, 250, 252))
        ty += line_h


def _find_active_segment(segments: list[SegmentTiming], t: float) -> SegmentTiming:
    for seg in segments:
        if seg.start_sec <= t <= seg.end_sec:
            return seg
    return segments[-1]


def _pick_background_music(
    category: str,
    music_dir: Path,
    sfx_dir: Path,
) -> tuple[Path | None, dict[str, Path]]:
    tracks, sfx = ensure_sound_assets(music_dir, sfx_dir)
    # Remove legacy basic sine loop if present so the richer studio beats are used
    legacy_loop = music_dir / "cyber_ambient_loop.mp3"
    if legacy_loop.exists():
        legacy_loop.unlink(missing_ok=True)

    # Prefer any user-added custom tracks first, otherwise use category-matched studio track
    custom = [
        p
        for p in sorted(music_dir.glob("*.mp3"))
        if p.name not in ("coding_lofi_tech.mp3", "ai_cyber_pulse.mp3", "market_tech_drive.mp3")
    ]
    if custom:
        return custom[0], sfx
    return tracks.get(category, tracks["ai"]), sfx


def render_reel_video(
    script: ReelScript,
    voice_bundle: VoiceBundle,
    output_mp4: Path,
    settings: Settings,
) -> Path:
    """Render synchronized 1080x1920 MP4 with Hindi voiceover and optional music."""
    width, height, fps = settings.width, settings.height, settings.fps
    total_dur = max(voice_bundle.total_duration + 0.35, 3.0)
    total_frames = int(math.ceil(total_dur * fps))

    theme = THEMES.get(script.category, THEMES["ai"])
    fonts = FontPack()
    base_bg = _make_base_background(width, height, theme)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    bg_music, sfx = select_music_track(
        script.category,
        settings.music_dir,
        settings.sfx_dir,
        preference=settings.music_track,
    )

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
        "-",  # input 0: video from stdin
        "-i",
        str(voice_bundle.master_audio_path),  # input 1: Hindi voiceover
    ]

    filter_parts: list[str] = ["[1:a]volume=1.0[voice]"]
    mix_labels: list[str] = ["[voice]"]
    next_idx = 2

    if bg_music and bg_music.exists():
        cmd.extend(["-stream_loop", "-1", "-t", f"{total_dur:.3f}", "-i", str(bg_music)])
        filter_parts.append(f"[{next_idx}:a]volume=0.13[bgm]")
        mix_labels.append("[bgm]")
        next_idx += 1

    # Add realistic transition SFX (pop on hook/cta, whoosh on scene transitions)
    for seg in voice_bundle.segments:
        sfx_path = sfx["pop"] if seg.kind in ("hook", "cta") else sfx["whoosh"]
        if not sfx_path.exists():
            continue
        delay_ms = max(0, int(seg.start_sec * 1000))
        cmd.extend(["-i", str(sfx_path)])
        sfx_label = f"[sfx{next_idx}]"
        sfx_vol = "0.26" if seg.kind in ("hook", "cta") else "0.32"
        filter_parts.append(f"[{next_idx}:a]volume={sfx_vol},adelay={delay_ms}|{delay_ms}{sfx_label}")
        mix_labels.append(sfx_label)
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

        total_scenes = max(1, len(script.scenes))
        try:
            for frame_idx in range(total_frames):
                t = frame_idx / fps
                frame = base_bg.copy()
                draw = ImageDraw.Draw(frame)

                _draw_perspective_road(draw, t, width, height, theme)
                _draw_hud(
                    draw,
                    script,
                    progress=t / total_dur,
                    fonts=fonts,
                    theme=theme,
                    width=width,
                    brand_handle=settings.brand_handle,
                )

                seg = _find_active_segment(voice_bundle.segments, t)
                local_t = max(0.0, t - seg.start_sec)
                seg_dur = max(0.5, seg.end_sec - seg.start_sec)

                caption_text = ""
                if seg.kind == "hook":
                    _draw_hook_stage(draw, script, local_t, fonts, theme, width)
                    caption_text = "Hindi Tech Explainer • 30s Breakdown"
                elif seg.kind == "scene" and 0 <= seg.scene_index < len(script.scenes):
                    scene = script.scenes[seg.scene_index]
                    _draw_scene_stage(
                        draw,
                        scene,
                        seg.scene_index,
                        total_scenes,
                        local_t,
                        seg_dur,
                        fonts,
                        theme,
                        width,
                    )
                    caption_text = scene.caption
                else:
                    _draw_cta_stage(draw, script, local_t, fonts, theme, width)
                    caption_text = "Follow for daily Hindi Tech Reels!"

                _draw_caption_bar(draw, caption_text, fonts, theme, width)
                proc.stdin.write(frame.tobytes())
        finally:
            proc.stdin.close()

        ret = proc.wait()

    if ret != 0:
        err_text = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
        raise RuntimeError(f"FFmpeg exited with code {ret}: {err_text}")
    log_path.unlink(missing_ok=True)

    return output_mp4
