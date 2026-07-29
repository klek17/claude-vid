"""Local text-to-speech.

Backends (all fully local):
- xtts:    Coqui XTTS-v2 via the TTS package. Best quality; supports voice
           cloning from a short reference WAV and built-in studio voices.
           Two different voices are used so the news anchor and the
           TikTok narrator sound like different people.
- piper:   Piper CLI. Fast, CPU-only, lower quality.
- silence: Silent audio sized from word count — for dry runs and CI.

Word timings for karaoke captions are estimated proportionally to word
length over the real audio duration; optionally refined with faster-whisper
if it is installed.
"""

from __future__ import annotations

import logging
import re
import subprocess
import wave
from functools import lru_cache
from pathlib import Path

from ..config import TTSConfig
from ..models import Scene, VideoFormat

log = logging.getLogger(__name__)


def _wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def _estimate_duration(text: str, wpm: int) -> float:
    words = max(1, len(text.split()))
    return max(1.5, words / (wpm / 60.0))


@lru_cache(maxsize=1)
def _load_xtts(model_name: str):
    from TTS.api import TTS  # heavyweight import, cached

    try:
        import torch

        device = "cuda" if torch.cuda.is_available() else "cpu"
    except ImportError:
        device = "cpu"
    log.info("Loading XTTS model %s on %s ...", model_name, device)
    return TTS(model_name).to(device)


def _synthesize_xtts(cfg: TTSConfig, text: str, video_format: VideoFormat, out_path: Path) -> None:
    tts = _load_xtts(cfg.xtts_model)
    speaker_wav = cfg.news_speaker_wav if video_format == VideoFormat.NEWS else cfg.tiktok_speaker_wav
    speaker = cfg.news_speaker if video_format == VideoFormat.NEWS else cfg.tiktok_speaker
    kwargs = {"language": cfg.language}
    if speaker_wav:
        kwargs["speaker_wav"] = speaker_wav
    else:
        kwargs["speaker"] = speaker
    tts.tts_to_file(text=text, file_path=str(out_path), **kwargs)


def _synthesize_piper(cfg: TTSConfig, text: str, out_path: Path) -> None:
    result = subprocess.run(
        ["piper", "--model", cfg.piper_model, "--output_file", str(out_path)],
        input=text.encode("utf-8"),
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"piper failed: {result.stderr.decode(errors='replace')[:300]}")


def _synthesize_silence(cfg: TTSConfig, text: str, out_path: Path) -> None:
    import struct

    duration = _estimate_duration(text, cfg.wpm)
    rate = 24000
    frames = int(duration * rate)
    with wave.open(str(out_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack(f"<{frames}h", *([0] * frames)))


def _proportional_word_timings(text: str, duration: float) -> list[tuple[str, float, float]]:
    words = [w for w in re.split(r"\s+", text.strip()) if w]
    if not words:
        return []
    # Weight by character count plus a fixed per-word cost; add pause weight
    # after sentence-ending punctuation. Approximate but visually convincing.
    weights = []
    for word in words:
        weight = len(word) + 2.5
        if word[-1:] in ".!?;:":
            weight += 4.0
        weights.append(weight)
    total = sum(weights)
    timings, cursor = [], 0.0
    for word, weight in zip(words, weights):
        span = duration * weight / total
        timings.append((word, cursor, cursor + span))
        cursor += span
    return timings


def _whisper_word_timings(audio_path: Path) -> list[tuple[str, float, float]] | None:
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except ImportError:
        return None
    try:
        model = _load_whisper()
        segments, _ = model.transcribe(str(audio_path), word_timestamps=True)
        timings = []
        for segment in segments:
            for word in segment.words or []:
                timings.append((word.word.strip(), word.start, word.end))
        return timings or None
    except Exception as exc:  # pragma: no cover - best effort refinement
        log.warning("faster-whisper alignment failed, using estimates: %s", exc)
        return None


@lru_cache(maxsize=1)
def _load_whisper():
    from faster_whisper import WhisperModel  # type: ignore

    return WhisperModel("base", compute_type="auto")


def synthesize_scene(cfg: TTSConfig, scene: Scene, video_format: VideoFormat,
                     out_path: Path, align_with_whisper: bool = False) -> None:
    """Fill scene.audio_path, scene.audio_duration and scene.word_timings."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = scene.voiceover.strip()
    backend = cfg.backend

    try:
        if backend == "xtts":
            _synthesize_xtts(cfg, text, video_format, out_path)
        elif backend == "piper":
            _synthesize_piper(cfg, text, out_path)
        elif backend == "silence":
            _synthesize_silence(cfg, text, out_path)
        else:
            raise ValueError(f"Unknown TTS backend: {backend}")
    except Exception as exc:
        if backend != "silence":
            log.warning("TTS backend %r failed (%s); using silent audio.", backend, exc)
            _synthesize_silence(cfg, text, out_path)
        else:
            raise

    scene.audio_path = out_path
    try:
        scene.audio_duration = _wav_duration(out_path)
    except Exception:
        scene.audio_duration = _estimate_duration(text, cfg.wpm)

    timings = None
    if align_with_whisper and backend != "silence":
        timings = _whisper_word_timings(out_path)
    scene.word_timings = timings or _proportional_word_timings(text, scene.audio_duration)
