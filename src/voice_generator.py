"""Realistic expressive Hindi voiceover generator.

Uses:
1. Gemini 2.5 Flash Expressive TTS (natural human prosody & variable pitch per segment)
   when GEMINI_API_KEY is available and TTS_ENGINE is "auto" or "gemini".
2. Dynamic multi-pitch Microsoft Edge TTS fallback (per-segment pitch & rate curves)
   so voiceovers never sound flat or monotone.
"""

from __future__ import annotations

import asyncio
import base64
import os
import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import edge_tts
import imageio_ffmpeg
import requests

from .config import Settings
from .script_generator import ReelScript


@dataclass
class WordTiming:
    text: str
    start_sec: float
    end_sec: float


@dataclass
class SegmentTiming:
    kind: str  # "hook" | "scene" | "cta"
    scene_index: int  # -1 for hook/cta
    text: str
    start_sec: float
    end_sec: float
    audio_path: Path
    words: list[WordTiming] = field(default_factory=list)


@dataclass
class VoiceBundle:
    master_audio_path: Path
    total_duration: float
    segments: list[SegmentTiming]
    engine_used: str = "edge"


# Dynamic pitch & rate profiles per segment role for natural expressive cadence
EDGE_PROSODY_PROFILES = {
    "hook": ("+8Hz", "+12%"),
    "scene_even": ("+3Hz", "+8%"),
    "scene_odd": ("-3Hz", "+6%"),
    "scene_stat": ("+5Hz", "+9%"),
    "cta": ("+6Hz", "+10%"),
}

GEMINI_STYLE_DIRECTIONS = {
    "hook": (
        "Read this in an energetic, punchy, excited Indian Hindi tech creator hook style "
        "with lively pitch variation and crisp pacing:"
    ),
    "comparison": (
        "Read this in a curious, expressive conversational Hindi tone, stressing the contrast "
        "naturally with varying pitch:"
    ),
    "stat": (
        "Read this in an amazed, impactful Indian Hindi creator tone, emphasizing the key number "
        "with natural pitch rise:"
    ),
    "code": (
        "Read this in a friendly, confident, conversational Hindi developer mentor voice "
        "with natural inflection:"
    ),
    "bullets": (
        "Read this in a clear, upbeat, conversational Hindi explainer voice with natural emphasis:"
    ),
    "cta": (
        "Read this in a warm, enthusiastic, friendly Hindi closing tone encouraging viewers:"
    ),
}


def _get_audio_duration(ffmpeg_exe: str, audio_path: Path) -> float:
    """Probe exact duration of an audio file in seconds using ffmpeg."""
    proc = subprocess.run(
        [ffmpeg_exe, "-i", str(audio_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr)
    if not match:
        return 3.0
    hours, minutes, seconds = float(match.group(1)), float(match.group(2)), float(match.group(3))
    return hours * 3600 + minutes * 60 + seconds


ELEVENLABS_VOICE_NAMES = {
    "pNInz6obpgDQGcFmaJgB": "Adam",
    "nPczCjzI2devNBz1zQrb": "Brian",
    "TX3LPaxmHKxFdv7VOQHJ": "Liam",
    "IKne3meq5aSn9XLyUdCD": "Charlie",
}


def _pick_elevenlabs_voice(settings: Settings) -> tuple[str, str]:
    """Select one ElevenLabs voice ID (rotating one-by-one per Reel if set to 'rotate')."""
    raw_id = settings.elevenlabs_voice_id.strip()
    pool = [v.strip() for v in settings.elevenlabs_voice_pool.split(",") if v.strip()]
    if raw_id.lower() in ("", "rotate", "auto") and pool:
        run_num = os.getenv("GITHUB_RUN_NUMBER", "").strip()
        if run_num.isdigit():
            idx = int(run_num) % len(pool)
        else:
            local_count = sum(1 for p in settings.output_dir.iterdir() if p.is_dir()) if settings.output_dir.exists() else 0
            idx = (datetime.now().timetuple().tm_yday + local_count) % len(pool)
        vid = pool[idx]
    else:
        vid = raw_id or "pNInz6obpgDQGcFmaJgB"
    return vid, ELEVENLABS_VOICE_NAMES.get(vid, vid[:8])


def _synthesize_elevenlabs_tts(
    text: str,
    style_key: str,
    voice_id: str,
    settings: Settings,
    ffmpeg_exe: str,
    out_wav: Path,
) -> None:
    """Synthesize expressive Hindi/Hinglish MP3 via ElevenLabs and convert to 44.1kHz stereo WAV."""
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    # Slightly punchier style & speed energy on hook/CTA
    style_boost = 0.45 if style_key in ("hook", "cta", "stat") else 0.30
    stability = 0.38 if style_key in ("hook", "comparison") else 0.45

    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            resp = requests.post(
                url,
                headers={
                    "xi-api-key": settings.elevenlabs_api_key,
                    "Content-Type": "application/json",
                    "Accept": "audio/mpeg",
                },
                json={
                    "text": text,
                    "model_id": settings.elevenlabs_model_id,
                    "voice_settings": {
                        "stability": stability,
                        "similarity_boost": 0.78,
                        "style": style_boost,
                        "use_speaker_boost": True,
                    },
                },
                timeout=45,
            )
            resp.raise_for_status()
            break
        except requests.exceptions.HTTPError as exc:
            # Don't retry auth/quota 4xx errors
            if exc.response is not None and exc.response.status_code in (401, 402, 403, 429):
                raise
            last_exc = exc
        except Exception as exc:
            last_exc = exc
        if attempt == 0:
            import time as _t
            _t.sleep(1.5)
    else:
        assert last_exc is not None
        raise last_exc
    tmp_mp3 = out_wav.with_suffix(".el.mp3")
    tmp_mp3.write_bytes(resp.content)
    try:
        subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-i",
                str(tmp_mp3),
                "-af",
                "loudnorm=I=-15:TP=-1.5:LRA=7",
                "-ar",
                "44100",
                "-ac",
                "2",
                str(out_wav),
            ],
            capture_output=True,
            check=True,
        )
    finally:
        tmp_mp3.unlink(missing_ok=True)


def _synthesize_gemini_tts(
    text: str,
    style_key: str,
    voice_name: str,
    api_key: str,
    ffmpeg_exe: str,
    out_wav: Path,
) -> None:
    """Synthesize expressive Hindi PCM via Gemini 2.5 Flash TTS and convert to 44.1kHz stereo WAV."""
    direction = GEMINI_STYLE_DIRECTIONS.get(style_key, GEMINI_STYLE_DIRECTIONS["bullets"])
    prompt = f"{direction} {text}"
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-2.5-flash-preview-tts:generateContent"
    )
    resp = requests.post(
        url,
        headers={"x-goog-api-key": api_key},
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {"voiceName": voice_name}
                    }
                },
            },
        },
        timeout=60,
    )
    resp.raise_for_status()
    data = resp.json()
    part = data["candidates"][0]["content"]["parts"][0]["inlineData"]
    pcm_bytes = base64.b64decode(part["data"])

    # Parse sample rate from mimeType (default 24000)
    mime = str(part.get("mimeType", "audio/L16;codec=pcm;rate=24000"))
    rate_match = re.search(r"rate=(\d+)", mime)
    src_rate = rate_match.group(1) if rate_match else "24000"

    # Convert L16 mono PCM -> normalized 44.1kHz stereo WAV with subtle loudness normalization
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-f",
            "s16le",
            "-ar",
            src_rate,
            "-ac",
            "1",
            "-i",
            "-",
            "-af",
            "loudnorm=I=-15:TP=-1.5:LRA=7",
            "-ar",
            "44100",
            "-ac",
            "2",
            str(out_wav),
        ],
        input=pcm_bytes,
        capture_output=True,
        check=True,
    )


async def _synthesize_edge_segment(
    text: str,
    voice: str,
    rate: str,
    pitch: str,
    out_mp3: Path,
) -> tuple[list[WordTiming], str]:
    """Synthesize a single segment with Edge TTS, falling back across Hindi voices if needed."""
    attempts: list[tuple[str, str, str]] = [
        (voice, rate, pitch),
        (voice, "+0%", "+0Hz"),
    ]
    for alt_voice in ("hi-IN-SwaraNeural", "hi-IN-MadhurNeural", "en-IN-PrabhatNeural", "en-IN-NeerjaExpressiveNeural"):
        if alt_voice != voice:
            attempts.append((alt_voice, rate, pitch))
            attempts.append((alt_voice, "+0%", "+0Hz"))

    last_err: Exception | None = None
    for v_try, r_try, p_try in attempts:
        try:
            communicate = edge_tts.Communicate(text=text, voice=v_try, rate=r_try, pitch=p_try)
            words: list[WordTiming] = []
            audio_bytes = bytearray()

            async for chunk in communicate.stream():
                ctype = chunk.get("type")
                if ctype == "audio":
                    audio_bytes.extend(chunk["data"])
                elif ctype == "WordBoundary":
                    offset_sec = chunk.get("offset", 0) / 10_000_000.0
                    dur_sec = chunk.get("duration", 0) / 10_000_000.0
                    word_text = str(chunk.get("text", "")).strip()
                    if word_text:
                        words.append(
                            WordTiming(
                                text=word_text,
                                start_sec=offset_sec,
                                end_sec=offset_sec + max(dur_sec, 0.12),
                            )
                        )

            if audio_bytes:
                out_mp3.write_bytes(bytes(audio_bytes))
                return words, v_try
        except Exception as exc:
            last_err = exc
            continue
    raise RuntimeError(f"Edge TTS failed for segment: {last_err}")


def _pick_edge_prosody(kind: str, scene_idx: int, card_type: str, base_rate: str) -> tuple[str, str]:
    if kind == "hook":
        return EDGE_PROSODY_PROFILES["hook"]
    if kind == "cta":
        return EDGE_PROSODY_PROFILES["cta"]
    if card_type == "stat":
        return EDGE_PROSODY_PROFILES["scene_stat"]
    if scene_idx % 2 == 0:
        return EDGE_PROSODY_PROFILES["scene_even"]
    return EDGE_PROSODY_PROFILES["scene_odd"]


async def _generate_all_segments(
    script: ReelScript,
    work_dir: Path,
    settings: Settings,
    voice_override: str | None = None,
    pause_sec: float = 0.16,
) -> VoiceBundle:
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    edge_voice = voice_override or settings.tts_voice

    raw_items: list[tuple[str, int, str, str]] = [
        ("hook", -1, script.hook_narration, "hook"),
    ]
    for idx, scene in enumerate(script.scenes):
        raw_items.append(("scene", idx, scene.narration, scene.card_type))
    raw_items.append(("cta", -1, script.cta_narration, "cta"))

    use_elevenlabs = (
        settings.tts_engine in ("auto", "elevenlabs")
        and bool(settings.elevenlabs_api_key)
        and voice_override is None
    )
    el_voice_id, el_voice_label = _pick_elevenlabs_voice(settings) if use_elevenlabs else ("", "")
    use_gemini = (
        settings.tts_engine in ("auto", "gemini")
        and bool(settings.gemini_api_key)
        and voice_override is None
    )

    segments: list[SegmentTiming] = []
    wav_parts: list[Path] = []
    cursor = 0.0
    engines_used: set[str] = set()

    silence_wav = work_dir / "_pause.wav"
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=stereo",
            "-t",
            f"{pause_sec:.3f}",
            str(silence_wav),
        ],
        capture_output=True,
        check=True,
    )

    for i, (kind, scene_idx, text, style_key) in enumerate(raw_items):
        safe_text = text.strip() or "..."
        seg_wav = work_dir / f"seg_{i:02d}_{kind}.wav"
        words: list[WordTiming] = []
        synth_ok = False

        if use_elevenlabs:
            try:
                _synthesize_elevenlabs_tts(
                    text=safe_text,
                    style_key=style_key,
                    voice_id=el_voice_id,
                    settings=settings,
                    ffmpeg_exe=ffmpeg_exe,
                    out_wav=seg_wav,
                )
                synth_ok = True
                engines_used.add(f"elevenlabs:{el_voice_label}")
            except Exception as exc:
                print(f"[voice_generator] ElevenLabs unavailable ({exc}); falling back...")
                use_elevenlabs = False

        if not synth_ok and use_gemini:
            try:
                _synthesize_gemini_tts(
                    text=safe_text,
                    style_key=style_key,
                    voice_name=settings.gemini_tts_voice,
                    api_key=settings.gemini_api_key,
                    ffmpeg_exe=ffmpeg_exe,
                    out_wav=seg_wav,
                )
                synth_ok = True
                engines_used.add(f"gemini:{settings.gemini_tts_voice}")
            except Exception as exc:
                print(f"[voice_generator] Gemini TTS unavailable ({exc}); switching to dynamic-pitch Edge TTS.")
                use_gemini = False

        if not synth_ok:
            seg_mp3 = work_dir / f"seg_{i:02d}_{kind}.mp3"
            pitch, rate = _pick_edge_prosody(kind, scene_idx, style_key, settings.tts_rate)
            words, actual_voice = await _synthesize_edge_segment(
                safe_text,
                edge_voice,
                rate=rate,
                pitch=pitch,
                out_mp3=seg_mp3,
            )
            # Keep the working voice consistent across remaining segments
            edge_voice = actual_voice
            subprocess.run(
                [
                    ffmpeg_exe,
                    "-y",
                    "-i",
                    str(seg_mp3),
                    "-af",
                    "loudnorm=I=-15:TP=-1.5:LRA=7",
                    "-ar",
                    "44100",
                    "-ac",
                    "2",
                    str(seg_wav),
                ],
                capture_output=True,
                check=True,
            )
            engines_used.add(f"edge:{actual_voice}")

        dur = _get_audio_duration(ffmpeg_exe, seg_wav)
        shifted_words = [
            WordTiming(
                text=w.text,
                start_sec=cursor + w.start_sec,
                end_sec=cursor + w.end_sec,
            )
            for w in words
        ]

        segments.append(
            SegmentTiming(
                kind=kind,
                scene_index=scene_idx,
                text=safe_text,
                start_sec=cursor,
                end_sec=cursor + dur,
                audio_path=seg_wav,
                words=shifted_words,
            )
        )
        wav_parts.append(seg_wav)
        cursor += dur

        if i < len(raw_items) - 1:
            wav_parts.append(silence_wav)
            cursor += pause_sec

    concat_txt = work_dir / "concat.txt"
    concat_lines = [f"file '{p.resolve().as_posix()}'" for p in wav_parts]
    concat_txt.write_text("\n".join(concat_lines), encoding="utf-8")

    master_wav = work_dir / "master_voice.wav"
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_txt),
            "-c",
            "copy",
            str(master_wav),
        ],
        capture_output=True,
        check=True,
    )

    total_dur = _get_audio_duration(ffmpeg_exe, master_wav)
    return VoiceBundle(
        master_audio_path=master_wav,
        total_duration=total_dur,
        segments=segments,
        engine_used=", ".join(sorted(engines_used)) or edge_voice,
    )


def generate_voiceover(
    script: ReelScript,
    work_dir: Path,
    settings: Settings,
    voice_override: str | None = None,
) -> VoiceBundle:
    """Synchronous entry point to generate expressive Hindi voiceover & timings."""
    work_dir.mkdir(parents=True, exist_ok=True)
    return asyncio.run(_generate_all_segments(script, work_dir, settings, voice_override))


def list_hindi_voices() -> list[dict[str, str]]:
    """List available free Hindi voices from Edge TTS."""
    async def _fetch() -> list[dict[str, str]]:
        voices = await edge_tts.list_voices()
        return [
            {
                "ShortName": v["ShortName"],
                "Gender": v["Gender"],
                "Locale": v["Locale"],
            }
            for v in voices
            if str(v.get("Locale", "")).startswith("hi-")
        ]

    return asyncio.run(_fetch())
