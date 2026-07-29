"""Command-line interface.

    claude-vid generate briefing.md                      # both formats
    claude-vid generate briefing.md --format news
    claude-vid generate briefing.md --format tiktok --items 2
    claude-vid parse briefing.md                         # inspect parsing
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .config import Config
from .ingest import parse_document
from .models import VideoFormat
from . import pipeline


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("document", type=Path, help="Source document (.md, .txt, .docx, .pdf)")
    parser.add_argument("--config", type=Path, default=None, help="YAML config file")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="claude-vid",
        description="Fully local document-to-video generator (news + TikTok formats).",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="Generate videos from a document")
    _add_common(gen)
    gen.add_argument(
        "--format", dest="formats", action="append",
        choices=[f.value for f in VideoFormat],
        help="Output format; repeatable. Default: all formats.",
    )
    gen.add_argument(
        "--items", type=lambda s: [int(x) for x in s.split(",")], default=None,
        help="Only render these item numbers, e.g. --items 1,3",
    )
    gen.add_argument("--out", type=Path, default=None, help="Output directory")
    gen.add_argument("--no-llm", action="store_true",
                     help="Skip the LLM and use the verbatim template script")
    gen.add_argument("--dry-run", action="store_true",
                     help="Fast preview: silent audio + procedural backgrounds")

    parse_cmd = sub.add_parser("parse", help="Show how a document is parsed into items")
    _add_common(parse_cmd)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    cfg = Config.load(args.config)

    if args.command == "parse":
        bundle = parse_document(args.document)
        print(f"Document: {bundle.title}  ({len(bundle.items)} item(s))\n")
        for item in bundle.items:
            print(f"── Item {item.number}: {item.title}")
            print(f"   Background:        {item.background[:100]}...")
            print(f"   Official position: {item.official_position[:100]}...")
            print(f"   Recent remarks:    {item.recent_remarks[:100]}...")
            print(f"   Pull quotes:       {len(item.pull_quotes)}")
            for quote in item.pull_quotes:
                print(f'     • "{quote}"')
            print(f"   Company impact:    {item.company_impact[:100]}...\n")
        return 0

    if args.out:
        cfg.work_dir = args.out
    if args.no_llm:
        cfg.llm.enabled = False
        cfg.fidelity.verify_with_llm = False
    if args.dry_run:
        cfg.tts.backend = "silence"
        cfg.visuals.backend = "procedural"
        cfg.llm.enabled = False
        cfg.fidelity.verify_with_llm = False

    formats = [VideoFormat(f) for f in args.formats] if args.formats else None
    outputs = pipeline.run(cfg, args.document, formats=formats, items_filter=args.items)

    print("\nDone. Generated videos:")
    for format_name, paths in outputs.items():
        for path in paths:
            print(f"  [{format_name}] {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
