"""LLM provider switch. Only free options: Groq's free tier, or Ollama running locally."""

from __future__ import annotations

from langchain_core.language_models.chat_models import BaseChatModel

from ..config import settings


class LLMNotConfigured(RuntimeError):
    pass


def describe() -> dict:
    if settings.llm_provider == "ollama":
        return {"provider": "ollama", "model": settings.ollama_model, "configured": True}
    return {"provider": "groq", "model": settings.groq_model, "configured": bool(settings.groq_api_key)}


def get_llm(temperature: float = 0.0) -> BaseChatModel:
    if settings.llm_provider == "ollama":
        from langchain_ollama import ChatOllama

        # reasoning=False turns off "thinking" output on models like qwen3: faster, cleaner tool calls.
        return ChatOllama(model=settings.ollama_model, base_url=settings.ollama_base_url,
                          temperature=temperature, reasoning=False)

    if not settings.groq_api_key:
        raise LLMNotConfigured(
            "No Groq API key. Create a free key at https://console.groq.com and set GROQ_API_KEY in .env, "
            "then restart the backend."
        )
    from langchain_groq import ChatGroq

    # max_retries covers the free tier's rate limits (429 with retry-after).
    return ChatGroq(model=settings.groq_model, api_key=settings.groq_api_key,
                    temperature=temperature, max_retries=5, timeout=90)
