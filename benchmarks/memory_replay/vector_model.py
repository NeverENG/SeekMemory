"""Call the local Ollama embedding API for the benchmark only.

仅为评测访问本地 Ollama 向量接口。
"""
from __future__ import annotations

import hashlib
import json
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

MODEL = "qwen3-embedding:0.6b"
DIMENSIONS = 1024
BATCH_SIZE = 128
QUERY_PREFIX = "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery: "


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = build_opener(ProxyHandler({}), _NoRedirect())


def _request(route: str, payload: dict | None = None) -> dict:
    body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = Request("http://127.0.0.1:11434" + route, data=body,
                      headers={"Content-Type": "application/json; charset=utf-8"})
    for attempt in range(3):
        try:
            with _OPENER.open(request, timeout=60) as response:
                return json.load(response)
        except (URLError, TimeoutError) as exc:
            if isinstance(exc, HTTPError) and exc.code not in {408, 429, 500, 502, 503, 504}:
                raise
            if attempt == 2:
                raise
            sleep(attempt + 1)
    raise AssertionError("unreachable")


class OllamaEmbeddings:
    """Read local model identity and embed plain documents or prompted queries.

    读取本地模型标识，为原话或附加检索指令的问句生成向量。
    """

    def identity(self) -> dict:
        """Identify the installed weights and embedding settings / 标记已安装权重及编码设置。"""
        model = next((row for row in _request("/api/tags")["models"] if row["name"] == MODEL), None)
        if model is None:
            raise ValueError(f"Missing local Ollama model; run 'ollama pull {MODEL}'")
        return {"model": MODEL, "digest": model["digest"], "quantization": model["details"]["quantization_level"],
                "ollama": _request("/api/version")["version"], "dimensions": DIMENSIONS, "batch": BATCH_SIZE,
                "query_prefix_sha256": hashlib.sha256(QUERY_PREFIX.encode("utf-8")).hexdigest()}

    def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        """Encode a bounded batch without truncation / 对限量批次编码，不截断文本。"""
        inputs = [QUERY_PREFIX + text for text in texts] if query else texts
        return _request("/api/embed", {"model": MODEL, "input": inputs, "truncate": False,
                                       "keep_alive": "20m"})["embeddings"]
