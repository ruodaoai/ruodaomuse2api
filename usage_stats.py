"""本机 API 用量统计：请求数、估算 token、最近调用。

只记录 /v1/* 的调用；数据写在 data/usage.json，不上传任何地方。
Muse 网页端不返回真实 token，这里的 token 是按字符粗估，仅供趋势参考。
"""
from __future__ import annotations

import json
import os
import re
import threading
import time

_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff]")
_MAX_RECENT = 200
_MAX_DAYS = 60
_MAX_BODY = 300_000  # 单个响应最多分析 300KB，避免流式响应吃内存


def estimate_tokens(text: str | None) -> int:
    if not text:
        return 0
    cjk = len(_CJK.findall(text))
    return cjk + -(-(len(text) - cjk) // 4)


def _content_text(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                parts.append(_content_text(item.get("text") or item.get("content")))
        return " ".join(p for p in parts if p)
    return ""


def prompt_text(payload) -> str:
    if not isinstance(payload, dict):
        return ""
    parts = []
    messages = payload.get("messages")
    if isinstance(messages, list):
        for msg in messages:
            if isinstance(msg, dict):
                parts.append(_content_text(msg.get("content")))
    for key in ("prompt", "input", "instructions", "system"):
        value = payload.get(key)
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, list):
            parts.append(_content_text(value))
    return "\n".join(p for p in parts if p)


def _walk_content(node, out, depth=0):
    if depth > 6:
        return
    if isinstance(node, list):
        for item in node:
            _walk_content(item, out, depth + 1)
    elif isinstance(node, dict):
        for key in ("content", "text", "output_text", "delta", "message",
                    "choices", "output", "data", "result"):
            if key in node:
                _walk_content(node[key], out, depth + 1)


def completion_text(raw: bytes) -> str:
    text = raw.decode("utf-8", "ignore")[:_MAX_BODY]
    if not text:
        return ""
    out = []
    stripped = text.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            _walk_content(json.loads(stripped), out)
            return "\n".join(p for p in out if p)
        except ValueError:
            return text
    for line in text.splitlines():
        if not line.startswith("data:"):
            continue
        chunk = line[5:].strip()
        if not chunk or chunk == "[DONE]":
            continue
        try:
            _walk_content(json.loads(chunk), out)
        except ValueError:
            out.append(chunk)
    return "\n".join(p for p in out if p) or text


class UsageStats:
    def __init__(self, path: str):
        self.path = path
        self.lock = threading.Lock()
        self.total = {"requests": 0, "errors": 0, "prompt_tokens": 0,
                      "completion_tokens": 0, "tokens": 0, "kinds": {}}
        self.days: dict[str, dict] = {}
        self.hours: dict[str, dict] = {}
        self.recent: list[dict] = []
        self._load()

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        if isinstance(data.get("total"), dict):
            self.total.update(data["total"])
        if isinstance(data.get("days"), dict):
            self.days = data["days"]
        if isinstance(data.get("hours"), dict):
            self.hours = data["hours"]
        if isinstance(data.get("recent"), list):
            self.recent = data["recent"][:_MAX_RECENT]

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"total": self.total, "days": self.days,
                           "hours": self.hours, "recent": self.recent},
                          f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def record(self, *, kind: str, model: str, status: int, ms: int,
               prompt_tokens: int, completion_tokens: int):
        now = int(time.time())
        day = time.strftime("%Y-%m-%d", time.localtime(now))
        hour = time.strftime("%Y-%m-%dT%H", time.localtime(now))
        tokens = prompt_tokens + completion_tokens
        with self.lock:
            for bucket in (self.total,
                           self.days.setdefault(day, self._empty()),
                           self.hours.setdefault(hour, self._empty())):
                bucket["requests"] += 1
                if status >= 400:
                    bucket["errors"] += 1
                bucket["prompt_tokens"] += prompt_tokens
                bucket["completion_tokens"] += completion_tokens
                bucket["tokens"] += tokens
            kinds = self.total.setdefault("kinds", {})
            item = kinds.setdefault(kind, {"requests": 0, "tokens": 0})
            item["requests"] += 1
            item["tokens"] += tokens
            self.recent.insert(0, {
                "ts": now, "kind": kind, "model": model, "status": status,
                "ms": ms, "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens, "tokens": tokens,
            })
            del self.recent[_MAX_RECENT:]
            for store in (self.days, self.hours):
                while len(store) > _MAX_DAYS * 24:
                    del store[min(store)]
            self._save()

    @staticmethod
    def _empty() -> dict:
        return {"requests": 0, "errors": 0, "prompt_tokens": 0,
                "completion_tokens": 0, "tokens": 0}

    def snapshot(self, days: int = 7) -> dict:
        days = max(1, min(int(days or 7), 30))
        with self.lock:
            now = time.time()
            day_list = []
            for offset in range(days - 1, -1, -1):
                ts = now - offset * 86400
                key = time.strftime("%Y-%m-%d", time.localtime(ts))
                item = self.days.get(key) or self._empty()
                day_list.append({"date": key, **item})
            cutoff = time.strftime("%Y-%m-%dT%H", time.localtime(now - 86400))
            last24 = self._empty()
            for key, item in self.hours.items():
                if key >= cutoff:
                    for field in last24:
                        last24[field] += item.get(field, 0)
            return {
                "total": dict(self.total),
                "last24h": last24,
                "days": day_list,
                "recent": list(self.recent[:100]),
            }


class UsageMiddleware:
    """纯 ASGI 中间件：只统计 /v1/*，请求体原样回放给下游。"""

    def __init__(self, app, stats: UsageStats):
        self.app = app
        self.stats = stats

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "") if scope.get("type") == "http" else ""
        if not path.startswith("/v1/") or scope.get("method") == "OPTIONS":
            await self.app(scope, receive, send)
            return

        body = bytearray()

        async def recv():
            msg = await receive()
            if msg.get("type") == "http.request":
                body.extend(msg.get("body") or b"")
            return msg

        status = {"code": 0}
        out = bytearray()

        async def snd(msg):
            if msg.get("type") == "http.response.start":
                status["code"] = int(msg.get("status") or 0)
            elif msg.get("type") == "http.response.body":
                if len(out) < _MAX_BODY:
                    out.extend((msg.get("body") or b"")[:_MAX_BODY - len(out)])
            await send(msg)

        started = time.perf_counter()
        try:
            await self.app(scope, recv, snd)
        finally:
            kind = self._kind(path)
            model = ""
            prompt = ""
            try:
                payload = json.loads(body.decode("utf-8")) if body else None
                if isinstance(payload, dict):
                    model = str(payload.get("model") or "")
                    prompt = prompt_text(payload)
            except (ValueError, UnicodeDecodeError):
                pass
            self.stats.record(
                kind=kind, model=model[:80], status=status["code"] or 0,
                ms=int((time.perf_counter() - started) * 1000),
                prompt_tokens=estimate_tokens(prompt),
                completion_tokens=estimate_tokens(completion_text(bytes(out))),
            )

    @staticmethod
    def _kind(path: str) -> str:
        if "/chat/completions" in path:
            return "chat"
        if "/responses" in path:
            return "responses"
        if "/images" in path:
            return "image"
        if "/videos" in path:
            return "video"
        if "/models" in path:
            return "models"
        return "other"


if __name__ == "__main__":
    import tempfile
    d = tempfile.mkdtemp()
    s = UsageStats(os.path.join(d, "usage.json"))
    s.record(kind="chat", model="muse-1", status=200, ms=12,
             prompt_tokens=10, completion_tokens=5)
    s.record(kind="image", model="muse-img", status=500, ms=99,
             prompt_tokens=7, completion_tokens=0)
    snap = UsageStats(os.path.join(d, "usage.json")).snapshot(2)
    assert snap["total"]["requests"] == 2 and snap["total"]["errors"] == 1
    assert snap["last24h"]["tokens"] == 22
    assert snap["total"]["tokens"] == 22
    assert [d_["requests"] for d_ in snap["days"]] == [0, 2]
    assert prompt_text({"messages": [{"content": "你好"}]}) == "你好"
    assert estimate_tokens("abcd") == 1
    print("usage_stats self-check ok")
