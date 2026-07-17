"""DeepSeek API 客户端 — 标准 OpenAI-compatible /chat/completions 协议。

支持同步非流式调用、SSE 流式调用、自动重试和指数退避。
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import AsyncIterator

import httpx

from app.llm.base import LLMClient, LLMError


# ---------------------------------------------------------------------------
# 可重试的 HTTP 状态码
# ---------------------------------------------------------------------------
_RETRYABLE_STATUSES: frozenset[int] = frozenset({429, 500, 502, 503, 504})


class DeepSeekChatClient(LLMClient):
    """DeepSeek API 客户端。

    通过 OpenAI 兼容的 ``/chat/completions`` 端点与 DeepSeek 大模型通信。
    支持自动重试（429/5xx）与指数退避。

    Parameters
    ----------
    config:
        :class:`~app.config.AgentConfig` 实例，提供 API key、模型名称、
        超时和重试配置。
    """

    def __init__(self, config):
        # Lazy import to avoid circular dependency at type-check time.
        self._api_key: str = config.llm_api_key
        self._model: str = config.llm_model
        self._base_url: str = config.llm_base_url.rstrip("/")
        self._timeout: int = config.llm_timeout_seconds
        self._max_retries: int = config.llm_max_retries

        # Track last response metadata
        self._last_status: int | None = None
        self._last_elapsed_ms: int = 0
        self._last_model: str = ""
        self._last_attempts: int = 0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def chat(
        self, messages: list[dict], temperature: float = 0.3
    ) -> str:
        """发送消息并返回完整响应。

        Raises
        ------
        LLMError
            所有重试均失败或遇到不可重试的错误时抛出。
        """
        url = f"{self._base_url}/chat/completions"
        headers = self._build_headers()
        body = self._build_body(messages, temperature, stream=False)

        last_exc: Exception | None = None

        for attempt in range(1, self._max_retries + 1):
            t0 = time.monotonic()
            try:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    resp = await client.post(url, headers=headers, json=body)

                elapsed = int((time.monotonic() - t0) * 1000)

                if resp.status_code in _RETRYABLE_STATUSES and attempt < self._max_retries:
                    await asyncio.sleep(2 ** attempt)
                    continue

                self._record_meta(resp.status_code, elapsed, body["model"], attempt)

                if resp.status_code >= 400:
                    raise LLMError(
                        f"DeepSeek API 错误 (HTTP {resp.status_code}): {_extract_error(resp)}",
                        status_code=resp.status_code,
                    )

                data = resp.json()
                content: str = data["choices"][0]["message"]["content"]
                return content

            except LLMError:
                raise
            except httpx.TimeoutException:
                last_exc = LLMError("DeepSeek 服务响应超时，请稍后重试")
                if attempt < self._max_retries:
                    await asyncio.sleep(2 ** attempt)
                    continue
            except httpx.HTTPError as exc:
                last_exc = LLMError(f"DeepSeek 网络请求失败: {exc}")
                if attempt < self._max_retries:
                    await asyncio.sleep(2 ** attempt)
                    continue
            except Exception as exc:
                last_exc = LLMError(f"DeepSeek 调用异常: {exc}")
                if attempt < self._max_retries:
                    await asyncio.sleep(2 ** attempt)
                    continue

        raise last_exc or LLMError("DeepSeek 服务暂时不可用，请检查网络或稍后重试")

    async def chat_stream(
        self, messages: list[dict], temperature: float = 0.3
    ) -> AsyncIterator[str]:
        """流式返回响应文本片段（SSE）。"""
        url = f"{self._base_url}/chat/completions"
        headers = self._build_headers()
        body = self._build_body(messages, temperature, stream=True)

        last_exc: Exception | None = None

        for attempt in range(1, self._max_retries + 1):
            t0 = time.monotonic()
            try:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    async with client.stream(
                        "POST", url, headers=headers, json=body
                    ) as resp:
                        if resp.status_code in _RETRYABLE_STATUSES and attempt < self._max_retries:
                            await resp.aread()  # drain before retry
                            await asyncio.sleep(2 ** attempt)
                            continue

                        elapsed = int((time.monotonic() - t0) * 1000)

                        if resp.status_code >= 400:
                            body_bytes = await resp.aread()
                            self._record_meta(resp.status_code, elapsed, body["model"], attempt)
                            raise LLMError(
                                f"DeepSeek API 错误 (HTTP {resp.status_code}): {body_bytes.decode(errors='replace')[:500]}",
                                status_code=resp.status_code,
                            )

                        self._record_meta(resp.status_code, elapsed, body["model"], attempt)

                        async for line in resp.aiter_lines():
                            line = line.strip()
                            if not line:
                                continue
                            if line.startswith("data: "):
                                data_str = line[6:]
                                if data_str == "[DONE]":
                                    return
                                try:
                                    chunk = json.loads(data_str)
                                    delta = chunk["choices"][0].get("delta", {})
                                    content = delta.get("content", "")
                                    if content:
                                        yield content
                                except (json.JSONDecodeError, KeyError, IndexError):
                                    # Ignore malformed SSE chunks
                                    continue

                        return  # stream completed normally

            except LLMError:
                raise
            except httpx.TimeoutException:
                last_exc = LLMError("DeepSeek 服务响应超时，请稍后重试")
                if attempt < self._max_retries:
                    await asyncio.sleep(2 ** attempt)
                    continue
            except httpx.HTTPError as exc:
                last_exc = LLMError(f"DeepSeek 网络请求失败: {exc}")
                if attempt < self._max_retries:
                    await asyncio.sleep(2 ** attempt)
                    continue
            except Exception as exc:
                last_exc = LLMError(f"DeepSeek 调用异常: {exc}")
                if attempt < self._max_retries:
                    await asyncio.sleep(2 ** attempt)
                    continue

        raise last_exc or LLMError("DeepSeek 服务暂时不可用，请检查网络或稍后重试")

    # ------------------------------------------------------------------
    # last_response_info
    # ------------------------------------------------------------------

    @property
    def last_response_info(self) -> dict:
        """最近一次请求的元信息。"""
        return {
            "status": self._last_status,
            "elapsed_ms": self._last_elapsed_ms,
            "model": self._last_model,
            "attempts": self._last_attempts,
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _build_headers(self) -> dict[str, str]:
        key = (self._api_key or "").strip()
        if not key:
            raise LLMError("DeepSeek API Key 未配置，请在设置页面填入 API Key")
        return {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _build_body(
        self, messages: list[dict], temperature: float, stream: bool
    ) -> dict:
        return {
            "model": self._model,
            "messages": messages,
            "temperature": temperature,
            "stream": stream,
        }

    def _record_meta(
        self, status: int, elapsed_ms: int, model: str, attempts: int
    ) -> None:
        self._last_status = status
        self._last_elapsed_ms = elapsed_ms
        self._last_model = model
        self._last_attempts = attempts


# ---------------------------------------------------------------------------
# Module helpers
# ---------------------------------------------------------------------------


def _extract_error(resp: httpx.Response) -> str:
    """Try to extract a human-readable error from the response body."""
    try:
        data = resp.json()
        err = data.get("error", {})
        if isinstance(err, dict):
            return err.get("message", resp.text[:300])
        return str(err)[:300]
    except Exception:
        return resp.text[:300]
