# claude-vid — fully local document-to-video generator

Turns structured briefing documents into narrated videos that make the
material more enjoyable for senior leadership — without ever changing the
facts. Two output formats:

- **`news`** — 16:9 news-broadcast style: anchor narration, brand bar,
  lower thirds, full-screen quote cards, scrolling ticker.
- **`tiktok`** — 9:16 short-form drama style: hook opening, rapid pacing,
  big word-by-word karaoke captions, mic-drop quote cards, progress bar.

Everything runs on your own hardware (built for a DGX-class GPU box).
No cloud APIs, no data leaves the machine.

## Content fidelity — the core guarantee

The videos are a re-presentation of the document, not a remix of it:

1. **Strict grounding prompt.** The local LLM is instructed that the
   document is "the complete universe of allowed facts" — it may rephrase
   for tone and pacing, but may not add facts, numbers, names, dates, or
   speculation.
2. **Verbatim quote enforcement (deterministic).** Every pull quote shown
   on screen is checked (whitespace/punctuation-normalised) against the
   source; near-misses are automatically replaced with the exact source
   text, and true mismatches fail the script.
3. **LLM fidelity judge.** A second local-LLM pass reviews the finished
   script line-by-line against the source and flags unsupported claims.
   Failures trigger one regeneration with the violations fed back; if it
   still fails, generation stops with an error rather than shipping an
   unfaithful video.
4. **`--no-llm` verbatim mode.** Skips paraphrasing entirely: the
   document text itself becomes the narration, wrapped in format-specific
   intros/outros. Zero paraphrase risk.

## Document template

One document can contain any number of items; each item repeats this
template (markdown, plain text, `.docx`, and `.pdf` are all accepted;
headers are matched case-insensitively):

```
Item 1: <optional title>
Background
...
Official position on 1 view
...
Recent official remarks
...
Pull-Quotes
- "..."
- "..."
How would this affect my company
...

Item 2: ...
```

See [`examples/sample_briefing.md`](examples/sample_briefing.md) (fictional
sample content).

## Architecture

```
document (.md/.txt/.docx/.pdf)
   │  ingest/parser.py        — splits into Items with the 5 template sections
   ▼
script/generator.py           — local LLM (Ollama/vLLM, OpenAI-compatible API)
   │                            writes scene-by-scene scripts per format
   │  script/fidelity.py      — verbatim quote checks + LLM judge + retry
   ▼
tts/synthesize.py             — Coqui XTTS-v2 (distinct anchor vs. narrator
   │                            voices, optional voice cloning) or Piper;
   │                            word timings for captions (faster-whisper
   │                            refinement when installed)
   ▼
visuals/backgrounds.py        — SDXL background imagery per scene (abstract
   │                            mood only — never carries information),
   │                            procedural PIL fallback
   ▼
render/news.py, render/tiktok.py — MoviePy/FFmpeg composition per format
   ▼
outputs/<doc>/<format>/item_NN_<title>.mp4  (+ all_items.mp4 compilation)
```

## Setup (DGX / CUDA Linux)

```bash
git clone <this repo> && cd claude-vid
bash scripts/setup_dgx.sh     # ffmpeg + venv + pip deps + Ollama + model weights
source .venv/bin/activate
```

The setup script installs [Ollama](https://ollama.com) and pulls
`qwen2.5:72b` (a DGX handles this comfortably; swap in `config/default.yaml`
for `llama3.1:70b` or anything smaller). If you already run **vLLM**, skip
Ollama and point `llm.base_url` at `http://localhost:8000/v1`.

Local model stack (all cached on disk after first download):

| Stage    | Default model                | Alternative           |
|----------|------------------------------|-----------------------|
| Script   | `qwen2.5:72b` via Ollama     | any vLLM-served model |
| Voice    | Coqui XTTS-v2                | Piper (CPU-only)      |
| Visuals  | Stable Diffusion XL base 1.0 | procedural gradients  |
| Captions | proportional timing          | faster-whisper `base` |

## Usage

```bash
# Both formats, every item in the document:
claude-vid generate examples/sample_briefing.md

# One format, specific items:
claude-vid generate briefing.docx --format news
claude-vid generate briefing.md --format tiktok --items 1,3

# Check how a document parses before rendering:
claude-vid parse briefing.md

# Verbatim mode (no paraphrasing at all):
claude-vid generate briefing.md --no-llm

# Fast smoke test with no models (silent audio, procedural backgrounds):
claude-vid generate briefing.md --dry-run

# Custom config:
claude-vid generate briefing.md --config config/default.yaml
```

Outputs land in `outputs/<document>/<format>/`: one MP4 per item, an
`all_items.mp4` compilation when there are multiple items, and the
generated script as JSON (`item_NN_script.json`) so the narration can be
reviewed against the source document before circulating the video.

## Configuration

All knobs live in [`config/default.yaml`](config/default.yaml): LLM
endpoint/model, TTS backend and per-format voices (including voice cloning
from a short reference WAV), SDXL settings, resolution/fps/branding, and
fidelity enforcement options.

## Tests

```bash
pip install -e ".[dev]"
pytest
```
