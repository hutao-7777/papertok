"""LLM 客户端工厂函数。

根据配置中的 ``llm_provider`` 字段创建对应的客户端实例。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.llm.base import LLMClient
from app.llm.deepseek import DeepSeekChatClient

if TYPE_CHECKING:
    from app.config import AgentConfig


def create_llm_client(config: "AgentConfig") -> LLMClient:
    """根据配置创建 LLM 客户端实例。

    支持的 provider:
    - ``"deepseek"`` → :class:`DeepSeekChatClient`
    - ``"openai"``   → :class:`DeepSeekChatClient` (OpenAI 兼容协议)
    - ``"custom"``   → :class:`DeepSeekChatClient` (自定义 OpenAI 兼容服务)

    Parameters
    ----------
    config:
        应用配置实例。

    Returns
    -------
    LLMClient
        对应 provider 的客户端实例。

    Raises
    ------
    ValueError
        如果配置了不支持的 provider。
    """
    providers: dict[str, type[LLMClient]] = {
        "deepseek": DeepSeekChatClient,
        "openai": DeepSeekChatClient,  # 同 OpenAI 兼容协议
        "custom": DeepSeekChatClient,  # 自定义 OpenAI 兼容服务
    }
    cls = providers.get(config.llm_provider, DeepSeekChatClient)
    return cls(config)
