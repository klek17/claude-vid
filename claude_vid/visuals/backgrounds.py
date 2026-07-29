"""Per-scene background images, generated locally.

Backends:
- sdxl:       Stable Diffusion XL via diffusers, on the local GPU(s).
- procedural: PIL-drawn gradients with grain and vignette, themed per
              format. Always available; also the automatic fallback.

Backgrounds are abstract mood imagery only — all information is carried by
the narration and text overlays, so a fallback background never changes
the content of the video.
"""

from __future__ import annotations

import hashlib
import logging
import math
import random
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from ..config import VisualsConfig
from ..models import SceneKind, VideoFormat

log = logging.getLogger(__name__)

_NEGATIVE_PROMPT = (
    "text, words, letters, captions, watermark, logo, signature, "
    "real person, face, portrait, lowres, blurry, deformed"
)

_STYLE_SUFFIX = {
    VideoFormat.NEWS: (
        "cinematic professional news broadcast b-roll, deep blues, "
        "shallow depth of field, high production value, 4k"
    ),
    VideoFormat.TIKTOK: (
        "dramatic moody vertical composition, neon rim lighting, high "
        "contrast, cinematic film still, trending short-form aesthetic"
    ),
}


@lru_cache(maxsize=1)
def _load_sdxl(model_name: str):
    import torch
    from diffusers import StableDiffusionXLPipeline

    log.info("Loading SDXL pipeline %s ...", model_name)
    pipe = StableDiffusionXLPipeline.from_pretrained(
        model_name, torch_dtype=torch.float16, use_safetensors=True
    )
    return pipe.to("cuda")


def _generate_sdxl(cfg: VisualsConfig, prompt: str, size: tuple[int, int],
                   video_format: VideoFormat, out_path: Path) -> None:
    import torch

    pipe = _load_sdxl(cfg.sdxl_model)
    # SDXL is happiest near 1024x1024; render at a native aspect then upscale.
    if size[0] >= size[1]:
        gen_size = (1344, 768)
    else:
        gen_size = (768, 1344)
    generator = torch.Generator("cuda").manual_seed(
        cfg.seed + int(hashlib.sha1(prompt.encode()).hexdigest()[:6], 16)
    )
    image = pipe(
        prompt=f"{prompt}, {_STYLE_SUFFIX[video_format]}",
        negative_prompt=_NEGATIVE_PROMPT,
        width=gen_size[0],
        height=gen_size[1],
        num_inference_steps=cfg.sdxl_steps,
        guidance_scale=cfg.sdxl_guidance,
        generator=generator,
    ).images[0]
    image.resize(size, Image.LANCZOS).save(out_path)


_PALETTES = {
    VideoFormat.NEWS: [
        ((8, 20, 45), (30, 60, 110)),
        ((10, 14, 30), (60, 30, 90)),
        ((6, 28, 38), (20, 70, 95)),
    ],
    VideoFormat.TIKTOK: [
        ((25, 5, 40), (120, 20, 90)),
        ((5, 10, 35), (200, 60, 40)),
        ((15, 5, 25), (40, 120, 160)),
    ],
}


def _generate_procedural(prompt: str, size: tuple[int, int],
                         video_format: VideoFormat, kind: SceneKind,
                         out_path: Path) -> None:
    rng = random.Random(hashlib.sha1(f"{prompt}|{kind.value}".encode()).hexdigest())
    top, bottom = rng.choice(_PALETTES[video_format])
    width, height = size
    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)

    for y in range(height):
        t = y / max(1, height - 1)
        color = tuple(int(a + (b - a) * t) for a, b in zip(top, bottom))
        draw.line([(0, y), (width, y)], fill=color)

    # Soft diagonal light beams for depth.
    beams = Image.new("L", (width, height), 0)
    beam_draw = ImageDraw.Draw(beams)
    for _ in range(4):
        x0 = rng.randint(-width // 2, width)
        beam_width = rng.randint(width // 10, width // 4)
        angle_offset = rng.randint(-width // 3, width // 3)
        beam_draw.polygon(
            [(x0, 0), (x0 + beam_width, 0),
             (x0 + beam_width + angle_offset, height), (x0 + angle_offset, height)],
            fill=rng.randint(14, 34),
        )
    beams = beams.filter(ImageFilter.GaussianBlur(width // 24))
    image = Image.composite(
        Image.new("RGB", (width, height), (255, 255, 255)), image, beams.point(lambda v: v)
    )

    # Vignette.
    vignette = Image.new("L", (width, height), 0)
    vignette_draw = ImageDraw.Draw(vignette)
    max_radius = math.hypot(width, height) / 2
    center = (width / 2, height / 2)
    step = 8
    for r in range(int(max_radius), 0, -step):
        darkness = int(90 * (r / max_radius) ** 2)
        vignette_draw.ellipse(
            [center[0] - r, center[1] - r, center[0] + r, center[1] + r], fill=darkness
        )
    vignette = vignette.filter(ImageFilter.GaussianBlur(width // 20))
    black = Image.new("RGB", (width, height), (0, 0, 0))
    image = Image.composite(image, black, vignette.point(lambda v: 255 - v))

    image.save(out_path)


def generate_background(cfg: VisualsConfig, prompt: str, size: tuple[int, int],
                        video_format: VideoFormat, kind: SceneKind,
                        out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        return out_path
    if cfg.backend == "sdxl":
        try:
            _generate_sdxl(cfg, prompt or "abstract news studio ambience", size,
                           video_format, out_path)
            return out_path
        except Exception as exc:
            log.warning("SDXL unavailable (%s); using procedural background.", exc)
    _generate_procedural(prompt, size, video_format, kind, out_path)
    return out_path
