"""Core data models shared across the pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional


class VideoFormat(str, Enum):
    NEWS = "news"
    TIKTOK = "tiktok"


class SceneKind(str, Enum):
    INTRO = "intro"
    NARRATION = "narration"
    QUOTE = "quote"
    IMPACT = "impact"
    OUTRO = "outro"


@dataclass
class Item:
    """One item from the source document, following the fixed template."""

    number: int
    title: str
    background: str
    official_position: str
    recent_remarks: str
    pull_quotes: list[str]
    company_impact: str

    def source_text(self) -> str:
        """All source material for this item, used for grounding checks."""
        parts = [
            self.title,
            self.background,
            self.official_position,
            self.recent_remarks,
            *self.pull_quotes,
            self.company_impact,
        ]
        return "\n".join(p for p in parts if p)


@dataclass
class DocumentBundle:
    """A parsed source document containing one or more items."""

    title: str
    source_path: Path
    items: list[Item] = field(default_factory=list)


@dataclass
class Scene:
    """One beat of a video: narration plus on-screen presentation."""

    kind: SceneKind
    voiceover: str
    headline: str = ""
    subheadline: str = ""
    quote: str = ""
    quote_attribution: str = ""
    visual_prompt: str = ""

    # Filled in by later pipeline stages.
    audio_path: Optional[Path] = None
    audio_duration: float = 0.0
    background_path: Optional[Path] = None
    word_timings: list[tuple[str, float, float]] = field(default_factory=list)


@dataclass
class Script:
    """A full per-item script for one output format."""

    video_format: VideoFormat
    item_number: int
    item_title: str
    scenes: list[Scene] = field(default_factory=list)

    def full_narration(self) -> str:
        return " ".join(s.voiceover for s in self.scenes if s.voiceover)
