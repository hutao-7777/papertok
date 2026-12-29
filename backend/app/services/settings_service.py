"""Settings service: validation, persistence and runtime reconfiguration."""

from __future__ import annotations

import time
from typing import Awaitable, Callable

from ..config import AgentConfig
from ..errors import InvalidInputError
from ..infra.db.repositories import SettingsRepo
from ..infra.llm.openai_compat import OpenAICompatClient

_ALLOWED_SETTINGS = {
    "llm_api_key", "llm_base_url", "llm_model", "llm_timeout_seconds",
    "llm_max_retries", "llm_provider", "quality_scoring_enabled",
    "quality_top_n", "target_min", "target_max", "max_iterations",
}

_CREDENTIAL_KEYS = {
    "llm_api_key", "llm_base_url", "llm_model",
    "llm_timeout_seconds", "llm_max_retries", "llm_provider",
}

ReconfigureFn = Callable[[AgentConfig], Awaitable[None]]

_BOOL_VALUES = frozenset({"true", "false", "1", "0", "yes", "no"})


def _is_secret_key(key: str) -> bool:
    low = key.lower()
    return "api_key" in low or "token" in low or "secret" in low


class SettingsService:
    def __init__(self, config: AgentConfig, repo: SettingsRepo, reconfigure: ReconfigureFn):
        self.config = config
        self.repo = repo
        self.reconfigure = reconfigure

    async def get_masked(self) -> dict:
        settings = await self.repo.all()
        masked: dict = {}
        for k, v in settings.items():
            if _is_secret_key(k):
                masked[k] = "***"
                masked[f"has_{k}"] = bool(v)
            else:
                masked[k] = v
        if "has_llm_api_key" not in masked:
            masked["has_llm_api_key"] = bool(self.config.llm_api_key)
        if "llm_model" not in masked:
            masked["llm_model"] = self.config.llm_model
        return masked

    async def update(self, body: dict) -> None:
        if not isinstance(body, dict):
            raise InvalidInputError("请求体必须是 JSON 对象")
        bad_keys = set(body) - _ALLOWED_SETTINGS
        if bad_keys:
            raise InvalidInputError(f"不允许的配置项: {sorted(bad_keys)}")
        converted: dict = {}
        field_types = AgentConfig._field_types()
        for key, value in body.items():
            raw = str(value).strip()
            if _is_secret_key(key) and raw in ("", "***"):
                # The masked sentinel returned by get_masked() means "unchanged".
                continue
            if field_types.get(key) is bool and raw.lower() not in _BOOL_VALUES:
                raise InvalidInputError(f"配置值类型错误 ({key}): 期望 true/false")
            try:
                converted[key] = AgentConfig._convert_value(key, raw)
            except ValueError as exc:
                raise InvalidInputError(f"配置值类型错误 ({key}): {exc}") from exc
        for key, value in converted.items():
            await self.repo.set(key, str(value))
            if hasattr(self.config, key):
                setattr(self.config, key, value)
        if _CREDENTIAL_KEYS & set(converted):
            await self.reconfigure(self.config)

    async def test_llm(self, api_key: str = "", base_url: str | None = None,
                       model: str | None = None) -> dict:
        key = api_key or self.config.llm_api_key
        if not key:
            raise InvalidInputError("未配置 API Key")

        class _TestConfig:
            llm_api_key = key
            llm_base_url = base_url or self.config.llm_base_url or "https://api.deepseek.com/v1"
            llm_model = model or self.config.llm_model or "deepseek-chat"
            llm_timeout_seconds = 30
            llm_max_retries = 1

        test_config = _TestConfig()
        client = OpenAICompatClient(test_config)
        start = time.time()
        # LLMError from client.chat propagates to the caller unchanged.
        response = await client.chat(
            [{"role": "user", "content": "Hello"}], temperature=0.1
        )
        elapsed_ms = int((time.time() - start) * 1000)
        return {
            "ok": True,
            "model": test_config.llm_model,
            "elapsed_ms": elapsed_ms,
            "response": response[:200],
        }
