#!/usr/bin/env bash
# One-time setup for a DGX (or any CUDA Linux box). Everything is local:
# the only downloads are model weights, fetched once and cached on disk.
set -euo pipefail

cd "$(dirname "$0")/.."

echo "==> System dependencies (ffmpeg, fonts, espeak for XTTS phonemizer)"
if command -v apt-get >/dev/null; then
    sudo apt-get update
    sudo apt-get install -y ffmpeg fonts-dejavu-core espeak-ng
fi

echo "==> Python environment"
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[dgx,docs,dev]"

echo "==> Ollama (local LLM server)"
if ! command -v ollama >/dev/null; then
    curl -fsSL https://ollama.com/install.sh | sh
fi
# DGX-class default. Swap for llama3.1:70b or a smaller model if preferred.
ollama pull qwen2.5:72b

echo "==> Pre-downloading local model weights (cached under ~/.cache and ~/.local)"
python - <<'PY'
# XTTS-v2 (TTS), SDXL (visuals), faster-whisper base (caption alignment).
# Each call downloads on first use and is a no-op afterwards.
from TTS.api import TTS
TTS("tts_models/multilingual/multi-dataset/xtts_v2")

from diffusers import StableDiffusionXLPipeline
import torch
StableDiffusionXLPipeline.from_pretrained(
    "stabilityai/stable-diffusion-xl-base-1.0",
    torch_dtype=torch.float16, use_safetensors=True)

from faster_whisper import WhisperModel
WhisperModel("base", compute_type="auto")
PY

echo
echo "Setup complete. Smoke test (no models needed):"
echo "  source .venv/bin/activate"
echo "  claude-vid generate examples/sample_briefing.md --dry-run"
echo "Full run:"
echo "  claude-vid generate examples/sample_briefing.md"
