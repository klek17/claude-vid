"""TikTok-style renderer: 9:16 vertical, punchy zooms, big word-by-word
karaoke captions, mic-drop quote cards, watermark handle.

All pixel constants are design values for a 1080-wide frame and are scaled
to the configured resolution, so previews at smaller sizes stay
proportionally identical.
"""

from __future__ import annotations

import logging
from pathlib import Path

from moviepy import AudioFileClip, CompositeVideoClip, ImageClip, concatenate_videoclips
from PIL import Image, ImageDraw

from ..config import Config
from ..models import Scene, SceneKind, Script
from . import assets

log = logging.getLogger(__name__)

HIGHLIGHT = (255, 214, 10, 255)   # active caption word
CAPTION_FILL = (255, 255, 255, 255)
CAPTION_STROKE = (0, 0, 0, 255)
QUOTE_BG = (18, 6, 30, 240)
ACCENT = (255, 45, 85, 255)
SCENE_PAD_S = 0.25
CAPTION_CHUNK_WORDS = 3
DESIGN_WIDTH = 1080


def _scaler(width: int):
    factor = width / DESIGN_WIDTH

    def s(value: float) -> int:
        return max(1, int(round(value * factor)))

    return s


def _caption_image(words: list[str], active_index: int, max_width: int, s) -> Image.Image:
    """One caption chunk with the active word highlighted, heavy stroke."""
    text = " ".join(words).upper()
    font_size = s(84)
    scale_font = assets.font(font_size, "bold")
    while scale_font.getlength(text) > max_width * 0.94 and font_size > s(40):
        font_size -= s(6)
        scale_font = assets.font(font_size, "bold")
    height = font_size + s(44)
    image = Image.new("RGBA", (max_width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    x = (max_width - scale_font.getlength(text)) / 2
    for i, word in enumerate(words):
        upper = word.upper()
        fill = HIGHLIGHT if i == active_index else CAPTION_FILL
        draw.text((x, s(16)), upper, font=scale_font, fill=fill,
                  stroke_width=s(8), stroke_fill=CAPTION_STROKE)
        x += scale_font.getlength(upper + " ")
    return image


def _karaoke_clips(scene: Scene, size: tuple[int, int], s) -> list:
    """Per-word caption clips positioned in the lower-middle of the frame."""
    width, height = size
    max_width = int(width * 0.92)
    y = int(height * 0.66)
    clips = []
    timings = scene.word_timings
    for chunk_start in range(0, len(timings), CAPTION_CHUNK_WORDS):
        chunk = timings[chunk_start:chunk_start + CAPTION_CHUNK_WORDS]
        words = [w for w, _, _ in chunk]
        for i, (_, start, end) in enumerate(chunk):
            frame_duration = max(0.05, end - start)
            image = _caption_image(words, i, max_width, s)
            clips.append(
                assets.rgba_clip(image, frame_duration)
                .with_start(start)
                .with_position(((width - image.width) // 2, y))
            )
    return clips


def _hook_banner(text: str, width: int, s) -> Image.Image:
    fnt = assets.font(s(58), "bold")
    lines = assets.wrap_text(text.upper(), fnt, int(width * 0.86))[:3]
    line_height = s(74)
    banner = Image.new("RGBA", (width, s(40) + len(lines) * line_height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(banner)
    for i, line in enumerate(lines):
        line_width = fnt.getlength(line)
        x = (width - line_width) / 2
        draw.rounded_rectangle([x - s(22), s(20) + i * line_height - s(6),
                                x + line_width + s(22), s(20) + i * line_height + s(66)],
                               radius=s(14), fill=(0, 0, 0, 190))
        draw.text((x, s(20) + i * line_height), line, font=fnt, fill=(255, 255, 255, 255))
    return banner


def _quote_card(scene: Scene, size: tuple[int, int], s) -> Image.Image:
    width, _ = size
    card_width = int(width * 0.88)
    quote_font = assets.font(s(64), "bold")
    lines = assets.wrap_text(f"“{scene.quote}”", quote_font, card_width - s(100))
    line_height = s(80)
    text_height = len(lines) * line_height
    attribution = scene.quote_attribution
    card_height = s(150) + text_height + (s(76) if attribution else 0)

    card = assets.rounded_panel((card_width, card_height), s(32), QUOTE_BG)
    draw = ImageDraw.Draw(card)
    label_font = assets.font(s(34), "bold")
    label = " WORD FOR WORD "
    draw.rounded_rectangle([s(50), s(40), s(50) + label_font.getlength(label) + s(20), s(96)],
                           radius=s(12), fill=ACCENT)
    draw.text((s(60), s(48)), label, font=label_font, fill=(255, 255, 255, 255))
    for i, line in enumerate(lines):
        draw.text((s(50), s(120) + i * line_height), line, font=quote_font, fill=HIGHLIGHT)
    if attribution:
        draw.text((s(50), s(130) + text_height), f"— {attribution}",
                  font=assets.font(s(38), "regular"), fill=(220, 210, 230, 255))
    return card


def _watermark(handle: str, size: tuple[int, int], duration: float, s):
    fnt = assets.font(s(34), "bold")
    width = int(fnt.getlength(handle)) + s(20)
    mark = Image.new("RGBA", (width, s(54)), (0, 0, 0, 0))
    ImageDraw.Draw(mark).text((s(10), s(8)), handle, font=fnt, fill=(255, 255, 255, 160))
    return assets.rgba_clip(mark, duration).with_position(
        ((size[0] - width) // 2, int(size[1] * 0.94)))


def _progress_bar(size: tuple[int, int], duration: float, total: float, elapsed: float, s):
    width, _ = size
    bar_height = s(10)
    bar = Image.new("RGBA", (width, bar_height), (255, 255, 255, 60))
    background = assets.rgba_clip(bar, duration).with_position((0, 0))
    fill = Image.new("RGBA", (width, bar_height), ACCENT)

    def fill_position(t: float) -> tuple[int, int]:
        progress = min(1.0, (elapsed + t) / max(total, 0.01))
        # Keep at least 1px on screen: moviepy cannot compose a clip with
        # zero overlap against the frame.
        return (min(-1, int(-width + width * progress)), 0)

    fill_clip = assets.rgba_clip(fill, duration).with_position(fill_position)
    return [background, fill_clip]


def _scene_clip(cfg: Config, scene: Scene, size: tuple[int, int],
                total_duration: float, elapsed: float):
    width, height = size
    s = _scaler(width)
    duration = scene.audio_duration + SCENE_PAD_S

    # Faster, more aggressive zoom than the news format; alternate direction.
    zoom_in = scene.kind not in (SceneKind.QUOTE, SceneKind.OUTRO)
    if zoom_in:
        background = ImageClip(str(scene.background_path)).with_duration(duration).resized(
            lambda t: 1.06 + 0.06 * (t / max(duration, 0.01)))
    else:
        background = ImageClip(str(scene.background_path)).with_duration(duration).resized(
            lambda t: 1.12 - 0.06 * (t / max(duration, 0.01)))
    layers = [background.with_position("center"),
              assets.rgba_clip(assets.gradient_overlay(size, bottom_alpha=170, start=0.45),
                               duration).with_position((0, 0))]

    if scene.kind == SceneKind.QUOTE and scene.quote:
        card = _quote_card(scene, size, s)
        layers.append(assets.rgba_clip(card, duration)
                      .with_position(((width - card.width) // 2, int(height * 0.14))))
    elif scene.headline:
        banner = _hook_banner(scene.headline, width, s)
        layers.append(assets.rgba_clip(banner, duration).with_position((0, int(height * 0.08))))

    layers.extend(_karaoke_clips(scene, size, s))
    layers.extend(_progress_bar(size, duration, total_duration, elapsed, s))
    layers.append(_watermark(cfg.render.tiktok_handle, size, duration, s))

    clip = CompositeVideoClip(layers, size=size).with_duration(duration)
    if scene.audio_path:
        clip = clip.with_audio(AudioFileClip(str(scene.audio_path)))
    return clip


def render_tiktok_video(cfg: Config, script: Script, out_path: Path) -> Path:
    size = cfg.render.tiktok_size
    out_path.parent.mkdir(parents=True, exist_ok=True)
    total = sum(s.audio_duration + SCENE_PAD_S for s in script.scenes)
    clips, elapsed = [], 0.0
    for scene in script.scenes:
        clips.append(_scene_clip(cfg, scene, size, total, elapsed))
        elapsed += scene.audio_duration + SCENE_PAD_S
    final = concatenate_videoclips(clips, method="compose")
    log.info("Writing %s (%.1fs)", out_path, final.duration)
    final.write_videofile(
        str(out_path), fps=cfg.render.fps, codec="libx264", audio_codec="aac",
        ffmpeg_params=["-crf", str(cfg.render.crf), "-pix_fmt", "yuv420p"], logger=None,
    )
    final.close()
    return out_path
