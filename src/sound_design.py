"""Synthesize distinct studio-style royalty-free tech beats and transition SFX."""

from __future__ import annotations

import subprocess
from pathlib import Path

import imageio_ffmpeg
import numpy as np

SR = 44100


def _to_stereo_bytes(left: np.ndarray, right: np.ndarray | None = None) -> bytes:
    if right is None:
        right = left
    l_pcm = (np.clip(left, -0.95, 0.95) * 32767).astype(np.int16)
    r_pcm = (np.clip(right, -0.95, 0.95) * 32767).astype(np.int16)
    return np.column_stack([l_pcm, r_pcm]).tobytes()


def _render_mp3(ffmpeg_exe: str, stereo_bytes: bytes, out_mp3: Path, af: str = "") -> None:
    cmd = [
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
    ]
    if af:
        cmd.extend(["-af", af])
    cmd.extend(["-b:a", "192k", str(out_mp3)])
    subprocess.run(cmd, input=stereo_bytes, check=True, capture_output=True)


def _render_wav(ffmpeg_exe: str, stereo_bytes: bytes, out_wav: Path, af: str = "") -> None:
    cmd = [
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
    ]
    if af:
        cmd.extend(["-af", af])
    cmd.append(str(out_wav))
    subprocess.run(cmd, input=stereo_bytes, check=True, capture_output=True)


def _fm_epiano_chord(
    freqs: tuple[float, ...],
    t_local: np.ndarray,
    detune: float = 0.0025,
) -> tuple[np.ndarray, np.ndarray]:
    """Warm Rhodes-like electric piano chord with bell attack & stereo spread."""
    env = np.minimum(1.0, t_local / 0.025) * np.exp(-t_local * 0.65)
    left = np.zeros_like(t_local)
    right = np.zeros_like(t_local)
    for idx, f in enumerate(freqs):
        # Slight FM tine shimmer on attack
        tine = 0.35 * np.exp(-t_local * 7.0) * np.sin(2 * np.pi * f * 2.0 * t_local)
        vl = np.sin(2 * np.pi * f * (1.0 - detune) * t_local + tine)
        vr = np.sin(2 * np.pi * f * (1.0 + detune) * t_local + tine)
        if idx % 2 == 0:
            left += 0.6 * vl + 0.4 * vr
            right += 0.4 * vl + 0.6 * vr
        else:
            left += 0.4 * vl + 0.6 * vr
            right += 0.6 * vl + 0.4 * vr
    scale = (0.18 / max(1, len(freqs))) * env
    return left * scale, right * scale


def _add_soft_drums(
    left: np.ndarray,
    right: np.ndarray,
    dur: float,
    bpm: float,
    rng: np.random.Generator,
    hat_gain: float = 0.05,
    kick_gain: float = 0.22,
) -> None:
    """Layer warm lo-fi kick, muted snare, and subtle stereo hi-hats."""
    beat_sec = 60.0 / bpm
    n_samples = len(left)
    step_sec = beat_sec / 2.0  # eighth notes
    n_steps = int(dur / step_sec)

    for step in range(n_steps):
        idx0 = int(step * step_sec * SR)
        if idx0 >= n_samples:
            break

        # Kick on beats 0, 3, 4 (syncopated modern tech groove)
        bar_step = step % 8
        if bar_step in (0, 3, 4):
            k_len = min(int(0.16 * SR), n_samples - idx0)
            tk = np.arange(k_len) / SR
            freq_env = 52.0 + 95.0 * np.exp(-tk * 38.0)
            phase = 2 * np.pi * np.cumsum(freq_env) / SR
            kick = np.sin(phase) * np.exp(-tk * 18.0) * kick_gain
            left[idx0 : idx0 + k_len] += kick
            right[idx0 : idx0 + k_len] += kick

        # Soft clap/rim on 2 and 6
        if bar_step in (2, 6):
            s_len = min(int(0.09 * SR), n_samples - idx0)
            ts = np.arange(s_len) / SR
            noise = rng.normal(0.0, 1.0, s_len)
            snare = noise * np.exp(-ts * 42.0) * 0.09
            left[idx0 : idx0 + s_len] += snare * 0.9
            right[idx0 : idx0 + s_len] += snare * 1.1

        # Crisp soft hi-hat on every eighth note
        h_len = min(int(0.04 * SR), n_samples - idx0)
        th = np.arange(h_len) / SR
        hat = rng.normal(0.0, 1.0, h_len) * np.exp(-th * 95.0) * hat_gain
        pan = 0.85 if step % 2 == 0 else 1.15
        left[idx0 : idx0 + h_len] += hat * pan
        right[idx0 : idx0 + h_len] += hat * (2.0 - pan)


def _generate_lofi_tech(ffmpeg_exe: str, out_mp3: Path) -> None:
    """Warm chill Lo-Fi Rhodes + deep bass + soft beat (great for coding/AI)."""
    bpm = 90.0
    bar_sec = (60.0 / bpm) * 4.0
    dur = bar_sec * 4.0  # 4-bar seamless loop
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(42)

    chords = [
        (220.00, 261.63, 329.63, 392.00, 493.88),  # Am9
        (174.61, 220.00, 261.63, 329.63, 392.00),  # Fmaj9
        (130.81, 196.00, 246.94, 293.66, 329.63),  # Cmaj9
        (196.00, 246.94, 293.66, 329.63, 440.00),  # G6/9
    ]
    roots = [55.0, 43.65, 65.41, 49.0]

    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)
    bar_n = int(bar_sec * SR)

    for b_idx, (ch, root) in enumerate(zip(chords, roots)):
        i0 = b_idx * bar_n
        i1 = min(n, (b_idx + 1) * bar_n)
        tl = np.arange(i1 - i0) / SR
        cl, cr = _fm_epiano_chord(ch, tl)
        bass = np.sin(2 * np.pi * root * tl) * np.exp(-tl * 0.4) * 0.16
        left[i0:i1] += cl + bass
        right[i0:i1] += cr + bass

    _add_soft_drums(left, right, dur, bpm, rng, hat_gain=0.04, kick_gain=0.22)
    # Subtle warm room texture
    vinyl = rng.normal(0.0, 0.004, n)
    left += vinyl
    right += vinyl

    fade = int(0.04 * SR)
    env = np.ones(n)
    env[:fade] = np.linspace(0, 1, fade)
    env[-fade:] = np.linspace(1, 0, fade)
    _render_mp3(
        ffmpeg_exe,
        _to_stereo_bytes(left * env, right * env),
        out_mp3,
        af="lowpass=f=4500,aecho=0.8:0.7:45:0.18",
    )


def _generate_cyber_pulse(ffmpeg_exe: str, out_mp3: Path) -> None:
    """Modern dark cyber synth pluck + sub pulse + crisp groove (great for AI/news)."""
    bpm = 104.0
    bar_sec = (60.0 / bpm) * 4.0
    dur = bar_sec * 4.0
    n = int(SR * dur)
    rng = np.random.default_rng(108)

    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)

    arp_notes = [146.83, 220.00, 261.63, 293.66, 174.61, 220.00, 293.66, 349.23]
    step_sec = (60.0 / bpm) / 2.0
    total_steps = int(dur / step_sec)

    for s in range(total_steps):
        i0 = int(s * step_sec * SR)
        if i0 >= n:
            break
        p_len = min(int(step_sec * 1.4 * SR), n - i0)
        tp = np.arange(p_len) / SR
        freq = arp_notes[s % len(arp_notes)]
        if (s // 16) % 2 == 1:
            freq *= 0.8909  # drop a whole step on alternate bars
        pluck = (
            np.sin(2 * np.pi * freq * tp)
            + 0.4 * np.sin(2 * np.pi * freq * 2.0 * tp)
        ) * np.exp(-tp * 9.5) * 0.08
        pan = 0.7 if s % 2 == 0 else 1.3
        left[i0 : i0 + p_len] += pluck * pan
        right[i0 : i0 + p_len] += pluck * (2.0 - pan)

    # Warm sub pad underneath
    t_all = np.arange(n) / SR
    sub = np.sin(2 * np.pi * 73.42 * t_all) * 0.14
    left += sub
    right += sub

    _add_soft_drums(left, right, dur, bpm, rng, hat_gain=0.055, kick_gain=0.25)

    fade = int(0.04 * SR)
    env = np.ones(n)
    env[:fade] = np.linspace(0, 1, fade)
    env[-fade:] = np.linspace(1, 0, fade)
    _render_mp3(
        ffmpeg_exe,
        _to_stereo_bytes(left * env, right * env),
        out_mp3,
        af="lowpass=f=5200,aecho=0.8:0.65:60:0.22",
    )


def _generate_market_focus(ffmpeg_exe: str, out_mp3: Path) -> None:
    """Clean, confident corporate-tech plucks + deep bassline (great for market/news)."""
    bpm = 98.0
    bar_sec = (60.0 / bpm) * 4.0
    dur = bar_sec * 4.0
    n = int(SR * dur)
    rng = np.random.default_rng(77)

    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)
    chords = [
        (196.00, 246.94, 293.66, 369.99),  # Gmaj7
        (164.81, 196.00, 246.94, 293.66),  # Em7
        (130.81, 164.81, 196.00, 246.94),  # Cmaj7
        (146.83, 220.00, 261.63, 329.63),  # D9sus4
    ]
    bar_n = int(bar_sec * SR)
    for b_idx, ch in enumerate(chords):
        i0 = b_idx * bar_n
        i1 = min(n, (b_idx + 1) * bar_n)
        tl = np.arange(i1 - i0) / SR
        cl, cr = _fm_epiano_chord(ch, tl, detune=0.0018)
        left[i0:i1] += cl * 0.9
        right[i0:i1] += cr * 0.9

    _add_soft_drums(left, right, dur, bpm, rng, hat_gain=0.05, kick_gain=0.20)
    fade = int(0.04 * SR)
    env = np.ones(n)
    env[:fade] = np.linspace(0, 1, fade)
    env[-fade:] = np.linspace(1, 0, fade)
    _render_mp3(
        ffmpeg_exe,
        _to_stereo_bytes(left * env, right * env),
        out_mp3,
        af="lowpass=f=4800,aecho=0.8:0.7:50:0.15",
    )


def _generate_whoosh_sfx(ffmpeg_exe: str, out_wav: Path) -> None:
    """Smooth stereo whoosh + subtle low-end thump for scene transitions."""
    dur = 0.42
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(11)
    noise_l = rng.normal(0.0, 1.0, n)
    noise_r = rng.normal(0.0, 1.0, n)

    # Bell-shaped whoosh envelope peaking around 0.16s
    env = np.exp(-((t - 0.16) / 0.085) ** 2) * 0.45
    thump = np.sin(2 * np.pi * (95.0 - 45.0 * (t / dur)) * t) * np.exp(-t * 14.0) * 0.28
    left = noise_l * env + thump
    right = noise_r * env + thump
    _render_wav(
        ffmpeg_exe,
        _to_stereo_bytes(left, right),
        out_wav,
        af="bandpass=f=950:w=1100",
    )


def _generate_pop_sfx(ffmpeg_exe: str, out_wav: Path) -> None:
    """Crisp modern UI pop/chime for hook and CTA accents."""
    dur = 0.18
    n = int(SR * dur)
    t = np.arange(n) / SR
    freq = 640.0 + 380.0 * np.exp(-t * 35.0)
    phase = 2 * np.pi * np.cumsum(freq) / SR
    sig = (np.sin(phase) + 0.3 * np.sin(2.0 * phase)) * np.exp(-t * 28.0) * 0.42
    _render_wav(ffmpeg_exe, _to_stereo_bytes(sig, sig), out_wav)


def _generate_typing_sfx(ffmpeg_exe: str, out_wav: Path) -> None:
    """Short realistic mechanical keyboard typing burst for AI prompt demos."""
    dur = 1.6
    n = int(SR * dur)
    rng = np.random.default_rng(2026)
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)
    t_cursor = 0.05
    while t_cursor < dur - 0.12:
        idx0 = int(t_cursor * SR)
        k_len = min(int(0.032 * SR), n - idx0)
        tk = np.arange(k_len) / SR
        click = (
            rng.normal(0.0, 1.0, k_len) * 0.45
            + np.sin(2 * np.pi * rng.uniform(1100, 1750) * tk) * 0.35
        ) * np.exp(-tk * 140.0) * 0.35
        pan = rng.uniform(0.8, 1.2)
        left[idx0 : idx0 + k_len] += click * pan
        right[idx0 : idx0 + k_len] += click * (2.0 - pan)
        t_cursor += float(rng.uniform(0.065, 0.135))
    _render_wav(ffmpeg_exe, _to_stereo_bytes(left, right), out_wav, af="bandpass=f=1800:w=2200")


def _generate_chime_sfx(ffmpeg_exe: str, out_wav: Path) -> None:
    """Clean two-tone notification chime for live toast pop-ins."""
    dur = 0.45
    n = int(SR * dur)
    t = np.arange(n) / SR
    sig = np.zeros(n, dtype=np.float64)
    # Note 1: C6 (1046.5 Hz), Note 2: E6 (1318.5 Hz) after 0.11s
    sig += np.sin(2 * np.pi * 1046.5 * t) * np.exp(-t * 14.0) * 0.28
    shift = int(0.11 * SR)
    t2 = np.arange(n - shift) / SR
    sig[shift:] += np.sin(2 * np.pi * 1318.5 * t2) * np.exp(-t2 * 11.0) * 0.32
    _render_wav(ffmpeg_exe, _to_stereo_bytes(sig, sig), out_wav)


def ensure_sound_assets(music_dir: Path, sfx_dir: Path) -> tuple[dict[str, Path], dict[str, Path]]:
    """Create studio-style music loops and transition SFX if not already present."""
    music_dir.mkdir(parents=True, exist_ok=True)
    sfx_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    tracks = {
        "coding": music_dir / "coding_lofi_tech.mp3",
        "ai": music_dir / "ai_cyber_pulse.mp3",
        "market": music_dir / "market_tech_drive.mp3",
        "news": music_dir / "ai_cyber_pulse.mp3",
    }

    if not tracks["coding"].exists():
        _generate_lofi_tech(ffmpeg_exe, tracks["coding"])
    if not tracks["ai"].exists():
        _generate_cyber_pulse(ffmpeg_exe, tracks["ai"])
    if not tracks["market"].exists():
        _generate_market_focus(ffmpeg_exe, tracks["market"])

    whoosh = sfx_dir / "whoosh.wav"
    pop = sfx_dir / "pop.wav"
    typing = sfx_dir / "typing.wav"
    chime = sfx_dir / "chime.wav"
    if not whoosh.exists():
        _generate_whoosh_sfx(ffmpeg_exe, whoosh)
    if not pop.exists():
        _generate_pop_sfx(ffmpeg_exe, pop)
    if not typing.exists():
        _generate_typing_sfx(ffmpeg_exe, typing)
    if not chime.exists():
        _generate_chime_sfx(ffmpeg_exe, chime)

    return tracks, {"whoosh": whoosh, "pop": pop, "typing": typing, "chime": chime}
