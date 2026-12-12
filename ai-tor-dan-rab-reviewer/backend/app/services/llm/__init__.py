"""Klien LLM: satu antarmuka untuk model Tim A dan Tim B (keduanya lewat API kompatibel OpenAI)."""
from app.services.llm.client import LLMClient, LLMError, OpenAICompatibleClient, get_llm_client
from app.services.llm.parallel import merge_traces, parallel_map
from app.services.llm.retry import InvalidAnswer, ask

__all__ = ["InvalidAnswer", "LLMClient", "LLMError", "OpenAICompatibleClient", "ask", "get_llm_client", "merge_traces",
           "parallel_map"]
