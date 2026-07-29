"""News-broadcast renderer: 16:9, brand bar, lower thirds, quote cards,
and a scrolling ticker — the register of a prime-time bulletin.

All pixel constants are design values for a 1920-wide frame and are scaled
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

ACCENT = (198, 32, 40, 255)       # broadcast red
PANEL = (12, 22, 48, 235)         # deep navy
PANEL_LIGHT = (240, 242, 248, 255)
SCENE_PAD_S = 0.35
DESIGN_WIDTH = 1920


def _scaler(width: int):
    factor = width / DESIGN_WIDTH

    def s(value: float) -> int:
        return max(1, int(round(value * factor)))

    return s


def _brand_chip(brand: str, s) -> Image.Image:
    height = s(64)
    fnt = assets.font(s(32), "bold")
    width = int(fnt.getlength(brand)) + s(56)
    chip = Image.new("RGBA", (width + height, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(chip)
    draw.rectangle([0, 0, height - s(12), height], fill=ACCENT)
    draw.rectangle([height - s(8), 0, width + height, height], fill=PANEL)
    draw.text((height + s(16), height * 0.22), brand, font=fnt, fill=(255, 255, 255, 255))
    return chip


def _tag_chip(text: str, s) -> Image.Image:
    height = s(64)
    fnt = assets.font(s(29), "bold")
    width = int(fnt.getlength(text)) + s(48)
    chip = assets.rounded_panel((width, height), s(10), ACCENT)
    ImageDraw.Draw(chip).text((s(24), height * 0.24), text, font=fnt, fill=(255, 255, 255, 255))
    return chip


def _lower_third(scene: Scene, width: int, s) -> Image.Image:
    panel_width = int(width * 0.72)
    headline_font = assets.font(s(54), "bold")
    sub_font = assets.font(s(36), "regular")
    headline_lines = assets.wrap_text(scene.headline.upper(), headline_font, panel_width - s(90))[:2]
    sub = assets.shorten(scene.subheadline, 90)

    line_height = s(66)
    header_height = s(24) + len(headline_lines) * line_height
    sub_height = s(58) if sub else 0
    panel = Image.new("RGBA", (panel_width, header_height + sub_height + s(18)), (0, 0, 0, 0))
    draw = ImageDraw.Draw(panel)

    draw.rectangle([0, 0, panel_width, header_height], fill=PANEL)
    draw.rectangle([0, 0, s(14), header_height], fill=ACCENT)
    for i, line in enumerate(headline_lines):
        draw.text((s(44), s(18) + i * line_height), line, font=headline_font,
                  fill=(255, 255, 255, 255))
    if sub:
        draw.rectangle([0, header_height + s(6), panel_width, header_height + s(6) + sub_height],
                       fill=PANEL_LIGHT)
        draw.text((s(44), header_height + s(16)), sub, font=sub_font, fill=(20, 26, 40, 255))
    return panel


def _ticker(cfg: Config, script: Script, size: tuple[int, int], duration: float, s) -> list:
    width, height = size
    bar_height = s(62)
    label = " DEVELOPING "
    label_font = assets.font(s(30), "bold")
    text_font = assets.font(s(30), "regular")
    text_y = s(14)

    bar = Image.new("RGBA", (width, bar_height), (8, 10, 18, 255))
    bar_clip = assets.rgba_clip(bar, duration).with_position((0, height - bar_height))

    ticker_text = "   •   ".join(
        [script.item_title.upper(), *(sc.headline.upper() for sc in script.scenes if sc.headline)]
    ) + "   •   "
    text_width = max(1, int(text_font.getlength(ticker_text)))
    # Tile the text so the strip always covers the whole frame while it
    # scrolls one text-length before wrapping (never fully off-screen —
    # moviepy cannot compose a zero-overlap clip).
    repeats = (width + text_width) // text_width + 2
    strip = Image.new("RGBA", (text_width * repeats, bar_height), (0, 0, 0, 0))
    for i in range(repeats):
        ImageDraw.Draw(strip).text((i * text_width, text_y), ticker_text,
                                   font=text_font, fill=(235, 235, 240, 255))
    speed = s(110)  # px/s
    strip_clip = assets.rgba_clip(strip, duration).with_position(
        lambda t: (-(int(speed * t) % text_width), height - bar_height)
    )

    label_width = int(label_font.getlength(label)) + s(30)
    label_img = Image.new("RGBA", (label_width, bar_height), ACCENT)
    ImageDraw.Draw(label_img).text((s(15), text_y), label, font=label_font,
                                   fill=(255, 255, 255, 255))
    label_clip = assets.rgba_clip(label_img, duration).with_position((0, height - bar_height))
    return [bar_clip, strip_clip, label_clip]


def _quote_card(scene: Scene, size: tuple[int, int], s) -> Image.Image:
    width, _ = size
    card_width = int(width * 0.66)
    quote_font = assets.font(s(52), "bold")
    attribution_font = assets.font(s(36), "regular")
    lines = assets.wrap_text(f"“{scene.quote}”", quote_font, card_width - s(120))
    line_height = s(66)
    text_height = len(lines) * line_height
    attribution = scene.quote_attribution
    card_height = s(140) + text_height + (s(70) if attribution else 0)

    card = assets.rounded_panel((card_width, card_height), s(24), (10, 16, 36, 235))
    draw = ImageDraw.Draw(card)
    draw.rectangle([0, 0, card_width, s(12)], fill=ACCENT)
    draw.text((s(60), s(50)), "IN THEIR OWN WORDS", font=assets.font(s(28), "bold"), fill=ACCENT)
    for i, line in enumerate(lines):
        draw.text((s(60), s(100) + i * line_height), line, font=quote_font,
                  fill=(255, 255, 255, 255))
    if attribution:
        draw.text((s(60), s(110) + text_height), f"— {attribution}",
                  font=attribution_font, fill=(190, 198, 215, 255))
    return card


def _intro_slate(scene: Scene, size: tuple[int, int], s) -> Image.Image:
    width, height = size
    slate = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(slate)
    title_font = assets.font(s(88), "bold")
    line_height = s(104)
    lines = assets.wrap_text(scene.headline.upper(), title_font, int(width * 0.8))[:3]
    block_height = len(lines) * line_height
    y0 = (height - block_height) // 2
    for i, line in enumerate(lines):
        line_width = title_font.getlength(line)
        x = (width - line_width) / 2
        draw.rectangle([x - s(24), y0 + i * line_height - s(8),
                        x + line_width + s(24), y0 + i * line_height + s(96)],
                       fill=(8, 14, 34, 220))
        draw.text((x, y0 + i * line_height), line, font=title_font, fill=(255, 255, 255, 255))
    tagline = (scene.subheadline or "SPECIAL REPORT").upper()
    tagline_font = assets.font(s(40), "bold")
    tagline_width = tagline_font.getlength(tagline)
    draw.rectangle([(width - tagline_width) / 2 - s(20), y0 + block_height + s(24),
                    (width + tagline_width) / 2 + s(20), y0 + block_height + s(84)], fill=ACCENT)
    draw.text(((width - tagline_width) / 2, y0 + block_height + s(32)), tagline,
              font=tagline_font, fill=(255, 255, 255, 255))
    return slate


def _scene_clip(cfg: Config, script: Script, scene: Scene, size: tuple[int, int]):
    width, height = size
    s = _scaler(width)
    duration = scene.audio_duration + SCENE_PAD_S

    background = (
        ImageClip(str(scene.background_path))
        .with_duration(duration)
        .resized(lambda t: 1.04 + 0.015 * t)
        .with_position("center")
    )
    layers = [background,
              assets.rgba_clip(assets.gradient_overlay(size), duration).with_position((0, 0))]

    layers.append(
        assets.rgba_clip(_brand_chip(cfg.render.news_brand, s), duration)
        .with_position((s(48), s(40))))
    tag = "BREAKING" if scene.kind == SceneKind.INTRO else (
        "ANALYSIS" if scene.kind == SceneKind.IMPACT else "DEVELOPING")
    tag_chip = _tag_chip(tag, s)
    layers.append(assets.rgba_clip(tag_chip, duration)
                  .with_position((width - tag_chip.width - s(48), s(40))))

    if scene.kind == SceneKind.INTRO:
        layers.append(assets.rgba_clip(_intro_slate(scene, size, s), duration)
                      .with_position((0, 0)))
    elif scene.kind == SceneKind.QUOTE and scene.quote:
        card = _quote_card(scene, size, s)
        layers.append(assets.rgba_clip(card, duration)
                      .with_position(((width - card.width) // 2,
                                      max(s(40), (height - card.height) // 2 - s(40)))))
    elif scene.headline:
        lower = _lower_third(scene, width, s)
        layers.append(assets.rgba_clip(lower, duration)
                      .with_position((s(60), height - lower.height - s(96))))

    layers.extend(_ticker(cfg, script, size, duration, s))

    clip = CompositeVideoClip(layers, size=size).with_duration(duration)
    if scene.audio_path:
        clip = clip.with_audio(AudioFileClip(str(scene.audio_path)))
    return clip


def render_news_video(cfg: Config, script: Script, out_path: Path) -> Path:
    size = cfg.render.news_size
    out_path.parent.mkdir(parents=True, exist_ok=True)
    clips = [_scene_clip(cfg, script, scene, size) for scene in script.scenes]
    final = concatenate_videoclips(clips, method="compose")
    log.info("Writing %s (%.1fs)", out_path, final.duration)
    final.write_videofile(
        str(out_path), fps=cfg.render.fps, codec="libx264", audio_codec="aac",
        ffmpeg_params=["-crf", str(cfg.render.crf), "-pix_fmt", "yuv420p"], logger=None,
    )
    final.close()
    return out_path
