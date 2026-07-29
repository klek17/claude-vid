"""Configuration loading. Everything defaults to fully local endpoints."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class LLMConfig:
    # Any OpenAI-compatible local server works: Ollama (http://localhost:11434/v1)
    # or vLLM (http://localhost:8000/v1). Never a hosted API.
    base_url: str = "http://localhost:11434/v1"
    model: str = "qwen2.5:72b"
    temperature: float = 0.3
    max_tokens: int = 4096
    timeout_s: int = 600
    # When False the pipeline uses a deterministic template that lifts the
    # document text verbatim into scenes — zero paraphrase risk, no GPU needed.
    enabled: bool = True


@dataclass
class TTSConfig:
    # "xtts" (Coqui XTTS-v2, best quality), "piper" (fast CPU), or
    # "silence" (dry runs: silent audio timed from word count).
    backend: str = "xtts"
    xtts_model: str = "tts_models/multilingual/multi-dataset/xtts_v2"
    language: str = "en"
    # Optional short reference WAVs for voice cloning, one per format.
    news_speaker_wav: str = ""
    tiktok_speaker_wav: str = ""
    # Built-in XTTS studio speakers used when no reference WAV is given.
    news_speaker: str = "Damien Black"
    tiktok_speaker: str = "Tammie Ema"
    piper_model: str = "en_US-lessac-medium"
    # Words-per-minute estimate used for the "silence" backend and as a
    # fallback when audio duration probing fails.
    wpm: int = 165


@dataclass
class VisualsConfig:
    # "sdxl" (diffusers, needs GPU) or "procedural" (PIL gradients, always works).
    backend: str = "sdxl"
    sdxl_model: str = "stabilityai/stable-diffusion-xl-base-1.0"
    sdxl_steps: int = 30
    sdxl_guidance: float = 6.0
    seed: int = 1234


@dataclass
class RenderConfig:
    fps: int = 30
    news_size: tuple[int, int] = (1920, 1080)
    tiktok_size: tuple[int, int] = (1080, 1920)
    news_brand: str = "BRIEFING NEWS"
    tiktok_handle: str = "@exec.briefing"
    crf: int = 19


@dataclass
class FidelityConfig:
    # Run an LLM verification pass over generated scripts and retry once
    # with feedback if unsupported claims are found.
    verify_with_llm: bool = True
    max_regenerations: int = 1
    # Pull quotes must appear verbatim (whitespace-normalised) in the source.
    enforce_verbatim_quotes: bool = True


@dataclass
class Config:
    llm: LLMConfig = field(default_factory=LLMConfig)
    tts: TTSConfig = field(default_factory=TTSConfig)
    visuals: VisualsConfig = field(default_factory=VisualsConfig)
    render: RenderConfig = field(default_factory=RenderConfig)
    fidelity: FidelityConfig = field(default_factory=FidelityConfig)
    work_dir: Path = Path("outputs")

    @staticmethod
    def load(path: str | Path | None = None) -> "Config":
        cfg = Config()
        if path is None:
            return cfg
        data = yaml.safe_load(Path(path).read_text()) or {}
        for section_name in ("llm", "tts", "visuals", "render", "fidelity"):
            section = data.get(section_name) or {}
            target = getattr(cfg, section_name)
            for key, value in section.items():
                if not hasattr(target, key):
                    raise KeyError(f"Unknown config key {section_name}.{key}")
                current = getattr(target, key)
                if isinstance(current, tuple):
                    value = tuple(value)
                setattr(target, key, value)
        if "work_dir" in data:
            cfg.work_dir = Path(data["work_dir"])
        return cfg
