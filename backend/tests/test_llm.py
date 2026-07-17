"""Tests for the LLM abstraction layer.

Covers:
- DeepSeekChatClient chat + chat_stream
- Retry behaviour on 429/5xx
- Timeout → LLMError
- factory.create_llm_client
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.config import AgentConfig
from app.llm.base import LLMError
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


def _ok_response_body(content: str = "你好！我是 DeepSeek 助手。") -> bytes:
    return json.dumps({
        "choices": [{"message": {"role": "assistant", "content": content}}],
        "model": "deepseek-chat",
    }).encode()


def _error_response_body(message: str = "内部错误") -> bytes:
    return json.dumps({"error": {"message": message}}).encode()


def _fake_resp(status: int, body: bytes) -> httpx.Response:
    """Create a fake httpx.Response."""
    resp = httpx.Response(status, content=body, request=MagicMock())
    return resp


# ---------------------------------------------------------------------------
# Async mock helpers
# ---------------------------------------------------------------------------

class _FakeClient:
    """Simulates httpx.AsyncClient for chat() (non-stream)."""

    def __init__(self, post_fn):
        self._post_fn = post_fn

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        pass

    async def post(self, url, **kwargs):
        return await self._post_fn(url, **kwargs)


class _FakeStreamResponse:
    """Simulates an httpx stream response."""

    def __init__(self, status: int, lines: list[str] | None = None, body: bytes = b""):
        self.status_code = status
        self._lines = lines or []
        self._body = body

    async def aread(self) -> bytes:
        return self._body

    async def aiter_lines(self):
        for line in self._lines:
            yield line


class _FakeStreamClient:
    """Simulates httpx.AsyncClient for chat_stream().

    NOTE: httpx.AsyncClient.stream() is a **synchronous** method that returns
    an async context manager — it is NOT an ``async def`` itself.
    """

    def __init__(self, stream_factory):
        self._stream_factory = stream_factory

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        pass

    def stream(self, method, url, **kwargs):
        """Sync method — returns an async context manager."""
        _factory = self._stream_factory

        class _CtxMgr:
            async def __aenter__(self2):
                self2._resp = _factory(method, url, **kwargs)
                # _factory may be sync or async; handle both
                if hasattr(self2._resp, "__await__"):
                    self2._resp = await self2._resp
                return self2._resp

            async def __aexit__(self2, *a):
                pass

        return _CtxMgr()


# ---------------------------------------------------------------------------
# Tests: chat success
# ---------------------------------------------------------------------------

class TestChatSuccess:
    async def test_chat_returns_content(self):
        """chat() returns choices[0].message.content and updates metadata."""
        cfg = _make_config()

        async def _post(url, **kwargs):
            return _fake_resp(200, _ok_response_body("你好！我是 DeepSeek 助手。"))

        with patch("app.llm.deepseek.httpx.AsyncClient", new=lambda **kw: _FakeClient(_post)):
            client = DeepSeekChatClient(cfg)
            result = await client.chat(_messages())

        assert result == "你好！我是 DeepSeek 助手。"
        assert client.last_response_info["status"] == 200
        assert client.last_response_info["model"] == "deepseek-chat"
        assert client.last_response_info["attempts"] == 1
        assert isinstance(client.last_response_info["elapsed_ms"], int)

    async def test_chat_with_custom_temperature(self):
        """Temperature should be passed in the request body."""
        cfg = _make_config()

        captured_body = {}

        async def _post(url, **kwargs):
            captured_body["body"] = kwargs.get("json", {})
            return _fake_resp(200, _ok_response_body())

        with patch("app.llm.deepseek.httpx.AsyncClient", new=lambda **kw: _FakeClient(_post)):
            client = DeepSeekChatClient(cfg)
            await client.chat(_messages(), temperature=0.7)
            assert captured_body["body"]["temperature"] == 0.7
            assert captured_body["body"]["stream"] is False


# ---------------------------------------------------------------------------
# Tests: retry
# ---------------------------------------------------------------------------

class TestRetryBehavior:
    RETRYABLE = [429, 500, 502, 503, 504]

    @pytest.mark.parametrize("status", RETRYABLE)
    async def test_retry_on_status_then_success(self, status):
        """First call fails with retryable status, retry succeeds."""
        cfg = _make_config(llm_max_retries=3)
        call_count = [0]

        async def _post(url, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                return _fake_resp(status, _error_response_body("暂时不可用"))
            return _fake_resp(200, _ok_response_body("重试后成功"))

        with patch("app.llm.deepseek.httpx.AsyncClient", new=lambda **kw: _FakeClient(_post)):
            client = DeepSeekChatClient(cfg)
            result = await client.chat(_messages())

        assert result == "重试后成功"
        assert call_count[0] == 2
        assert client.last_response_info["attempts"] == 2
        assert client.last_response_info["status"] == 200

    async def test_all_retries_exhausted(self):
        """When all attempts fail, LLMError is raised with status_code."""
        cfg = _make_config(llm_max_retries=2)
        call_count = [0]

        async def _post(url, **kwargs):
            call_count[0] += 1
            return _fake_resp(500, _error_response_body("持续错误"))

        with patch("app.llm.deepseek.httpx.AsyncClient", new=lambda **kw: _FakeClient(_post)):
            client = DeepSeekChatClient(cfg)
            with pytest.raises(LLMError) as exc_info:
                await client.chat(_messages())

        assert exc_info.value.status_code == 500
        assert call_count[0] == 2  # max_retries attempts

    async def test_non_retryable_status_raises_immediately(self):
        """400 should raise immediately without retries."""
        cfg = _make_config(llm_max_retries=3)
        call_count = [0]

        async def _post(url, **kwargs):
            call_count[0] += 1
            return _fake_resp(400, _error_response_body("请求参数错误"))

        with patch("app.llm.deepseek.httpx.AsyncClient", new=lambda **kw: _FakeClient(_post)):
            client = DeepSeekChatClient(cfg)
            with pytest.raises(LLMError) as exc_info:
                await client.chat(_messages())

        assert exc_info.value.status_code == 400
        assert call_count[0] == 1  # no retry


# ---------------------------------------------------------------------------
# Tests: timeout
# ---------------------------------------------------------------------------

class TestTimeout:
    async def test_timeout_raises_llm_error_with_chinese_msg(self):
        """httpx.TimeoutException => LLMError with Chinese message."""
        cfg = _make_config(llm_timeout_seconds=1, llm_max_retries=1)

        async def _post(url, **kwargs):
            raise httpx.TimeoutException("Read timed out")

        with patch("app.llm.deepseek.httpx.AsyncClient", new=lambda **kw: _FakeClient(_post)):
            client = DeepSeekChatClient(cfg)
            with pytest.raises(LLMError) as exc_info:
                await client.chat(_messages())

        assert "超时" in str(exc_info.value)

    async def test_http_error_raises_llm_error(self):
        """httpx.HTTPError => LLMError."""
        cfg = _make_config(llm_max_retries=1)

        async def _post(url, **kwargs):
            raise httpx.ConnectError("Connection refused")

        with patch("app.llm.deepseek.httpx.AsyncClient", new=lambda **kw: _FakeClient(_post)):
            client = DeepSeekChatClient(cfg)
            with pytest.raises(LLMError) as exc_info:
                await client.chat(_messages())

        assert "网络请求失败" in str(exc_info.value)


# ---------------------------------------------------------------------------
# Tests: chat_stream
# ---------------------------------------------------------------------------

class TestChatStream:
    async def test_chat_stream_yields_sse_chunks(self):
        """Streaming should yield each delta.content from SSE chunks."""
        cfg = _make_config()

        lines = [
            'data: {"choices":[{"delta":{"content":"你好"}}]}',
            '',
            'data: {"choices":[{"delta":{"content":"！"}}]}',
            '',
            'data: [DONE]',
            '',
        ]

        async def _stream_factory(method, url, **kwargs):
            return _FakeStreamResponse(200, lines)

        with patch("app.llm.deepseek.httpx.AsyncClient",
                   new=lambda **kw: _FakeStreamClient(_stream_factory)):
            client = DeepSeekChatClient(cfg)
            results = []
            async for text in client.chat_stream(_messages()):
                results.append(text)

        assert results == ["你好", "！"]
        assert client.last_response_info["status"] == 200

    async def test_chat_stream_empty_delta(self):
        """SSE chunks with empty delta.content should be skipped."""
        cfg = _make_config()

        lines = [
            'data: {"choices":[{"delta":{"role":"assistant"}}]}',
            '',
            'data: {"choices":[{"delta":{"content":"结果"}}]}',
            '',
            'data: [DONE]',
            '',
        ]

        async def _stream_factory(method, url, **kwargs):
            return _FakeStreamResponse(200, lines)

        with patch("app.llm.deepseek.httpx.AsyncClient",
                   new=lambda **kw: _FakeStreamClient(_stream_factory)):
            client = DeepSeekChatClient(cfg)
            results = []
            async for text in client.chat_stream(_messages()):
                results.append(text)

        assert results == ["结果"]

    async def test_chat_stream_retry_on_error(self):
        """Stream should retry on retryable status codes."""
        cfg = _make_config(llm_max_retries=2)
        call_count = [0]

        async def _stream_factory(method, url, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                return _FakeStreamResponse(503)
            return _FakeStreamResponse(200, [
                'data: {"choices":[{"delta":{"content":"ok"}}]}',
                '',
                'data: [DONE]',
                '',
            ])

        with patch("app.llm.deepseek.httpx.AsyncClient",
                   new=lambda **kw: _FakeStreamClient(_stream_factory)):
            client = DeepSeekChatClient(cfg)
            results = []
            async for text in client.chat_stream(_messages()):
                results.append(text)

        assert results == ["ok"]
        assert call_count[0] == 2

    async def test_chat_stream_error_status_raises(self):
        """Non-retryable stream error raises LLMError."""
        cfg = _make_config(llm_max_retries=1)

        async def _stream_factory(method, url, **kwargs):
            return _FakeStreamResponse(401, body=b'{"error":"unauthorized"}')

        with patch("app.llm.deepseek.httpx.AsyncClient",
                   new=lambda **kw: _FakeStreamClient(_stream_factory)):
            client = DeepSeekChatClient(cfg)
            with pytest.raises(LLMError) as exc_info:
                async for _ in client.chat_stream(_messages()):
                    pass
            assert exc_info.value.status_code == 401

    async def test_chat_stream_timeout(self):
        """Stream timeout raises LLMError."""
        cfg = _make_config(llm_max_retries=1)

        class _TimeoutStreamClient:
            async def __aenter__(self):
                return self
            async def __aexit__(self, *a):
                pass
            def stream(self, method, url, **kwargs):
                # httpx.AsyncClient.stream is a sync method that returns
                # an async context manager.  Raising here simulates
                # httpx.HTTPError before the context manager is entered.
                raise httpx.TimeoutException("timed out")

        with patch("app.llm.deepseek.httpx.AsyncClient",
                   new=lambda **kw: _TimeoutStreamClient()):
            client = DeepSeekChatClient(cfg)
            with pytest.raises(LLMError) as exc_info:
                async for _ in client.chat_stream(_messages()):
                    pass
            assert "超时" in str(exc_info.value)


# ---------------------------------------------------------------------------
# Tests: factory
# ---------------------------------------------------------------------------

class TestFactory:
    def test_create_deepseek_client(self):
        cfg = _make_config(llm_provider="deepseek")
        client = create_llm_client(cfg)
        assert isinstance(client, DeepSeekChatClient)

    def test_create_openai_client(self):
        cfg = _make_config(llm_provider="openai")
        client = create_llm_client(cfg)
        assert isinstance(client, DeepSeekChatClient)

    def test_create_custom_client(self):
        cfg = _make_config(llm_provider="custom")
        client = create_llm_client(cfg)
        assert isinstance(client, DeepSeekChatClient)

    def test_unknown_provider_falls_back(self):
        """Unknown provider defaults to DeepSeekChatClient."""
        cfg = _make_config(llm_provider="nonexistent-provider")
        client = create_llm_client(cfg)
        assert isinstance(client, DeepSeekChatClient)


# ---------------------------------------------------------------------------
# Tests: LLMError
# ---------------------------------------------------------------------------

class TestLLMError:
    def test_default_no_status(self):
        err = LLMError("测试错误")
        assert str(err) == "测试错误"
        assert err.status_code is None

    def test_with_status(self):
        err = LLMError("服务不可用", status_code=503)
        assert err.status_code == 503
