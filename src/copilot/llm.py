"""Swappable chat-completion backends: hosted (Anthropic) or local (Ollama)."""

from __future__ import annotations

import httpx

from copilot.config import Settings


def complete(settings: Settings, system: str, user: str, max_tokens: int = 1024) -> str:
    provider = settings.llm_provider.lower()
    if provider == "anthropic":
        return _anthropic(settings, system, user, max_tokens)
    if provider == "ollama":
        return _ollama(settings, system, user)
    raise ValueError(f"Unknown LLM_PROVIDER: {settings.llm_provider!r}")


def _anthropic(settings: Settings, system: str, user: str, max_tokens: int) -> str:
    import anthropic  # lazy: optional dependency

    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
    msg = client.messages.create(
        model=settings.llm_model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return "".join(block.text for block in msg.content if block.type == "text")


def _ollama(settings: Settings, system: str, user: str) -> str:
    resp = httpx.post(
        f"{settings.ollama_host.rstrip('/')}/api/chat",
        json={
            "model": settings.llm_model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        },
        timeout=300,
    )
    resp.raise_for_status()
    return resp.json()["message"]["content"]
