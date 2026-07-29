"""Parse source documents into structured Items.

Documents follow a fixed template, repeated once per item:

    Item 1: <optional title>
    Background
    ...
    Official position on 1 view
    ...
    Recent official remarks
    ...
    Pull-Quotes
    ...
    How would this affect my company
    ...

Markdown, plain text, and .docx are supported. Section headers are matched
case-insensitively and tolerate markdown heading markers, bold markers,
numbering, and trailing colons.
"""

from __future__ import annotations

import re
from pathlib import Path

from ..models import DocumentBundle, Item

# Canonical section key -> regexes that recognise the header line.
_SECTION_PATTERNS: dict[str, list[str]] = {
    "background": [r"background"],
    "official_position": [r"official\s+position(\s+on\s+1\s+view)?(\s+on\s+one\s+view)?"],
    "recent_remarks": [r"recent\s+official\s+remarks", r"official\s+remarks"],
    "pull_quotes": [r"pull[\s\-]?quotes?"],
    "company_impact": [
        r"how\s+would\s+this\s+affect\s+(my|the|our)\s+company",
        r"company\s+impact",
        r"impact\s+on\s+(my|the|our)\s+company",
    ],
}

_ITEM_PATTERN = re.compile(
    r"^\s*(?:#+\s*)?(?:\*\*)?\s*item\s+(\d+)\s*[:.\-]?\s*(.*?)\s*(?:\*\*)?\s*$",
    re.IGNORECASE,
)


def _strip_header_decoration(line: str) -> str:
    line = re.sub(r"^\s*#+\s*", "", line)
    line = re.sub(r"^\s*\d+[.)]\s*", "", line)
    line = line.replace("**", "").replace("__", "")
    return line.strip().rstrip(":").strip()


def _match_section(line: str) -> str | None:
    cleaned = _strip_header_decoration(line)
    if not cleaned or len(cleaned) > 60:
        return None
    for key, patterns in _SECTION_PATTERNS.items():
        for pattern in patterns:
            if re.fullmatch(pattern, cleaned, re.IGNORECASE):
                return key
    return None


def _split_pull_quotes(text: str) -> list[str]:
    quotes: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        line = re.sub(r"^[-*•]\s*", "", line)
        line = re.sub(r"^\d+[.)]\s*", "", line)
        line = line.strip().strip('"').strip("“”").strip()
        if line:
            quotes.append(line)
    return quotes


def _read_lines(path: Path) -> list[str]:
    suffix = path.suffix.lower()
    if suffix == ".docx":
        try:
            import docx  # type: ignore
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "Reading .docx requires python-docx: pip install python-docx"
            ) from exc
        document = docx.Document(str(path))
        return [p.text for p in document.paragraphs]
    if suffix == ".pdf":
        try:
            import pypdf  # type: ignore
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("Reading .pdf requires pypdf: pip install pypdf") from exc
        reader = pypdf.PdfReader(str(path))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
        return text.splitlines()
    return path.read_text(encoding="utf-8").splitlines()


def parse_document(path: str | Path) -> DocumentBundle:
    path = Path(path)
    lines = _read_lines(path)

    bundle = DocumentBundle(title=path.stem.replace("_", " ").replace("-", " ").strip(), source_path=path)

    # Collected per item: {"title": str, "sections": {key: [lines]}}
    raw_items: list[dict] = []
    current_item: dict | None = None
    current_section: str | None = None
    preamble: list[str] = []

    for line in lines:
        item_match = _ITEM_PATTERN.match(line)
        if item_match:
            current_item = {"title": item_match.group(2).strip(), "sections": {}}
            raw_items.append(current_item)
            current_section = None
            continue

        section_key = _match_section(line)
        if section_key:
            if current_item is None:
                # Document without explicit "Item N" markers: treat the first
                # Background header as the start of item 1, and each
                # subsequent Background as a new item.
                current_item = {"title": "", "sections": {}}
                raw_items.append(current_item)
            elif section_key == "background" and "background" in current_item["sections"]:
                current_item = {"title": "", "sections": {}}
                raw_items.append(current_item)
            current_section = section_key
            current_item["sections"][section_key] = []
            continue

        if current_item is None:
            if line.strip():
                preamble.append(line.strip())
            continue
        if current_section is None:
            if line.strip() and not current_item["title"]:
                current_item["title"] = _strip_header_decoration(line)
            continue
        current_item["sections"][current_section].append(line)

    # A non-empty first preamble line often names the document.
    if preamble:
        bundle.title = _strip_header_decoration(preamble[0]) or bundle.title

    for index, raw in enumerate(raw_items, start=1):
        sections = {k: "\n".join(v).strip() for k, v in raw["sections"].items()}
        missing = [k for k in _SECTION_PATTERNS if k not in sections or not sections[k]]
        if len(missing) == len(_SECTION_PATTERNS):
            continue  # marker with no content at all
        item = Item(
            number=index,
            title=raw["title"] or f"Item {index}",
            background=sections.get("background", ""),
            official_position=sections.get("official_position", ""),
            recent_remarks=sections.get("recent_remarks", ""),
            pull_quotes=_split_pull_quotes(sections.get("pull_quotes", "")),
            company_impact=sections.get("company_impact", ""),
        )
        bundle.items.append(item)

    if not bundle.items:
        raise ValueError(
            f"No items found in {path}. Expected sections: Background, "
            "Official position on 1 view, Recent official remarks, "
            "Pull-Quotes, How would this affect my company."
        )
    return bundle
