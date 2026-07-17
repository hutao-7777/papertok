"""PaperAgent LLM 抽象层。

提供统一的 LLM 客户端接口和多种实现。
"""

from app.llm.base import LLMClient, LLMError
from app.llm.deepseek import DeepSeekChatClient
from app.llm.factory import create_llm_client

__all__ = [
    "LLMClient",
    "LLMError",
    "DeepSeekChatClient",
    "create_llm_client",
]
