"""Synthesize 5 distinct viral-style royalty-free tech Reel beats and transition SFX."""

from __future__ import annotations

import random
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
    cmd = [ffmpeg_exe, "-y", "-f", "s16le", "-ar", str(SR), "-ac", "2", "-i", "-"]
    if af:
        cmd.extend(["-af", af])
    cmd.extend(["-b:a", "192k", str(out_mp3)])
    subprocess.run(cmd, input=stereo_bytes, check=True, capture_output=True)


def _render_wav(ffmpeg_exe: str, stereo_bytes: bytes, out_wav: Path, af: str = "") -> None:
    cmd = [ffmpeg_exe, "-y", "-f", "s16le", "-ar", str(SR), "-ac", "2", "-i", "-"]
    if af:
        cmd.extend(["-af", af])
    cmd.append(str(out_wav))
    subprocess.run(cmd, input=stereo_bytes, check=True, capture_output=True)


def _fm_epiano_chord(
    freqs: tuple[float, ...],
    t_local: np.ndarray,
    detune: float = 0.0025,
) -> tuple[np.ndarray, np.ndarray]:
    env = np.minimum(1.0, t_local / 0.025) * np.exp(-t_local * 0.65)
    left = np.zeros_like(t_local)
    right = np.zeros_like(t_local)
    for idx, f in enumerate(freqs):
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
    trap_rolls: bool = False,
) -> None:
    beat_sec = 60.0 / bpm
    n_samples = len(left)
    step_sec = beat_sec / (4.0 if trap_rolls else 2.0)
    n_steps = int(dur / step_sec)

    for step in range(n_steps):
        idx0 = int(step * step_sec * SR)
        if idx0 >= n_samples:
            break

        bar_step = step % (16 if trap_rolls else 8)
        kick_hits = (0, 6, 10) if trap_rolls else (0, 3, 4)
        snare_hits = (4, 12) if trap_rolls else (2, 6)

        if bar_step in kick_hits:
            k_len = min(int(0.18 * SR), n_samples - idx0)
            tk = np.arange(k_len) / SR
            freq_env = 48.0 + 105.0 * np.exp(-tk * 36.0)
            phase = 2 * np.pi * np.cumsum(freq_env) / SR
            kick = np.sin(phase) * np.exp(-tk * 15.0) * kick_gain
            left[idx0 : idx0 + k_len] += kick
            right[idx0 : idx0 + k_len] += kick

        if bar_step in snare_hits:
            s_len = min(int(0.11 * SR), n_samples - idx0)
            ts = np.arange(s_len) / SR
            snare = rng.normal(0.0, 1.0, s_len) * np.exp(-ts * 38.0) * (0.13 if trap_rolls else 0.09)
            left[idx0 : idx0 + s_len] += snare * 0.9
            right[idx0 : idx0 + s_len] += snare * 1.1

        # Hi-hat: rapid trap rolls or smooth eighth-note groove
        if (not trap_rolls) or (bar_step % 2 == 0) or (bar_step in (13, 14, 15)):
            h_len = min(int(0.035 * SR), n_samples - idx0)
            th = np.arange(h_len) / SR
            hat = rng.normal(0.0, 1.0, h_len) * np.exp(-th * 105.0) * hat_gain
            pan = 0.82 if step % 2 == 0 else 1.18
            left[idx0 : idx0 + h_len] += hat * pan
            right[idx0 : idx0 + h_len] += hat * (2.0 - pan)


def _generate_docu_tension(ffmpeg_exe: str, out_mp3: Path) -> None:
    """01: Viral Storytelling / Documentary Suspense (clock tick + deep sub + minor piano)."""
    bpm = 100.0
    bar_sec = (60.0 / bpm) * 4.0
    dur = bar_sec * 4.0
    n = int(SR * dur)
    rng = np.random.default_rng(101)
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)

    # Deep dramatic sub bass hits (Dm -> Bb -> Gm -> A)
    roots = [73.42, 58.27, 49.00, 55.00]
    bar_n = int(bar_sec * SR)
    for b_idx, root in enumerate(roots):
        i0 = b_idx * bar_n
        i1 = min(n, (b_idx + 1) * bar_n)
        tl = np.arange(i1 - i0) / SR
        sub = (np.sin(2 * np.pi * root * tl) + 0.25 * np.sin(2 * np.pi * root * 2.0 * tl)) * np.exp(-tl * 0.55) * 0.22
        left[i0:i1] += sub
        right[i0:i1] += sub

        # Sparse cinematic piano notes on beats 1 and 3
        for beat_off, freq in [(0.0, root * 4.0), (bar_sec * 0.5, root * 6.0)]:
            p0 = i0 + int(beat_off * SR)
            plen = min(int(1.3 * SR), n - p0)
            if plen > 0:
                tp = np.arange(plen) / SR
                piano = (np.sin(2 * np.pi * freq * tp) + 0.35 * np.sin(2 * np.pi * freq * 2 * tp)) * np.exp(-tp * 2.8) * 0.14
                left[p0 : p0 + plen] += piano * 0.85
                right[p0 : p0 + plen] += piano * 1.15

    # Signature crisp documentary clock-tick every half-beat
    tick_sec = (60.0 / bpm) / 2.0
    for step in range(int(dur / tick_sec)):
        idx0 = int(step * tick_sec * SR)
        tlen = min(int(0.025 * SR), n - idx0)
        if tlen <= 0:
            break
        tt = np.arange(tlen) / SR
        f_tick = 2400.0 if step % 2 == 0 else 1750.0
        tick = np.sin(2 * np.pi * f_tick * tt) * np.exp(-tt * 150.0) * (0.08 if step % 2 == 0 else 0.045)
        pan = 0.75 if step % 2 == 0 else 1.25
        left[idx0 : idx0 + tlen] += tick * pan
        right[idx0 : idx0 + tlen] += tick * (2.0 - pan)

    _add_soft_drums(left, right, dur, bpm, rng, hat_gain=0.025, kick_gain=0.25)
    fade = int(0.04 * SR)
    env = np.ones(n)
    env[:fade] = np.linspace(0, 1, fade)
    env[-fade:] = np.linspace(1, 0, fade)
    _render_mp3(ffmpeg_exe, _to_stereo_bytes(left * env, right * env), out_mp3, af="lowpass=f=4800,aecho=0.8:0.75:65:0.25")


def _generate_lofi_creator(ffmpeg_exe: str, out_mp3: Path) -> None:
    """02: Warm Creator Lo-Fi (Rhodes chords + vinyl warmth + chill 90 BPM beat)."""
    bpm = 90.0
    bar_sec = (60.0 / bpm) * 4.0
    dur = bar_sec * 4.0
    n = int(SR * dur)
    rng = np.random.default_rng(42)

    chords = [
        (220.00, 261.63, 329.63, 392.00, 493.88),
        (174.61, 220.00, 261.63, 329.63, 392.00),
        (130.81, 196.00, 246.94, 293.66, 329.63),
        (196.00, 246.94, 293.66, 329.63, 440.00),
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
    vinyl = rng.normal(0.0, 0.004, n)
    left += vinyl
    right += vinyl

    fade = int(0.04 * SR)
    env = np.ones(n)
    env[:fade] = np.linspace(0, 1, fade)
    env[-fade:] = np.linspace(1, 0, fade)
    _render_mp3(ffmpeg_exe, _to_stereo_bytes(left * env, right * env), out_mp3, af="lowpass=f=4500,aecho=0.8:0.7:45:0.18")


def _generate_cyber_trap(ffmpeg_exe: str, out_mp3: Path) -> None:
    """03: High-Energy Tech / Motivation Phonk-Trap (128 BPM 808s + rapid hats + dark lead)."""
    bpm = 128.0
    bar_sec = (60.0 / bpm) * 4.0
    dur = bar_sec * 4.0
    n = int(SR * dur)
    rng = np.random.default_rng(808)
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)

    melody = [164.81, 196.00, 246.94, 196.00, 164.81, 220.00, 246.94, 293.66]
    step_sec = (60.0 / bpm) / 2.0
    for s in range(int(dur / step_sec)):
        i0 = int(s * step_sec * SR)
        if i0 >= n:
            break
        plen = min(int(step_sec * 1.2 * SR), n - i0)
        tp = np.arange(plen) / SR
        f = melody[s % len(melody)]
        if (s // 16) % 2 == 1:
            f *= 0.9438  # dark minor shift
        lead = (np.sin(2 * np.pi * f * tp) + 0.5 * np.tanh(2.2 * np.sin(2 * np.pi * f * 0.5 * tp))) * np.exp(-tp * 8.0) * 0.09
        pan = 0.72 if s % 2 == 0 else 1.28
        left[i0 : i0 + plen] += lead * pan
        right[i0 : i0 + plen] += lead * (2.0 - pan)

    _add_soft_drums(left, right, dur, bpm, rng, hat_gain=0.055, kick_gain=0.30, trap_rolls=True)
    fade = int(0.04 * SR)
    env = np.ones(n)
    env[:fade] = np.linspace(0, 1, fade)
    env[-fade:] = np.linspace(1, 0, fade)
    _render_mp3(ffmpeg_exe, _to_stereo_bytes(left * env, right * env), out_mp3, af="lowpass=f=5600,aecho=0.8:0.65:50:0.18")


def _generate_news_pulse(ffmpeg_exe: str, out_mp3: Path) -> None:
    """04: Fast Tech News & Market Drive (114 BPM arpeggio plucks + tight groove)."""
    bpm = 114.0
    bar_sec = (60.0 / bpm) * 4.0
    dur = bar_sec * 4.0
    n = int(SR * dur)
    rng = np.random.default_rng(108)
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)

    arp_notes = [146.83, 220.00, 261.63, 293.66, 174.61, 220.00, 293.66, 349.23]
    step_sec = (60.0 / bpm) / 2.0
    for s in range(int(dur / step_sec)):
        i0 = int(s * step_sec * SR)
        if i0 >= n:
            break
        p_len = min(int(step_sec * 1.4 * SR), n - i0)
        tp = np.arange(p_len) / SR
        freq = arp_notes[s % len(arp_notes)]
        if (s // 16) % 2 == 1:
            freq *= 0.8909
        pluck = (np.sin(2 * np.pi * freq * tp) + 0.4 * np.sin(2 * np.pi * freq * 2.0 * tp)) * np.exp(-tp * 9.5) * 0.085
        pan = 0.7 if s % 2 == 0 else 1.3
        left[i0 : i0 + p_len] += pluck * pan
        right[i0 : i0 + p_len] += pluck * (2.0 - pan)

    t_all = np.arange(n) / SR
    sub = np.sin(2 * np.pi * 73.42 * t_all) * 0.14
    left += sub
    right += sub
    _add_soft_drums(left, right, dur, bpm, rng, hat_gain=0.05, kick_gain=0.24)

    fade = int(0.04 * SR)
    env = np.ones(n)
    env[:fade] = np.linspace(0, 1, fade)
    env[-fade:] = np.linspace(1, 0, fade)
    _render_mp3(ffmpeg_exe, _to_stereo_bytes(left * env, right * env), out_mp3, af="lowpass=f=5200,aecho=0.8:0.65:60:0.20")


def _generate_minimal_kalimba(ffmpeg_exe: str, out_mp3: Path) -> None:
    """05: Clean Minimal Tech / SaaS Focus (airy pad + warm marimba plucks, ultra clean)."""
    bpm = 96.0
    bar_sec = (60.0 / bpm) * 4.0
    dur = bar_sec * 4.0
    n = int(SR * dur)
    rng = np.random.default_rng(77)
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)

    # Warm pad chords
    chords = [
        (196.00, 246.94, 293.66, 369.99),
        (164.81, 196.00, 246.94, 293.66),
        (130.81, 164.81, 196.00, 246.94),
        (146.83, 220.00, 261.63, 329.63),
    ]
    bar_n = int(bar_sec * SR)
    for b_idx, ch in enumerate(chords):
        i0 = b_idx * bar_n
        i1 = min(n, (b_idx + 1) * bar_n)
        tl = np.arange(i1 - i0) / SR
        cl, cr = _fm_epiano_chord(ch, tl, detune=0.0018)
        left[i0:i1] += cl * 0.75
        right[i0:i1] += cr * 0.75

    # Soft kalimba/marimba plucks on top
    notes = [392.00, 493.88, 587.33, 493.88, 329.63, 392.00, 493.88, 587.33]
    step_sec = (60.0 / bpm) / 2.0
    for s in range(int(dur / step_sec)):
        if s % 3 == 2:
            continue
        i0 = int(s * step_sec * SR)
        if i0 >= n:
            break
        plen = min(int(0.45 * SR), n - i0)
        tp = np.arange(plen) / SR
        f = notes[s % len(notes)]
        kal = (np.sin(2 * np.pi * f * tp) + 0.2 * np.sin(2 * np.pi * f * 3.0 * tp)) * np.exp(-tp * 10.0) * 0.08
        pan = 0.8 if s % 2 == 0 else 1.2
        left[i0 : i0 + plen] += kal * pan
        right[i0 : i0 + plen] += kal * (2.0 - pan)

    _add_soft_drums(left, right, dur, bpm, rng, hat_gain=0.03, kick_gain=0.17)
    fade = int(0.04 * SR)
    env = np.ones(n)
    env[:fade] = np.linspace(0, 1, fade)
    env[-fade:] = np.linspace(1, 0, fade)
    _render_mp3(ffmpeg_exe, _to_stereo_bytes(left * env, right * env), out_mp3, af="lowpass=f=4800,aecho=0.8:0.7:50:0.16")


def _generate_whoosh_sfx(ffmpeg_exe: str, out_wav: Path) -> None:
    dur = 0.42
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(11)
    env = np.exp(-((t - 0.16) / 0.085) ** 2) * 0.45
    thump = np.sin(2 * np.pi * (95.0 - 45.0 * (t / dur)) * t) * np.exp(-t * 14.0) * 0.28
    _render_wav(ffmpeg_exe, _to_stereo_bytes(rng.normal(0, 1, n) * env + thump, rng.normal(0, 1, n) * env + thump), out_wav, af="bandpass=f=950:w=1100")


def _generate_pop_sfx(ffmpeg_exe: str, out_wav: Path) -> None:
    dur = 0.18
    n = int(SR * dur)
    t = np.arange(n) / SR
    freq = 640.0 + 380.0 * np.exp(-t * 35.0)
    phase = 2 * np.pi * np.cumsum(freq) / SR
    sig = (np.sin(phase) + 0.3 * np.sin(2.0 * phase)) * np.exp(-t * 28.0) * 0.42
    _render_wav(ffmpeg_exe, _to_stereo_bytes(sig, sig), out_wav)


def _generate_typing_sfx(ffmpeg_exe: str, out_wav: Path) -> None:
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
        click = (rng.normal(0.0, 1.0, k_len) * 0.45 + np.sin(2 * np.pi * rng.uniform(1100, 1750) * tk) * 0.35) * np.exp(-tk * 140.0) * 0.35
        pan = rng.uniform(0.8, 1.2)
        left[idx0 : idx0 + k_len] += click * pan
        right[idx0 : idx0 + k_len] += click * (2.0 - pan)
        t_cursor += float(rng.uniform(0.065, 0.135))
    _render_wav(ffmpeg_exe, _to_stereo_bytes(left, right), out_wav, af="bandpass=f=1800:w=2200")


def _generate_chime_sfx(ffmpeg_exe: str, out_wav: Path) -> None:
    dur = 0.45
    n = int(SR * dur)
    t = np.arange(n) / SR
    sig = np.sin(2 * np.pi * 1046.5 * t) * np.exp(-t * 14.0) * 0.28
    shift = int(0.11 * SR)
    t2 = np.arange(n - shift) / SR
    sig[shift:] += np.sin(2 * np.pi * 1318.5 * t2) * np.exp(-t2 * 11.0) * 0.32
    _render_wav(ffmpeg_exe, _to_stereo_bytes(sig, sig), out_wav)


def ensure_sound_assets(music_dir: Path, sfx_dir: Path) -> tuple[dict[str, Path], dict[str, Path]]:
    """Create 5 distinct viral-style music loops and transition SFX if missing."""
    music_dir.mkdir(parents=True, exist_ok=True)
    sfx_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    catalog = {
        "docu_tension": (music_dir / "01_viral_docu_tension.mp3", _generate_docu_tension),
        "lofi_creator": (music_dir / "02_chill_lofi_creator.mp3", _generate_lofi_creator),
        "cyber_trap": (music_dir / "03_energetic_cyber_trap.mp3", _generate_cyber_trap),
        "news_pulse": (music_dir / "04_breaking_news_pulse.mp3", _generate_news_pulse),
        "minimal_kalimba": (music_dir / "05_minimal_focus_pluck.mp3", _generate_minimal_kalimba),
    }

    for _, (path, builder) in catalog.items():
        if not path.exists():
            builder(ffmpeg_exe, path)

    tracks = {
        "coding": catalog["lofi_creator"][0],
        "ai": catalog["docu_tension"][0],
        "market": catalog["cyber_trap"][0],
        "news": catalog["news_pulse"][0],
        "minimal": catalog["minimal_kalimba"][0],
    }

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


def select_music_track(
    category: str,
    music_dir: Path,
    sfx_dir: Path,
    preference: str = "auto",
) -> tuple[Path | None, dict[str, Path]]:
    """Pick a user-chosen track, rotate across all tracks, or match category."""
    tracks, sfx = ensure_sound_assets(music_dir, sfx_dir)
    all_mp3s = sorted(music_dir.glob("*.mp3"))
    pref = preference.strip().lower()

    if pref and pref not in ("auto", "rotate"):
        for p in all_mp3s:
            if pref in p.name.lower():
                return p, sfx

    if pref == "rotate" and all_mp3s:
        return random.choice(all_mp3s), sfx

    built_in_names = {
        "01_viral_docu_tension.mp3",
        "02_chill_lofi_creator.mp3",
        "03_energetic_cyber_trap.mp3",
        "04_breaking_news_pulse.mp3",
        "05_minimal_focus_pluck.mp3",
        "coding_lofi_tech.mp3",
        "ai_cyber_pulse.mp3",
        "market_tech_drive.mp3",
    }
    custom = [p for p in all_mp3s if p.name not in built_in_names]
    if custom:
        return random.choice(custom), sfx

    return tracks.get(category, tracks["ai"]), sfx
