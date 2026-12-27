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
image         : optional. A picture for the model to look at, as a file path
                ({{ $json.body.file_path }} from a webhook) or a data:image
                URL. Comma for several. Empty = a normal text chat, exactly
                as before. Needs a vision model (schwortz3v).
thinking      : model default | off | low | medium | high. Sent as
                reasoning_effort, which is what Ollama's chat-completions
                address listens to (it ignores "think"). off = the same as
                --think=false in the terminal: short answer, no rambling.
everything else : exactly as on the DeepSeek AI node.

THE IMAGE
=========
The picture goes INSIDE the request, as base64, in the OpenAI format:

    {"role": "user", "content": [
        {"type": "text", "text": "<your input>"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}]}

so the path only has to exist where this node runs (inside the runner that
is /data/uploads/...). Ollama never needs to see the file itself.
"""
import base64
import json
import mimetypes
import os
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
        {"key": "image", "label": "Image (optional)", "type": "text", "default": "",
         "desc": "A picture for the model to look at: a file path or a "
                 "data:image URL. Comma for several. Empty = normal text chat. "
                 "Needs a vision model, e.g. schwortz3v.",
         "example": "{{ $json.body.file_path }}"},
        {"key": "thinking", "label": "Thinking", "type": "select",
         "default": "model default",
         "options": ["model default", "off", "low", "medium", "high"],
         "desc": "off = short direct answer, like --think=false. "
                 "model default = whatever the model does on its own."},
        {"key": "force_json", "label": "Force JSON", "type": "bool", "default": False,
         "desc": "On: the server only lets the model write JSON (Ollama's "
                 "format json). He can't slip into tool-call text, so "
                 "Gemma's tool parser has nothing to choke on. Nothing is "
                 "added to the prompt."},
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

        raw_image = self.params.get("image", "")
        if not (isinstance(raw_image, str) and raw_image.strip()):
            # no image set: exactly the old behaviour
            self._images = []
            return super().run(items)

        # the parent builds the request for every item in one loop, so each
        # item goes through on its own, with ITS image ready for _call
        out = []
        for it in (items or [{"json": {}}]):
            src = it.get("json", {})
            j = dict(src) if isinstance(src, dict) else {}
            try:
                self._images = self._load_images(raw_image, j)
            except Exception as e:
                out.append({"json": {**j, "error": f"Local AI image: {e}"}})
                continue
            out.extend(super().run([{"json": j}]))
        self._images = []
        return out

    def _load_images(self, raw, j):
        """The image setting, resolved, as a list of data: URLs."""
        val = self.rexpr(raw, j)
        if val is None:
            return []
        parts = val if isinstance(val, list) else str(val).split(",")
        urls = []
        for p in parts:
            p = str(p).strip()
            if not p:
                continue
            if p.startswith("data:image"):
                urls.append(p)
                continue
            path = os.path.abspath(os.path.expanduser(os.path.expandvars(p)))
            if not os.path.isfile(path):
                raise RuntimeError(f"'{path}' does not exist")
            mime = mimetypes.guess_type(path)[0] or "image/png"
            if not mime.startswith("image/"):
                raise RuntimeError(f"'{path}' is not an image ({mime})")
            with open(path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("ascii")
            urls.append(f"data:{mime};base64,{b64}")
        return urls

    def _add_extras(self, body):
        """Image and thinking go onto the finished request here, so the
        prompt handling above stays the parent's, untouched."""
        body = dict(body)
        images = getattr(self, "_images", None) or []
        if images and body.get("messages"):
            msgs = [dict(m) for m in body["messages"]]
            # the user message is the last one the parent added
            for m in reversed(msgs):
                if m.get("role") == "user":
                    text = m.get("content") or ""
                    m["content"] = [{"type": "text", "text": text}] + [
                        {"type": "image_url", "image_url": {"url": u}}
                        for u in images]
                    break
            body["messages"] = msgs
        fj = self.params.get("force_json", False)
        if fj is True or str(fj).strip().lower() in ("true", "1", "yes", "on"):
            body["response_format"] = {"type": "json_object"}
        thinking = (self.params.get("thinking") or "model default").strip()
        if thinking == "off":
            body["reasoning_effort"] = "none"
        elif thinking in ("low", "medium", "high"):
            body["reasoning_effort"] = thinking
        return body

    def _call(self, api_key, body):
        try:
            timeout = float(self.params.get("timeout", 300) or 300)
        except (TypeError, ValueError):
            timeout = 300
        body = self._add_extras(body)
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
