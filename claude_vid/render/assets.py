"""Shared drawing helpers for the renderers (fonts, panels, clips)."""

from __future__ import annotations

import textwrap
from functools import lru_cache
from pathlib import Path

import numpy as np
from moviepy import ImageClip
from PIL import Image, ImageDraw, ImageFont

_FONT_DIRS = [
    Path("/usr/share/fonts"),
    Path("/usr/local/share/fonts"),
    Path.home() / ".fonts",
    Path.home() / ".local/share/fonts",
]

_BOLD_CANDIDATES = ["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "Arial Bold.ttf", "arialbd.ttf"]
_REGULAR_CANDIDATES = ["DejaVuSans.ttf", "LiberationSans-Regular.ttf", "Arial.ttf", "arial.ttf"]
_CONDENSED_CANDIDATES = ["DejaVuSansCondensed-Bold.ttf", "DejaVuSans-Bold.ttf"]


@lru_cache(maxsize=None)
def _find_font_file(candidates: tuple[str, ...]) -> Path | None:
    for directory in _FONT_DIRS:
        if not directory.exists():
            continue
        for name in candidates:
            hits = list(directory.rglob(name))
            if hits:
                return hits[0]
    return None


@lru_cache(maxsize=None)
def font(size: int, weight: str = "bold") -> ImageFont.FreeTypeFont:
    candidates = {
        "bold": _BOLD_CANDIDATES,
        "regular": _REGULAR_CANDIDATES,
        "condensed": _CONDENSED_CANDIDATES,
    }[weight]
    path = _find_font_file(tuple(candidates))
    if path is not None:
        return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size)


def wrap_text(text: str, fnt: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    """Greedy wrap by pixel width."""
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if fnt.getlength(candidate) <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def rounded_panel(size: tuple[int, int], radius: int, fill: tuple[int, int, int, int]) -> Image.Image:
    panel = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(panel).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius=radius, fill=fill)
    return panel


def rgba_clip(image: Image.Image, duration: float) -> ImageClip:
    """ImageClip from an RGBA PIL image, honouring the alpha channel."""
    arr = np.array(image.convert("RGBA"))
    rgb = arr[:, :, :3]
    alpha = arr[:, :, 3] / 255.0
    clip = ImageClip(rgb).with_duration(duration)
    mask = ImageClip(alpha, is_mask=True).with_duration(duration)
    return clip.with_mask(mask)


def gradient_overlay(size: tuple[int, int], top_alpha: int = 0, bottom_alpha: int = 200,
                     start: float = 0.55) -> Image.Image:
    """Vertical fade-to-dark overlay, transparent above `start` (fraction)."""
    width, height = size
    overlay = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    y0 = int(height * start)
    for y in range(y0, height):
        t = (y - y0) / max(1, height - 1 - y0)
        alpha = int(top_alpha + (bottom_alpha - top_alpha) * t)
        draw.line([(0, y), (width, y)], fill=(0, 0, 0, alpha))
    return overlay


def shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else textwrap.shorten(text, width=limit, placeholder="…")
