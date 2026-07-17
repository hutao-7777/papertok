"""Tests for the LLM abstraction layer.

Covers:
- DeepSeekChatClient chat + chat_stream
- Retry behaviour on 429/5xx
- Timeout → LLMError
- factory.create_llm_client
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.config import AgentConfig
from app.llm.base import LLMClient, LLMError
from app.llm.deepseek import DeepSeekChatClient
from app.llm.factory import create_llm_client


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_config(**overrides) -> AgentConfig:
    """Return an AgentConfig with sensible test defaults."""
    defaults = {
        "llm_api_key": "sk-test",
        "llm_model": "deepseek-chat",
        "llm_base_url": "https://api.deepseek.com/v1",
        "llm_timeout_seconds": 10,
        "llm_max_retries": 3,
    }
    defaults.update(overrides)
    return AgentConfig(**defaults)


def _messages() -> list[dict]:
    return [{"role": "user", "content": "你好，介绍一下自己"}]


def _mock_response(status: int, content: str, model: str = "deepseek-chat") -> httpx.Response:
    """Build a synthetic httpx.Response for use with a mock transport."""
    body = json.dumps({
        "choices": [{"message": {"role": "assistant", "content": content}}],
        "model": model,
    }).encode()
    return httpx.Response(status, content=body, request=MagicMock())


def _mock_error_response(status: int, message: str = "something went wrong") -> httpx.Response:
    body = json.dumps({"error": {"message": message}}).encode()
    return httpx.Response(status, content=body, request=MagicMock())


# ---------------------------------------------------------------------------
# DeepSeekChatClient — success
# ---------------------------------------------------------------------------

class TestChatSuccess:
    async def test_chat_returns_content(self):
        """chat() should return choices[0].message.content."""
        cfg = _make_config()
        client = DeepSeekChatClient(cfg)

        mock_resp = _mock_response(200, "你好！我是 DeepSeek 助手。")

        with patch.object(httpx.AsyncClient, "post", return_value=mock_resp) as mock_post:
            # We need the mock to actually be async
            async def _post(*a, **kw):
                return mock_resp
            mock_post.side_effect = _post
            result = await client.chat(_messages())

        assert result == "你好！我是 DeepSeek 助手。"
        assert client.last_response_info["status"] == 200
        assert client.last_response_info["model"] == "deepseek-chat"
        assert client.last_response_info["attempts"] == 1

    async def test_last_response_info_updated(self):
        cfg = _make_config()
        client = DeepSeekChatClient(cfg)

        mock_resp = _mock_response(200, "ok")
        with patch.object(httpx.AsyncClient, "post", return_value=mock_resp):
            # Override so it's async-callable
            mock_resp.request = MagicMock()
            async def _post(*a, **kw):
                return mock_resp
            httpx.AsyncClient.post = _post  # type: ignore[method-assign]
            await client.chat(_messages())

        info = client.last_response_info
        assert info["status"] == 200
        assert info["model"] == "deepseek-chat"
        assert isinstance(info["elapsed_ms"], int)


# ---------------------------------------------------------------------------
# DeepSeekChatClient — retry
# ---------------------------------------------------------------------------

class TestRetryBehavior:
    """Test that retryable status codes trigger retries."""

    RETRYABLE = [429, 500, 502, 503, 504]

    @pytest.mark.parametrize("status", RETRYABLE)
    async def test_retry_on_status_then_success(self, status):
        """First call fails with retryable status, second succeeds."""
        cfg = _make_config(llm_max_retries=3)
        client = DeepSeekChatClient(cfg)

        call_count = [0]

        async def _post(url, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                return _mock_error_response(status)
            return _mock_response(200, "success after retry")

        with patch.object(httpx.AsyncClient, "post", side_effect=_post):
            # Since httpx.AsyncClient(...) creates a new instance, we need to
            # patch the class method differently
            with patch.object(httpx.AsyncClient, "__init__", lambda self, **kw: None):
                with patch.object(httpx.AsyncClient, "post", new=_post):
                    pass  # This won't quite work due to context manager nesting

        # Use a more direct approach: patch the module-level AsyncClient
        import app.llm.deepseek as ds_module

        original = ds_module.httpx.AsyncClient
        try:
            # We patch the class constructor + post method
            ds_module.httpx.AsyncClient = _FakeAsyncClientFactory(_post)
            result = await client.chat(_messages())
            assert result == "success after retry"
            assert client.last_response_info["attempts"] == 2
            assert client.last_response_info["status"] == 200
        finally:
            ds_module.httpx.AsyncClient = original

    async def test_all_retries_exhausted(self):
        """When all attempts fail with retryable status, LLMError is raised."""
        cfg = _make_config(llm_max_retries=2)
        client = DeepSeekChatClient(cfg)

        async def _post(url, **kwargs):
            return _mock_error_response(500)

        import app.llm.deepseek as ds_module
        original = ds_module.httpx.AsyncClient
        try:
            ds_module.httpx.AsyncClient = _FakeAsyncClientFactory(_post)
            with pytest.raises(LLMError) as exc_info:
                await client.chat(_messages())
            assert exc_info.value.status_code == 500
        finally:
            ds_module.httpx.AsyncClient = original

    async def test_non_retryable_status_raises_immediately(self):
        """400 should not be retried — raises immediately."""
        cfg = _make_config(llm_max_retries=3)
        client = DeepSeekChatClient(cfg)

        call_count = [0]

        async def _post(url, **kwargs):
            call_count[0] += 1
            return _mock_error_response(400, "bad request")

        import app.llm.deepseek as ds_module
        original = ds_module.httpx.AsyncClient
        try:
            ds_module.httpx.AsyncClient = _FakeAsyncClientFactory(_post)
            with pytest.raises(LLMError) as exc_info:
                await client.chat(_messages())
            assert exc_info.value.status_code == 400
            assert call_count[0] == 1  # no retry
        finally:
            ds_module.httpx.AsyncClient = original


# ---------------------------------------------------------------------------
# DeepSeekChatClient — timeout
# ---------------------------------------------------------------------------

class TestTimeout:
    async def test_timeout_raises_llm_error(self):
        """A timeout should raise LLMError with a Chinese message."""
        cfg = _make_config(llm_timeout_seconds=1, llm_max_retries=1)
        client = DeepSeekChatClient(cfg)

        async def _post_timeout(url, **kwargs):
            raise httpx.TimeoutException("timed out")

        import app.llm.deepseek as ds_module
        original = ds_module.httpx.AsyncClient
        try:
            ds_module.httpx.AsyncClient = _FakeAsyncClientFactory(_post_timeout)
            with pytest.raises(LLMError) as exc_info:
                await client.chat(_messages())
            assert "超时" in str(exc_info.value)
        finally:
            ds_module.httpx.AsyncClient = original


# ---------------------------------------------------------------------------
# DeepSeekChatClient — chat_stream
# ---------------------------------------------------------------------------

class TestChatStream:
    async def test_chat_stream_yields_sse_chunks(self):
        cfg = _make_config()
        client = DeepSeekChatClient(cfg)

        # Build SSE-style chunks
        chunks = [
            'data: {"choices":[{"delta":{"content":"你好"}}]}\n\n',
            'data: {"choices":[{"delta":{"content":"！"}}]}\n\n',
            'data: [DONE]\n\n',
        ]

        class _FakeStreamResponse:
            status_code = 200

            async def aread(self):
                pass  # not used on success

            async def aiter_lines(self):
                for c in chunks:
                    yield c

        mock_resp = _FakeStreamResponse()

        import app.llm.deepseek as ds_module
        original_cls = ds_module.httpx.AsyncClient

        class _StreamingClient:
            def __init__(self, **kw):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *a):
                pass
            async def stream(self, method, url, **kw):
                class _Ctx:
                    async def __aenter__(self2):
                        return mock_resp
                    async def __aexit__(self2, *a):
                        pass
                return _Ctx()

        try:
            ds_module.httpx.AsyncClient = _StreamingClient
            results = []
            async for text in client.chat_stream(_messages()):
                results.append(text)
            assert results == ["你好", "！"]
        finally:
            ds_module.httpx.AsyncClient = original_cls

    async def test_chat_stream_retry_on_error(self):
        cfg = _make_config(llm_max_retries=2)
        client = DeepSeekChatClient(cfg)

        call_count = [0]

        import app.llm.deepseek as ds_module
        original_cls = ds_module.httpx.AsyncClient

        class _StreamingClientRetry:
            def __init__(self, **kw):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *a):
                pass
            async def stream(self, method, url, **kw):
                call_count[0] += 1
                class _Ctx:
                    async def __aenter__(self2):
                        if call_count[0] == 1:
                            self2._resp = _FakeStreamResponse(500)
                        else:
                            self2._resp = _FakeStreamResponse(200, ['data: {"choices":[{"delta":{"content":"ok"}}]}\n\n', 'data: [DONE]\n\n'])
                        return self2._resp
                    async def __aexit__(self2, *a):
                        pass
                return _Ctx()

        class _FakeStreamResponse:
            def __init__(self, status, lines=None):
                self.status_code = status
                self._lines = lines or []
                self._read = False

            async def aread(self):
                self._read = True

            async def aiter_lines(self):
                for line in self._lines:
                    yield line

        try:
            ds_module.httpx.AsyncClient = _StreamingClientRetry
            results = []
            async for text in client.chat_stream(_messages()):
                results.append(text)
            assert results == ["ok"]
            assert call_count[0] == 2  # first 500, second 200
        finally:
            ds_module.httpx.AsyncClient = original_cls


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

class TestFactory:
    def test_create_deepseek_client(self):
        cfg = _make_config(llm_provider="deepseek")
        client = create_llm_client(cfg)
        assert isinstance(client, DeepSeekChatClient)
        assert isinstance(client, LLMClient)

    def test_create_openai_client(self):
        cfg = _make_config(llm_provider="openai")
        client = create_llm_client(cfg)
        assert isinstance(client, DeepSeekChatClient)

    def test_create_custom_client(self):
        cfg = _make_config(llm_provider="custom")
        client = create_llm_client(cfg)
        assert isinstance(client, DeepSeekChatClient)

    def test_unknown_provider_falls_back(self):
        """Unknown provider should default to DeepSeekChatClient."""
        cfg = _make_config(llm_provider="nonexistent-provider")
        client = create_llm_client(cfg)
        assert isinstance(client, DeepSeekChatClient)


# ---------------------------------------------------------------------------
# LLMError
# ---------------------------------------------------------------------------

class TestLLMError:
    def test_default_no_status(self):
        err = LLMError("测试错误")
        assert str(err) == "测试错误"
        assert err.status_code is None

    def test_with_status(self):
        err = LLMError("服务不可用", status_code=503)
        assert err.status_code == 503


# ---------------------------------------------------------------------------
# Fake AsyncClient factory (for patching tests)
# ---------------------------------------------------------------------------

class _FakeAsyncClientFactory:
    """A drop-in replacement for httpx.AsyncClient that returns a fake."""

    def __init__(self, post_handler):
        self._post_handler = post_handler

    def __call__(self, **kw):
        return _FakeAsyncClientInstance(self._post_handler)


class _FakeAsyncClientInstance:
    def __init__(self, post_handler):
        self._post_handler = post_handler

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        pass

    async def post(self, url, **kwargs):
        return await self._post_handler(url, **kwargs)
