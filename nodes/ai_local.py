"""
Local AI node — the AI node, pointed at your own model instead of DeepSeek.

Same prompt handling as the DeepSeek AI node (system prompt, [field] lines,
structured output, output variables) because it IS that node: it reuses
ai_agent.py and only swaps where the request goes and which model it asks for.

Talks to anything that speaks the OpenAI chat-completions format:
Ollama, llama.cpp server, LM Studio, vLLM, speaches-style servers, ...

    POST <address>          e.g. http://host.containers.internal:11434/v1/chat/completions
    { "model": "schwortz", "messages": [...] }

SETTINGS
========
base_url      : full chat-completions address, or just the base ending in /v1
                (/chat/completions is added for you).
model         : the model name your server knows, e.g. schwortz.
credential /
api_key       : optional. Ollama ignores it; other servers may want one.
timeout       : seconds to wait. A local model on CPU can be slow.
everything else : exactly as on the DeepSeek AI node.
"""
import json
import urllib.request
import urllib.error

from ai_agent import AINode

DEFAULT_URL = "http://host.containers.internal:11434/v1/chat/completions"


class LocalAINode(AINode):
    TYPE = "ai.local"
    TITLE = "Local AI"
    CATEGORY = "ai"
    INPUTS = 1
    OUTPUTS = 1

    # the DeepSeek node's params, with the token and model dropdown swapped
    # for an address, a free model box and a timeout
    PARAMS = [
        {"key": "base_url", "label": "Address", "type": "text",
         "default": DEFAULT_URL,
         "desc": "Full chat-completions URL, or the base ending in /v1.",
         "example": "http://host.containers.internal:11434/v1"},
        {"key": "model", "label": "Model", "type": "text", "default": "schwortz",
         "desc": "Model name as your server knows it (ollama list)."},
        {"key": "credential", "label": "Credential (optional)", "type": "select",
         "default": "", "options_from": "credentials"},
        {"key": "api_key", "label": "or paste API key (optional)", "type": "text",
         "default": ""},
        {"key": "timeout", "label": "Timeout (seconds)", "type": "number", "default": 300},
    ] + [p for p in AINode.PARAMS
         if p["key"] not in ("credential", "api_key", "model")]

    def _resolve_key(self):
        # a local server needs no key, but the parent refuses to run without
        # one -- so hand it a placeholder when nothing is set
        return super()._resolve_key() or "local"

    def _url(self):
        url = (self.params.get("base_url") or DEFAULT_URL).strip().rstrip("/")
        if not url.endswith("/chat/completions"):
            url += "/chat/completions"
        return url

    def run(self, items):
        if not (self.params.get("model") or "").strip():
            self.params["model"] = "schwortz"
        return super().run(items)

    def _call(self, api_key, body):
        try:
            timeout = float(self.params.get("timeout", 300) or 300)
        except (TypeError, ValueError):
            timeout = 300
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            self._url(), data=data, method="POST",
            headers={
                "content-type": "application/json",
                "authorization": f"Bearer {api_key}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "ignore")
            raise RuntimeError(f"HTTP {e.code}: {detail[:300]}")
        except urllib.error.URLError as e:
            raise RuntimeError(f"can't reach {self._url()} ({e.reason})")
        tokens_used = (payload.get("usage") or {}).get("total_tokens", 0)
        choices = payload.get("choices", [])
        if choices:
            msg = choices[0].get("message", {})
            return (msg.get("content") or "").strip(), tokens_used
        return "", tokens_used
