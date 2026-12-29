"""LLM 客户端抽象接口。

定义所有 LLM 实现必须遵循的协议，以及调用错误的异常类型。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import AsyncIterator


class LLMClient(ABC):
    """LLM 客户端抽象基类。

    所有 LLM 实现（DeepSeek、OpenAI、自定义服务等）遵循此接口。
    """

    @abstractmethod
    async def chat(
        self, messages: list[dict], temperature: float = 0.3
    ) -> str:
        """发送消息并返回完整响应文本。

        Parameters
        ----------
        messages:
            OpenAI 格式的消息列表，每个元素包含 ``role`` 和 ``content``。
        temperature:
            采样温度，0-2。默认 0.3 追求稳定输出。

        Returns
        -------
        str
            模型响应文本。

        Raises
        ------
        LLMError
            调用失败时抛出，包含友好的中文错误消息。
        """
        ...

    @abstractmethod
    async def chat_stream(
        self, messages: list[dict], temperature: float = 0.3
    ) -> AsyncIterator[str]:
        """流式返回响应文本片段。

        用法::

            async for chunk in client.chat_stream(messages):
                yield chunk

        Parameters
        ----------
        messages:
            OpenAI 格式的消息列表。
        temperature:
            采样温度，0-2。

        Yields
        ------
        str
            每次 yield 一个文本增量。

        Raises
        ------
        LLMError
            调用失败时抛出。
        """
        ...

    @property
    @abstractmethod
    def last_response_info(self) -> dict:
        """最近一次请求的元信息。

        Returns
        -------
        dict
            包含 ``status`` (int)、``elapsed_ms`` (int)、``model`` (str)、
            ``attempts`` (int) 等字段。
        """
        ...


class LLMError(Exception):
    """LLM 调用错误，包含可展示给用户的中文消息。"""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code
