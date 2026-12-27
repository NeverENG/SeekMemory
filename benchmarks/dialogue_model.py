"""A loopback-only ChatModel for the synthetic conversation suite."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import http.client
import json
from urllib.parse import urlsplit

from app.contracts import ChatRequest, ChatResponse


@dataclass(frozen=True, repr=False)
class LocalChat:
    base_url: str
    key: str
    model: str
    timeout: float = 60.0
    history: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        url = urlsplit(self.base_url)
        if (url.scheme != "http" or url.hostname not in {"127.0.0.1", "::1", "localhost"}
                or url.username is not None or url.query or url.fragment or not self.model.strip()):
            raise ValueError("Expected a local HTTP model endpoint and model name")

    async def complete(self, request: ChatRequest) -> ChatResponse:
        return await asyncio.to_thread(self._complete, request)

    def _complete(self, request: ChatRequest) -> ChatResponse:
        url = urlsplit(self.base_url)
        # No inherited proxy, redirects or external endpoint. Only synthetic turns.
        conn = http.client.HTTPConnection(url.hostname, url.port, timeout=self.timeout)
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        body = {
            "model": self.model, "temperature": request.temperature, "max_tokens": request.max_tokens,
            "messages": [{"role": "system", "content": request.system_prompt},
                         *({"role": role, "content": text} for question, answer in self.history
                           for role, text in (("user", question), ("assistant", answer))),
                         {"role": "user", "content": request.prompt}],
        }
        try:
            conn.request("POST", url.path.rstrip("/") + "/chat/completions", json.dumps(body), headers)
            result = conn.getresponse()
            if result.status != 200:
                raise RuntimeError("model endpoint unavailable")
            choice = json.loads(result.read(1_000_000))["choices"][0]
            output = choice["message"]["content"]
            if not isinstance(output, str) or not output.strip() or choice.get("finish_reason") == "length":
                raise ValueError("no complete answer")
            return ChatResponse(output.strip(), model=self.model)
        finally:
            conn.close()
