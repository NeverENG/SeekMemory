"""Run the benchmark model at the production provider boundary; never log payloads.

通过生产提供方边界运行评测模型，不记录请求和响应正文。
"""
from __future__ import annotations

import asyncio
from decimal import Decimal, InvalidOperation
import json
import os
from types import SimpleNamespace
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.contracts import ChatRequest, ChatResponse

MODEL = "deepseek-flash"
MODEL_VERSION = "DeepSeek-V4.1-Flash-1017"
TEMPERATURE = 0.2
EXTRACTION_TOKENS = 6_144
API = "https://api.deepseek.com"


class RunInterrupted(RuntimeError):
    """Report a run-level external limit without treating the affected probes as wrong.

    报告运行级外部限制，不把受影响的题目当作答错。
    """


class DeepSeek:
    """Adapt one explicit DeepSeek model to both production model ports / 将同一 DeepSeek 模型接到两种生产模型入口。"""

    def __init__(self, limit: int, balance_reserve: Decimal | None = None) -> None:
        self._key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
        self.limit = limit
        self.balance_reserve = balance_reserve
        self.calls = self.input = self.cached = self.output = 0
        self.failures = self.consecutive_failures = 0
        self.stop = "" if self._key else "missing_deepseek_api_key"

    def meta(self):
        """Supply the host provider identity expected by ProviderChatModel / 提供宿主转接所需的模型标识。"""
        return SimpleNamespace(id="deepseek", model=MODEL)

    async def text_chat(self, *, system_prompt: str, prompt: str, **_):
        """Return the completion and usage to production ingestion / 向生产抽取返回生成正文和用量。"""
        response = await self.complete(ChatRequest("", system_prompt, prompt, max_tokens=EXTRACTION_TOKENS))
        return SimpleNamespace(completion_text=response.text, id=response.response_id,
                               usage=SimpleNamespace(input=response.usage_in, input_cached=response.usage_cached,
                                                     output=response.usage_out))

    async def complete(self, request: ChatRequest) -> ChatResponse:
        """Respect the global request cap and preserve provider failures as diagnostics.

        遵守全局请求数上限，保留提供方失败诊断。
        """
        self.check()
        if self.calls >= self.limit:
            self.stop = "model_call_limit"
            self.check()
        self.calls += 1
        try:
            raw = await asyncio.to_thread(self._request, request)
            usage = raw.get("usage") or {}
            usage_in, usage_cached, usage_out = (int(usage.get(name, 0) or 0) for name in
                                                 ("prompt_tokens", "prompt_cache_hit_tokens", "completion_tokens"))
            self.input += usage_in
            self.cached += usage_cached
            self.output += usage_out
            choice = raw["choices"][0]
            text = choice["message"]["content"]
            if not isinstance(text, str) or not text.strip() or choice.get("finish_reason") in {"length", "content_filter"}:
                raise ValueError("incomplete_model_output")
        except HTTPError as exc:
            self._failed(f"provider_http_{exc.code}", permanent=exc.code in {400, 401, 402, 403, 404, 422})
            raise RuntimeError(f"provider_http_{exc.code}") from None
        except (TimeoutError, URLError, ValueError, KeyError, IndexError, TypeError) as exc:
            self._failed(type(exc).__name__)
            raise RuntimeError("provider_response_unavailable") from None
        self.consecutive_failures = 0
        return ChatResponse(text, MODEL, "deepseek", usage_in, usage_cached, usage_out, str(raw.get("id", "")))

    async def check_credit(self) -> None:
        """Stop before the next set of days if the account reaches its reserved balance.

        账户触及预留余额时，在下一批模拟日开始前停止。
        """
        if self.balance_reserve is None:
            return
        self.check()
        try:
            response = await asyncio.to_thread(self._get_balance)
            cny = next(row for row in response["balance_infos"] if row["currency"] == "CNY")
            available = Decimal(cny["total_balance"])
            if not available.is_finite():
                raise ValueError("invalid_balance")
        except (OSError, KeyError, TypeError, ValueError, InvalidOperation, StopIteration):
            # Do not guess remaining funds or hide provider response content in an error.
            # 不猜测余额，也不把提供方正文留在错误中。
            self.stop = "provider_balance_unavailable"
        else:
            if response.get("is_available") is not True or available <= self.balance_reserve:
                self.stop = "provider_balance_reserve"
        self.check()

    def _get_balance(self) -> dict:
        request = Request(API + "/user/balance", headers={"Authorization": "Bearer " + self._key})
        with urlopen(request, timeout=12) as response:
            return json.load(response)

    def check(self) -> None:
        """Raise the recorded safe stop reason, including failures swallowed by production.

        抛出安全的停止原因，包括被生产流程捕获的外部故障。
        """
        if self.stop:
            raise RunInterrupted(self.stop)

    def _failed(self, reason: str, *, permanent: bool = False) -> None:
        self.failures += 1
        self.consecutive_failures += 1
        if permanent or self.consecutive_failures >= 3:
            self.stop = reason

    def _request(self, request: ChatRequest) -> dict:
        body = {"model": MODEL, "temperature": TEMPERATURE, "max_tokens": request.max_tokens,
                "thinking": {"type": "disabled"}, "stream": False,
                "messages": [{"role": "system", "content": request.system_prompt},
                             {"role": "user", "content": request.prompt}]}
        if request.json_mode:
            body["response_format"] = {"type": "json_object"}
        http = Request(API + "/chat/completions", data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                       headers={"Authorization": "Bearer " + self._key, "Content-Type": "application/json"})
        with urlopen(http, timeout=50) as response:
            return json.load(response)

    def restore_usage(self, previous: dict) -> None:
        """Continue the model-call ceiling at a verified checkpoint / 从已核对的检查点继续执行模型调用上限。"""
        self.calls = previous["calls"]
        self.input = previous["input_tokens"]
        self.cached = previous["cache_hit_tokens"]
        self.output = previous["output_tokens"]
        self.failures = previous["provider_failures"]

    def stats(self) -> dict:
        """Return model parameters and count-only usage, outside the score / 返回模型参数及仅含计数的用量，不参与评分。"""
        return {"model": MODEL, "model_version": MODEL_VERSION, "temperature": TEMPERATURE,
                "thinking": "disabled", "extraction_max_tokens": EXTRACTION_TOKENS, "call_limit": self.limit,
                "balance_reserve_cny": None if self.balance_reserve is None else str(self.balance_reserve),
                "calls": self.calls, "input_tokens": self.input, "cache_hit_tokens": self.cached,
                "output_tokens": self.output, "provider_failures": self.failures}
