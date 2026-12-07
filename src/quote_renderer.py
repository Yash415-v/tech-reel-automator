"""Moody letterboxed 16:9-on-9:16 quote Reel renderer & real-clip editor."""

from __future__ import annotations

import math
import re
import subprocess
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .video_renderer import _load_font, _wrap_text

SR = 44100


def _probe_video_duration(ffmpeg_exe: str, video_path: Path) -> float:
    proc = subprocess.run(
        [ffmpeg_exe, "-i", str(video_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr)
    if not match:
        return 10.0
    h, m, s = float(match.group(1)), float(match.group(2)), float(match.group(3))
    return h * 3600 + m * 60 + s


def _create_quote_overlay_png(
    out_png: Path,
    line1_gold: str,
    line2_white: str,
) -> Path:
    """Render crisp 1080x1920 transparent PNG containing centered two-line quote."""
    overlay = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font_quote = _load_font(
        ["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"],
        34,
    )

    l1_lines = _wrap_text(draw, line1_gold, font_quote, 940)[:2]
    l2_lines = _wrap_text(draw, line2_white, font_quote, 940)[:2]

    all_rows: list[tuple[str, tuple[int, int, int, int]]] = [
        (txt, (245, 200, 66, 255)) for txt in l1_lines
    ] + [
        (txt, (248, 250, 252, 255)) for txt in l2_lines
    ]

    line_h = 46
    total_h = len(all_rows) * line_h
    y_cur = (1920 - total_h) // 2

    for txt, col in all_rows:
        bb = draw.textbbox((0, 0), txt, font=font_quote)
        tw = bb[2] - bb[0]
        tx = (1080 - tw) // 2
        draw.text((tx + 2, y_cur + 2), txt, font=font_quote, fill=(0, 0, 0, 220))
        draw.text((tx, y_cur), txt, font=font_quote, fill=col)
        y_cur += line_h

    overlay.save(out_png)
    return out_png


def edit_uploaded_clip(
    raw_video_path: Path,
    out_mp4: Path,
    line1_gold: str,
    line2_white: str,
    audio_path: Path | None = None,
    max_duration: float = 12.0,
) -> Path:
    """Trim uploaded clip, apply moody dark grade + 16:9-on-9:16 letterbox + quote."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    src_dur = _probe_video_duration(ffmpeg_exe, raw_video_path)
    target_dur = min(max_duration, max(3.0, src_dur))
    # Trim from 15% in if clip is noticeably longer than max_duration to skip intro wobble
    start_sec = max(0.0, (src_dur - target_dur) * 0.25) if src_dur > max_duration + 2.0 else 0.0

    overlay_png = out_mp4.parent / "_quote_overlay.png"
    _create_quote_overlay_png(overlay_png, line1_gold, line2_white)

    cmd = [
        ffmpeg_exe,
        "-y",
        "-ss",
        f"{start_sec:.2f}",
        "-t",
        f"{target_dur:.2f}",
        "-i",
        str(raw_video_path),
        "-loop",
        "1",
        "-i",
        str(overlay_png),
    ]

    if audio_path and audio_path.exists():
        cmd.extend(["-stream_loop", "-1", "-t", f"{target_dur:.2f}", "-i", str(audio_path)])

    v_filter = (
        "[0:v]scale=1080:608:force_original_aspect_ratio=increase,"
        "crop=1080:608,"
        "eq=brightness=-0.05:contrast=1.12:saturation=0.82,"
        "pad=1080:1920:0:656:black[bg];"
        "[bg][1:v]overlay=0:0:shortest=1[vout]"
    )

    if audio_path and audio_path.exists():
        fade_out_start = max(0.5, target_dur - 0.8)
        a_filter = f"[2:a]afade=t=in:st=0:d=0.4,afade=t=out:st={fade_out_start:.2f}:d=0.8[aout]"
        cmd.extend(["-filter_complex", f"{v_filter};{a_filter}", "-map", "[vout]", "-map", "[aout]"])
        cmd.extend(["-c:a", "aac", "-b:a", "192k"])
    else:
        # Silent output so user can attach any trending Instagram song directly in the IG app
        cmd.extend(["-filter_complex", v_filter, "-map", "[vout]", "-an"])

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
            "-r",
            "30",
            "-movflags",
            "+faststart",
            "-shortest",
            str(out_mp4),
        ]
    )

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            raise RuntimeError(f"FFmpeg quote edit failed ({proc.returncode}): {proc.stderr}")
    finally:
        overlay_png.unlink(missing_ok=True)

    return out_mp4


def _generate_moody_emotional_music(ffmpeg_exe: str, out_mp3: Path, dur: float = 12.0) -> None:
    """Warm, emotional slow minor piano & atmospheric pad (like acoustic/Bollywood lo-fi)."""
    n = int(SR * dur)
    rng = np.random.default_rng(314)
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)

    chords = [
        (185.00, 220.00, 277.18, 369.99),
        (146.83, 220.00, 293.66, 369.99),
        (220.00, 277.18, 329.63, 440.00),
        (164.81, 246.94, 329.63, 415.30),
    ]
    roots = [92.50, 73.42, 110.00, 82.41]
    seg_n = int(3.0 * SR)

    for b_idx, (ch, root) in enumerate(zip(chords, roots)):
        i0 = b_idx * seg_n
        i1 = min(n, (b_idx + 1) * seg_n)
        tl = np.arange(i1 - i0) / SR

        pad_env = np.minimum(1.0, tl / 0.35) * (0.85 + 0.15 * np.sin(2 * np.pi * 0.4 * tl))
        pad = np.sin(2 * np.pi * root * tl) * pad_env * 0.18
        left[i0:i1] += pad
        right[i0:i1] += pad

        for k, freq in enumerate(ch):
            note_start = i0 + int(k * 0.42 * SR)
            nlen = min(int(2.4 * SR), n - note_start)
            if nlen <= 0:
                continue
            tn = np.arange(nlen) / SR
            attack = np.minimum(1.0, tn / 0.03)
            decay = np.exp(-tn * 1.45)
            piano = (
                np.sin(2 * np.pi * freq * tn)
                + 0.25 * np.sin(2 * np.pi * freq * 2.0 * tn) * np.exp(-tn * 3.0)
            ) * attack * decay * 0.14
            pan = 0.85 if k % 2 == 0 else 1.15
            left[note_start : note_start + nlen] += piano * pan
            right[note_start : note_start + nlen] += piano * (2.0 - pan)

    rain = rng.normal(0.0, 0.008, n)
    left += rain
    right += rain

    fade = int(0.6 * SR)
    env = np.ones(n)
    env[:fade] = np.linspace(0, 1, fade)
    env[-fade:] = np.linspace(1, 0, fade)

    l_pcm = (np.clip(left * env, -0.92, 0.92) * 32767).astype(np.int16)
    r_pcm = (np.clip(right * env, -0.92, 0.92) * 32767).astype(np.int16)
    stereo = np.column_stack([l_pcm, r_pcm]).tobytes()

    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-f",
            "s16le",
            "-ar",
            str(SR),
            "-ac",
            "2",
            "-i",
            "-",
            "-af",
            "lowpass=f=3600,aecho=0.8:0.75:90:0.28",
            "-b:a",
            "192k",
            str(out_mp3),
        ],
        input=stereo,
        check=True,
        capture_output=True,
    )


def _make_moody_window_scene(w: int, h: int) -> Image.Image:
    """Create a moody backlit window + bare tree silhouette + dark room frame."""
    yy, xx = np.mgrid[0:h, 0:w]
    win_x0 = int(w * 0.42)
    sky_t = np.clip((yy / h), 0.0, 1.0)
    sky_r = 68 * (1.0 - sky_t) + 34 * sky_t
    sky_g = 78 * (1.0 - sky_t) + 42 * sky_t
    sky_b = 84 * (1.0 - sky_t) + 48 * sky_t
    arr = np.stack([sky_r, sky_g, sky_b], axis=-1).astype(np.float32)

    wall_mask = np.clip((win_x0 - xx) / 36.0, 0.0, 1.0)[:, :, None]
    arr = arr * (1.0 - wall_mask) + np.array([10.0, 8.0, 10.0], dtype=np.float32) * wall_mask

    glow = np.exp(-(((xx - w * 0.62) / (w * 0.25)) ** 2 + ((yy - h * 0.35) / (h * 0.35)) ** 2))[:, :, None]
    arr = np.clip(arr + glow * np.array([42.0, 46.0, 50.0], dtype=np.float32), 0, 255).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")
    d = ImageDraw.Draw(img)

    tree_col = (24, 28, 32)
    branches = [
        [(int(w * 0.52), h), (int(w * 0.56), int(h * 0.45)), (int(w * 0.63), int(h * 0.12))],
        [(int(w * 0.56), int(h * 0.45)), (int(w * 0.47), int(h * 0.18))],
        [(int(w * 0.59), int(h * 0.28)), (int(w * 0.72), int(h * 0.08))],
        [(int(w * 0.80), h), (int(w * 0.76), int(h * 0.52)), (int(w * 0.88), int(h * 0.22))],
        [(int(w * 0.76), int(h * 0.52)), (int(w * 0.66), int(h * 0.30))],
    ]
    for br in branches:
        d.line(br, fill=tree_col, width=7, joint="curve")

    d.line([(int(w * 0.72), 0), (int(w * 0.72), h)], fill=(18, 20, 22), width=6)

    sx, sy = int(w * 0.43), int(h * 0.48)
    sil = (11, 9, 12)
    d.rounded_rectangle([(sx - 95, sy + 55), (sx + 105, h)], radius=65, fill=sil)
    d.ellipse([(sx - 56, sy - 68), (sx + 56, sy + 50)], fill=sil)
    d.pieslice([(sx - 60, sy - 82), (sx + 60, sy + 4)], start=180, end=360, fill=sil)
    d.rounded_rectangle([(sx - 8, sy - 42), (sx + 92, sy - 24)], radius=8, fill=sil)
    d.arc([(sx - 58, sy - 82), (sx + 60, sy + 4)], start=275, end=355, fill=(92, 96, 102), width=3)

    return img.filter(ImageFilter.GaussianBlur(radius=1.1))


def render_quote_sample(
    out_mp4: Path,
    line1_gold: str,
    line2_white: str,
    duration: float = 11.0,
    fps: int = 30,
) -> Path:
    """Render 1080x1920 letterboxed 16:9 moody quote Reel with emotional music."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    music_mp3 = out_mp4.parent / "moody_music.mp3"
    _generate_moody_emotional_music(ffmpeg_exe, music_mp3, dur=duration)

    cw, ch = 1080, 608
    y_top = (1920 - ch) // 2
    scene_base = _make_moody_window_scene(int(cw * 1.06), int(ch * 1.06))

    font_quote = _load_font(["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"], 34)
    total_frames = int(math.ceil(duration * fps))
    rng = np.random.default_rng(7)

    cmd = [
        ffmpeg_exe,
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-s",
        "1080x1920",
        "-pix_fmt",
        "rgb24",
        "-r",
        str(fps),
        "-i",
        "-",
        "-i",
        str(music_mp3),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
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
        str(out_mp4),
    ]

    drops = [(int(rng.integers(int(cw * 0.43), cw)), int(rng.integers(0, ch)), int(rng.integers(14, 28))) for _ in range(42)]

    log_path = out_mp4.with_suffix(".ffmpeg.log")
    with log_path.open("wb") as log_file:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log_file)
        assert proc.stdin is not None
        try:
            for f_idx in range(total_frames):
                t = f_idx / fps
                zoom_frac = (t / duration) * 0.055
                crop_w = int(scene_base.width * (1.0 - zoom_frac))
                crop_h = int(scene_base.height * (1.0 - zoom_frac))
                cx0 = (scene_base.width - crop_w) // 2
                cy0 = (scene_base.height - crop_h) // 2
                clip = scene_base.crop((cx0, cy0, cx0 + crop_w, cy0 + crop_h)).resize((cw, ch), Image.Resampling.BILINEAR)

                cdraw = ImageDraw.Draw(clip)
                for dx0, dy0, dlen in drops:
                    ry = int((dy0 + t * 420) % ch)
                    rx = int((dx0 - t * 45) % cw)
                    if rx > int(cw * 0.43):
                        cdraw.line([(rx, ry), (rx - 4, ry + dlen)], fill=(125, 138, 148), width=2)

                l1_bb = cdraw.textbbox((0, 0), line1_gold, font=font_quote)
                l2_bb = cdraw.textbbox((0, 0), line2_white, font=font_quote)
                l1_x = (cw - (l1_bb[2] - l1_bb[0])) // 2
                l2_x = (cw - (l2_bb[2] - l2_bb[0])) // 2
                l1_y = ch // 2 - 42
                l2_y = ch // 2 + 6

                cdraw.text((l1_x + 2, l1_y + 2), line1_gold, font=font_quote, fill=(0, 0, 0))
                cdraw.text((l1_x, l1_y), line1_gold, font=font_quote, fill=(245, 200, 66))
                cdraw.text((l2_x + 2, l2_y + 2), line2_white, font=font_quote, fill=(0, 0, 0))
                cdraw.text((l2_x, l2_y), line2_white, font=font_quote, fill=(248, 250, 252))

                canvas = Image.new("RGB", (1080, 1920), (0, 0, 0))
                canvas.paste(clip, (0, y_top))
                proc.stdin.write(canvas.tobytes())
        finally:
            proc.stdin.close()
        ret = proc.wait()

    if ret != 0:
        err = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
        raise RuntimeError(f"FFmpeg error {ret}: {err}")
    log_path.unlink(missing_ok=True)
    return out_mp4
