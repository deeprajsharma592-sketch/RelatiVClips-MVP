"""OpenAI-compatible multimodal client with injectable transport."""
import engine_config
from editor.llm import LLMResponse, LLMError, _extract_text

class VisionClient:
    def __init__(self, config=None, *, max_retries=3, transport=None):
        self.config = config or engine_config.llm_config("judge")
        self.model = self.config.model
        self.max_retries = max_retries
        self.transport = transport

    def chat(self, messages, *, temperature=None, max_tokens=None, **kwargs):
        import requests
        config = self.config
        if not config.configured:
            raise LLMError("Vision endpoint is not configured")
        payload = dict(model=config.model, messages=list(messages),
                       temperature=config.temperature if temperature is None else temperature,
                       max_tokens=max_tokens or config.max_tokens,
                       response_format={"type": "json_object"},
                       reasoning_effort=engine_config.reasoning_effort(config.stage))
        post = self.transport or requests.post
        for attempt in range(max(2, self.max_retries)):
            response = post(config.endpoint, json=payload.copy(),
                            headers={"Authorization": f"Bearer {config.api_key}"}, timeout=config.timeout_s)
            if response.status_code == 400 and "reasoning_effort" in payload:
                payload.pop("reasoning_effort")
                continue
            if response.status_code == 429 or response.status_code >= 500:
                continue
            if response.status_code >= 400:
                raise LLMError(f"Vision endpoint HTTP {response.status_code}")
            body = response.json()
            usage = body.get("usage") or {}
            return LLMResponse(text=_extract_text(body), model=config.model,
                               prompt_tokens=usage.get("prompt_tokens", 0),
                               completion_tokens=usage.get("completion_tokens", 0), raw=body)
        raise LLMError("Vision endpoint exhausted retries")
