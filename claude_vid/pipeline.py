"""End-to-end orchestration: document -> scripts -> audio -> visuals -> videos."""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import asdict
from pathlib import Path

from moviepy import VideoFileClip, concatenate_videoclips

from .config import Config
from .ingest import parse_document
from .models import DocumentBundle, Script, VideoFormat
from .render import render_news_video, render_tiktok_video
from .script import generate_script
from .tts import synthesize_scene
from .visuals import generate_background

log = logging.getLogger(__name__)

_RENDERERS = {
    VideoFormat.NEWS: render_news_video,
    VideoFormat.TIKTOK: render_tiktok_video,
}


def _slug(text: str, limit: int = 40) -> str:
    slug = "".join(c if c.isalnum() else "-" for c in text.lower())
    slug = "-".join(p for p in slug.split("-") if p)
    return slug[:limit] or "item"


def _save_script(script: Script, path: Path) -> None:
    data = {
        "format": script.video_format.value,
        "item": script.item_title,
        "scenes": [
            {k: v for k, v in asdict(s).items()
             if k not in ("audio_path", "background_path", "word_timings")}
            for s in script.scenes
        ],
    }
    path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")


def _prepare_media(cfg: Config, script: Script, media_dir: Path,
                   size: tuple[int, int], align_captions: bool) -> None:
    for index, scene in enumerate(script.scenes):
        stem = f"{script.video_format.value}_s{index:02d}"
        synthesize_scene(
            cfg.tts, scene, script.video_format,
            media_dir / f"{stem}.wav", align_with_whisper=align_captions,
        )
        prompt_key = hashlib.sha1(
            f"{scene.visual_prompt}|{size}".encode()).hexdigest()[:10]
        scene.background_path = generate_background(
            cfg.visuals, scene.visual_prompt, size, script.video_format,
            scene.kind, media_dir / f"bg_{prompt_key}.png",
        )


def _concat_videos(paths: list[Path], out_path: Path, fps: int, crf: int) -> Path:
    clips = [VideoFileClip(str(p)) for p in paths]
    final = concatenate_videoclips(clips, method="compose")
    final.write_videofile(
        str(out_path), fps=fps, codec="libx264", audio_codec="aac",
        ffmpeg_params=["-crf", str(crf), "-pix_fmt", "yuv420p"], logger=None,
    )
    for clip in clips:
        clip.close()
    final.close()
    return out_path


def run(cfg: Config, document_path: str | Path,
        formats: list[VideoFormat] | None = None,
        items_filter: list[int] | None = None) -> dict[str, list[Path]]:
    """Generate videos for every item in the document, per requested format.

    Returns {format: [item videos..., combined video]}.
    """
    formats = formats or [VideoFormat.NEWS, VideoFormat.TIKTOK]
    bundle: DocumentBundle = parse_document(document_path)
    log.info("Parsed %d item(s) from %s", len(bundle.items), document_path)

    doc_dir = cfg.work_dir / _slug(bundle.title)
    outputs: dict[str, list[Path]] = {}

    for video_format in formats:
        format_dir = doc_dir / video_format.value
        media_dir = format_dir / "media"
        media_dir.mkdir(parents=True, exist_ok=True)
        size = (cfg.render.news_size if video_format == VideoFormat.NEWS
                else cfg.render.tiktok_size)
        item_videos: list[Path] = []

        for item in bundle.items:
            if items_filter and item.number not in items_filter:
                continue
            log.info("Item %d (%s): writing script ...", item.number, video_format.value)
            script = generate_script(cfg, item, video_format)
            _save_script(script, format_dir / f"item_{item.number:02d}_script.json")

            log.info("Item %d (%s): synthesising %d scenes ...",
                     item.number, video_format.value, len(script.scenes))
            _prepare_media(cfg, script, media_dir / f"item_{item.number:02d}", size,
                           align_captions=(video_format == VideoFormat.TIKTOK))

            out_path = format_dir / f"item_{item.number:02d}_{_slug(item.title)}.mp4"
            log.info("Item %d (%s): rendering %s ...", item.number, video_format.value, out_path)
            _RENDERERS[video_format](cfg, script, out_path)
            item_videos.append(out_path)

        if len(item_videos) > 1:
            combined = format_dir / "all_items.mp4"
            log.info("Combining %d item videos into %s", len(item_videos), combined)
            _concat_videos(item_videos, combined, cfg.render.fps, cfg.render.crf)
            item_videos.append(combined)

        outputs[video_format.value] = item_videos

    return outputs
