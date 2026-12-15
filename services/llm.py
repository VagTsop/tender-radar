"""Model calls, with timing and cost. Knows nothing about HTTP or screening.

Deliberately smaller than a general wrapper: this project asks a model one
kind of question, so there is no streaming, no model catalogue and no
comparison endpoint here. What is left is the part that matters — a failed
call carries the status the router should return, and every call reports what
it cost.
"""
import time

# core.config loads .env, so importing it before litellm means the keys are in
# the environment by the time litellm looks for them.
from core.config import settings

import litellm

# LiteLLM prints its own banner and a "Give Feedback / Get Help" block to the
# console on every failed call. Useful once, noise in a run over ten cases, and
# it drowns the report that matters.
litellm.suppress_debug_info = True


class LLMError(Exception):
    """A failed model call, carrying the HTTP status the router should return."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _translate(exc: Exception, model: str) -> LLMError:
    """Map a LiteLLM exception onto a meaningful HTTP status."""
    if isinstance(exc, litellm.AuthenticationError):
        return LLMError(f"Missing or invalid API key for '{model}'.", 401)
    if isinstance(exc, litellm.RateLimitError):
        return LLMError("Rate limit exceeded. Please try again shortly.", 429)
    if isinstance(exc, litellm.APIConnectionError):
        return LLMError(f"Could not reach the provider for '{model}'.", 503)
    if isinstance(exc, litellm.BadRequestError):
        return LLMError(f"The provider rejected the request: {exc}", 400)
    return LLMError(f"Provider error: {exc}", 502)


def _price(response) -> float:
    try:
        return litellm.completion_cost(completion_response=response)
    except Exception:
        # Missing from the LiteLLM cost map, so it cannot be priced. A local
        # model lands here, and costs nothing anyway.
        return 0.0


def _options(
    temperature: float | None,
    max_tokens: int | None,
    response_format: dict | None,
) -> dict:
    """Only send optional parameters that were actually asked for.

    Sending a parameter a model does not accept is a 400, not a warning:
    claude-haiku-5-5 rejects any temperature other than its default, and not
    every provider knows response_format.
    """
    extra = {}
    if temperature is not None:
        extra["temperature"] = temperature
    if max_tokens is not None:
        extra["max_tokens"] = max_tokens
    if response_format is not None:
        extra["response_format"] = response_format
    return extra


async def call_model(
    messages: list[dict],
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    response_format: dict | None = None,
) -> dict:
    """Send a message list and return the reply with its metrics."""
    model = model or settings.default_model

    start = time.perf_counter()
    try:
        response = await litellm.acompletion(
            model=model,
            messages=messages,
            num_retries=2,
            **_options(temperature, max_tokens, response_format),
        )
    except Exception as exc:
        raise _translate(exc, model) from exc
    seconds = time.perf_counter() - start

    usage = response.usage
    # Anthropic reports the two cache figures separately from prompt_tokens, and
    # names them differently depending on the path the call took. Both are read
    # defensively: a provider that caches nothing simply reports zero, which is
    # the truth rather than a missing value.
    written = getattr(usage, "cache_creation_input_tokens", 0) or 0
    read = getattr(usage, "cache_read_input_tokens", 0) or 0
    if not read:
        details = getattr(usage, "prompt_tokens_details", None)
        read = getattr(details, "cached_tokens", 0) or 0
    return {
        "answer": response.choices[0].message.content,
        "model": model,
        "finish_reason": response.choices[0].finish_reason,
        "tokens_in": usage.prompt_tokens,
        "tokens_out": usage.completion_tokens,
        "cache_written": written,
        "cache_read": read,
        "cost_usd": round(_price(response), 8),
        "seconds": round(seconds, 2),
    }


def supports_caching(model: str) -> bool:
    """Whether this model is billed for cached tokens, and so can cache at all.

    Asked of the price list rather than a provider name: a model that publishes
    a cache read price is a model whose provider honours cache_control, and a
    local one publishes none. LiteLLM 1.113 has no supports_prompt_caching to
    ask instead.
    """
    try:
        info = litellm.get_model_info(model=model)
    except Exception:
        return False
    return bool(info.get("cache_read_input_token_cost"))


def supports_schema(model: str) -> bool:
    """Whether the provider will enforce a JSON Schema for this model."""
    try:
        return bool(litellm.supports_response_schema(model=model))
    except Exception:
        return False
