from pathlib import Path

from claude_vid.config import Config
from claude_vid.ingest import parse_document
from claude_vid.models import SceneKind, VideoFormat
from claude_vid.script.generator import generate_script

SAMPLE = Path(__file__).parent.parent / "examples" / "sample_briefing.md"


def _no_llm_config() -> Config:
    cfg = Config()
    cfg.llm.enabled = False
    cfg.fidelity.verify_with_llm = False
    return cfg


def test_template_script_covers_all_sections_verbatim():
    item = parse_document(SAMPLE).items[0]
    for video_format in VideoFormat:
        script = generate_script(_no_llm_config(), item, video_format)
        narration = script.full_narration()
        assert item.background in narration
        assert item.official_position in narration
        assert item.recent_remarks in narration
        assert item.company_impact in narration
        for quote in item.pull_quotes:
            assert quote in narration


def test_template_script_scene_structure():
    item = parse_document(SAMPLE).items[1]
    script = generate_script(_no_llm_config(), item, VideoFormat.TIKTOK)
    kinds = [s.kind for s in script.scenes]
    assert kinds[0] == SceneKind.INTRO
    assert kinds[-1] == SceneKind.OUTRO
    assert kinds.count(SceneKind.QUOTE) == len(item.pull_quotes)
    assert SceneKind.IMPACT in kinds
    quote_scenes = [s for s in script.scenes if s.kind == SceneKind.QUOTE]
    assert [s.quote for s in quote_scenes] == item.pull_quotes
