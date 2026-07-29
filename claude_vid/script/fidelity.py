"""Fidelity enforcement: the script must not stray from the document.

Two layers:
1. Deterministic: every quote scene's quote must appear verbatim
   (whitespace/punctuation-normalised) in the source item.
2. LLM judge: a second local-LLM pass flags any unsupported factual claim;
   failures trigger one regeneration with the violations fed back.
"""

from __future__ import annotations

import logging
import re
import unicodedata

from ..config import Config
from ..models import Item, Script
from . import llm, prompts

log = logging.getLogger(__name__)


class FidelityError(RuntimeError):
    pass


def _normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'")
    text = re.sub(r"[^\w\s']", " ", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def check_verbatim_quotes(script: Script, item: Item) -> list[str]:
    """Return a list of violation messages for non-verbatim quotes."""
    source = _normalise(item.source_text())
    violations = []
    for i, scene in enumerate(script.scenes):
        if scene.quote and _normalise(scene.quote) not in source:
            violations.append(
                f"Scene {i}: quote is not verbatim from the source: \"{scene.quote}\""
            )
    return violations


def repair_quotes(script: Script, item: Item) -> None:
    """Force quote scenes to use the exact source quote when one is close.

    Matches each scene quote to the most-overlapping source pull quote and
    substitutes the source text, guaranteeing verbatim quotes on screen.
    """
    if not item.pull_quotes:
        return
    for scene in script.scenes:
        if not scene.quote:
            continue
        scene_words = set(_normalise(scene.quote).split())
        best, best_overlap = None, 0.0
        for source_quote in item.pull_quotes:
            words = set(_normalise(source_quote).split())
            if not words:
                continue
            overlap = len(scene_words & words) / len(words)
            if overlap > best_overlap:
                best, best_overlap = source_quote, overlap
        if best is not None and best_overlap >= 0.5:
            scene.quote = best


def llm_verify(cfg: Config, script: Script, item: Item) -> list[str]:
    """Run the LLM judge. Returns violation strings (empty = pass)."""
    lines = []
    for scene in script.scenes:
        parts = [scene.voiceover]
        if scene.headline:
            parts.append(f"[on screen: {scene.headline}]")
        if scene.quote:
            parts.append(f"[quote on screen: {scene.quote}]")
        lines.append(" ".join(parts))
    result = llm.chat_json(
        cfg.llm,
        prompts.VERIFY_SYSTEM,
        prompts.build_verify_prompt(item.source_text(), lines),
    )
    if str(result.get("verdict", "")).lower() == "pass":
        return []
    return [
        f"Scene {v.get('scene', '?')}: {v.get('text', '')} — {v.get('reason', '')}"
        for v in result.get("violations", [])
    ] or ["Judge returned fail without details"]


def enforce(cfg: Config, script: Script, item: Item) -> list[str]:
    """Run all fidelity checks. Returns violations needing regeneration."""
    violations: list[str] = []
    if cfg.fidelity.enforce_verbatim_quotes:
        repair_quotes(script, item)
        violations += check_verbatim_quotes(script, item)
    if cfg.fidelity.verify_with_llm and cfg.llm.enabled:
        try:
            violations += llm_verify(cfg, script, item)
        except llm.LLMError as exc:
            log.warning("Fidelity LLM pass unavailable, relying on verbatim checks: %s", exc)
    return violations
