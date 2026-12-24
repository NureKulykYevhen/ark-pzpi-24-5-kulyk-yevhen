"""Клієнт зовнішнього LLM-сервісу, сумісного з протоколом Chat Completions."""

import httpx

from app.config import get_settings


class LlmUnavailableError(Exception):
    """Сервіс не налаштовано, він не відповів або повернув помилку."""


def complete(instructions: str, prompt: str) -> str:
    """Надсилає запит і повертає текст відповіді."""
    settings = get_settings()
    if not (settings.llm_api_url and settings.llm_api_key and settings.llm_model):
        raise LlmUnavailableError("not configured")
    try:
        response = httpx.post(
            settings.llm_api_url,
            headers={"Authorization": f"Bearer {settings.llm_api_key}"},
            json={
                "model": settings.llm_model,
                "messages": [
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": prompt},
                ],
            },
            timeout=settings.llm_timeout_s,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
    except (httpx.HTTPError, ValueError, LookupError, TypeError) as error:
        raise LlmUnavailableError(type(error).__name__) from error
    if not isinstance(content, str) or not content.strip():
        raise LlmUnavailableError("empty response")
    return content.strip()
