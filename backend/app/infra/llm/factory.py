"""LLM client factory — one OpenAI-compatible protocol for all providers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .base import LLMClient
from .openai_compat import OpenAICompatClient

if TYPE_CHECKING:
    from ...config import AgentConfig


def create_llm_client(config: "AgentConfig") -> LLMClient:
    """Create an LLM client from config (DeepSeek / OpenAI / custom all use
    the OpenAI-compatible protocol)."""
    return OpenAICompatClient(config)
