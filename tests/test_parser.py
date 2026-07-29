from pathlib import Path

import pytest

from claude_vid.ingest import parse_document

SAMPLE = Path(__file__).parent.parent / "examples" / "sample_briefing.md"


def test_parses_two_items():
    bundle = parse_document(SAMPLE)
    assert len(bundle.items) == 2
    assert bundle.items[0].title == "New Data Residency Rules"
    assert bundle.items[1].title == "Proposed AI Disclosure Standard"


def test_sections_populated():
    item = parse_document(SAMPLE).items[0]
    assert "National Data Authority" in item.background
    assert "supervisory access" in item.official_position
    assert "July 24 press briefing" in item.recent_remarks
    assert "foreign cloud region" in item.company_impact


def test_pull_quotes_are_verbatim_and_unquoted():
    item = parse_document(SAMPLE).items[0]
    assert item.pull_quotes == [
        "Supervision cannot depend on a subpoena to another jurisdiction.",
        "Twelve months is a generous runway, and it will not be extended.",
    ]


def test_headers_matched_loosely(tmp_path):
    doc = tmp_path / "loose.txt"
    doc.write_text(
        "Item 1 - Some Topic\n"
        "BACKGROUND:\ncontext here\n"
        "## Official Position\nthe position\n"
        "**Recent official remarks**\nthe remarks\n"
        "Pull quotes\n- a quote\n"
        "Impact on our company\nthe impact\n"
    )
    item = parse_document(doc).items[0]
    assert item.background == "context here"
    assert item.official_position == "the position"
    assert item.recent_remarks == "the remarks"
    assert item.pull_quotes == ["a quote"]
    assert item.company_impact == "the impact"


def test_empty_document_raises(tmp_path):
    doc = tmp_path / "empty.txt"
    doc.write_text("nothing structured here\n")
    with pytest.raises(ValueError):
        parse_document(doc)
