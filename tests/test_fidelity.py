from claude_vid.ingest import parse_document
from claude_vid.models import Scene, SceneKind, Script, VideoFormat
from claude_vid.script.fidelity import check_verbatim_quotes, repair_quotes

from pathlib import Path

SAMPLE = Path(__file__).parent.parent / "examples" / "sample_briefing.md"


def _script_with_quote(quote: str) -> Script:
    return Script(
        video_format=VideoFormat.NEWS,
        item_number=1,
        item_title="t",
        scenes=[Scene(kind=SceneKind.QUOTE, voiceover="v", quote=quote)],
    )


def test_verbatim_quote_passes():
    item = parse_document(SAMPLE).items[0]
    script = _script_with_quote(item.pull_quotes[0])
    assert check_verbatim_quotes(script, item) == []


def test_paraphrased_quote_fails():
    item = parse_document(SAMPLE).items[0]
    script = _script_with_quote("Supervision should never rely on foreign subpoenas.")
    assert check_verbatim_quotes(script, item)


def test_near_miss_quote_is_repaired_to_source_text():
    item = parse_document(SAMPLE).items[0]
    # Same quote but trimmed — repair should restore the exact source quote.
    script = _script_with_quote("Supervision cannot depend on a subpoena")
    repair_quotes(script, item)
    assert script.scenes[0].quote == item.pull_quotes[0]
    assert check_verbatim_quotes(script, item) == []


def test_punctuation_and_case_do_not_fail_verbatim_check():
    item = parse_document(SAMPLE).items[0]
    script = _script_with_quote(item.pull_quotes[0].upper().rstrip("."))
    assert check_verbatim_quotes(script, item) == []
