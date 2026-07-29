"""claude-vid: fully local document-to-video generation.

Turns structured briefing documents into narrated videos in multiple
formats (news broadcast, TikTok short-form) using only locally hosted
models: an OpenAI-compatible local LLM (Ollama / vLLM), local TTS
(Coqui XTTS-v2 / Piper), and local image generation (SDXL) with a
procedural fallback. No network calls to external services.
"""

__version__ = "0.1.0"
