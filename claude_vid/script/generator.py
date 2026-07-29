"""Turn a parsed Item into a per-format Script.

Primary path: local LLM writes the script under strict grounding rules,
then the fidelity layer verifies it (and regenerates once with feedback).
Fallback path (LLM disabled or unreachable): a deterministic template that
lifts the document text verbatim into scenes.
"""

from __future__ import annotations

import logging

from ..config import Config
from ..models import Item, Scene, SceneKind, Script, VideoFormat
from . import fidelity, llm, prompts

log = logging.getLogger(__name__)

_KIND_MAP = {k.value: k for k in SceneKind}


def _scenes_from_json(data: dict) -> list[Scene]:
    scenes = []
    for raw in data.get("scenes", []):
        kind = _KIND_MAP.get(str(raw.get("kind", "narration")).lower(), SceneKind.NARRATION)
        scene = Scene(
            kind=kind,
            voiceover=str(raw.get("voiceover", "")).strip(),
            headline=str(raw.get("headline", "")).strip(),
            subheadline=str(raw.get("subheadline", "")).strip(),
            quote=str(raw.get("quote", "")).strip() if kind == SceneKind.QUOTE else "",
            quote_attribution=str(raw.get("quote_attribution", "")).strip(),
            visual_prompt=str(raw.get("visual_prompt", "")).strip(),
        )
        if scene.voiceover or scene.quote:
            scenes.append(scene)
    if not scenes:
        raise llm.LLMError("LLM returned no usable scenes")
    return scenes


def _generate_with_llm(cfg: Config, item: Item, video_format: VideoFormat) -> Script:
    system = prompts.NEWS_SYSTEM if video_format == VideoFormat.NEWS else prompts.TIKTOK_SYSTEM
    feedback = ""
    attempts = 1 + max(0, cfg.fidelity.max_regenerations)
    last_violations: list[str] = []
    script = None
    for attempt in range(attempts):
        user = prompts.build_user_prompt(
            item.title,
            item.background,
            item.official_position,
            item.recent_remarks,
            item.pull_quotes,
            item.company_impact,
            feedback=feedback,
        )
        data = llm.chat_json(cfg.llm, system, user)
        script = Script(
            video_format=video_format,
            item_number=item.number,
            item_title=item.title,
            scenes=_scenes_from_json(data),
        )
        last_violations = fidelity.enforce(cfg, script, item)
        if not last_violations:
            return script
        log.warning(
            "Fidelity violations on attempt %d for item %d (%s): %s",
            attempt + 1, item.number, video_format.value, last_violations,
        )
        feedback = "\n".join(f"- {v}" for v in last_violations)
    raise fidelity.FidelityError(
        f"Script for item {item.number} ({video_format.value}) still fails "
        f"fidelity after {attempts} attempts:\n" + "\n".join(last_violations)
    )


def _template_script(item: Item, video_format: VideoFormat) -> Script:
    """Deterministic fallback: document text goes into the video verbatim."""
    news = video_format == VideoFormat.NEWS
    scenes: list[Scene] = [
        Scene(
            kind=SceneKind.INTRO,
            voiceover=(
                f"Our top story: {item.title}." if news
                else f"Here is what you need to know about {item.title}."
            ),
            headline=item.title,
            subheadline="Executive briefing" if news else "the briefing, but make it short",
            visual_prompt="dramatic newsroom skyline at dusk, abstract",
        ),
        Scene(
            kind=SceneKind.NARRATION,
            voiceover=item.background,
            headline="Background",
            visual_prompt="city skyline, documents on a desk, moody lighting",
        ),
        Scene(
            kind=SceneKind.NARRATION,
            voiceover=item.official_position,
            headline="Official position",
            visual_prompt="podium with microphones, flags, formal setting",
        ),
        Scene(
            kind=SceneKind.NARRATION,
            voiceover=item.recent_remarks,
            headline="Recent official remarks",
            visual_prompt="press conference room, cameras, warm spotlights",
        ),
    ]
    for quote in item.pull_quotes:
        scenes.append(
            Scene(
                kind=SceneKind.QUOTE,
                voiceover=("In their own words: " if news else "They said this. Word for word: ") + quote,
                headline="In their own words" if news else "direct quote.",
                quote=quote,
                visual_prompt="minimal dark studio backdrop, single spotlight",
            )
        )
    scenes.append(
        Scene(
            kind=SceneKind.IMPACT,
            voiceover=item.company_impact,
            headline="What this means for the business" if news else "so... what does this mean for us?",
            visual_prompt="modern office boardroom, glass walls, evening light",
        )
    )
    scenes.append(
        Scene(
            kind=SceneKind.OUTRO,
            voiceover=(
                "And that's the latest on this story. Back to you." if news
                else "And that's the whole story. You're all caught up."
            ),
            headline=item.title,
            visual_prompt="abstract closing graphic, slow motion light streaks",
        )
    )
    return Script(
        video_format=video_format,
        item_number=item.number,
        item_title=item.title,
        scenes=[s for s in scenes if s.voiceover.strip()],
    )


def generate_script(cfg: Config, item: Item, video_format: VideoFormat) -> Script:
    if cfg.llm.enabled:
        try:
            return _generate_with_llm(cfg, item, video_format)
        except llm.LLMError as exc:
            log.warning(
                "Local LLM unavailable (%s); falling back to verbatim template script.", exc
            )
    return _template_script(item, video_format)
