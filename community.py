"""若道社区桥接：匿名读取公开评论，用若道账号登录后代发 / 回复 / 删除。

评论数据只有一份，存在若道；本模块只做转发。账号密码只在登录时使用一次，
换回令牌后立即丢弃；令牌保存在 data/community.json，不会出现在页面和日志里。
接口约定见 https://ruodao.com/open-source/docs 。
"""
from __future__ import annotations

import datetime
import html as html_lib
import json
import os
import re
import threading
import time
import urllib.parse

import requests

from config import CFG

DEFAULT_BASE = "https://ruodao.com"
DEFAULT_SLUG = "muse2api-1ee1536e"
ITEM_TITLE = "Muse2API"
CACHE_TTL = 60
PAGE_SIZE = 30
MAX_BODY = 1000
POST_INTERVAL = 3.0
TIMEOUT = 15
UA = "Muse2API-Desktop/1.0 (+https://github.com/ruodaoai/ruodaomuse2api)"
IMG_TAG = re.compile(r"<img\b[^>]*?\bsrc\s*=\s*(['\"])(.*?)\1", re.I | re.S)


class CommunityError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.message = message
        self.status = status


def _base() -> str:
    return (os.environ.get("MUSE2API_COMMUNITY_BASE") or DEFAULT_BASE).strip().rstrip("/") or DEFAULT_BASE


def _slug() -> str:
    return (os.environ.get("MUSE2API_COMMUNITY_SLUG") or DEFAULT_SLUG).strip() or DEFAULT_SLUG


def _timestamp(value) -> int:
    text = str(value or "").strip()
    if not text:
        return 0
    try:
        parsed = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return 0
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.timezone.utc)
    return int(parsed.timestamp())


def _clean_text(value, limit: int = 2000) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = html_lib.unescape(text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text[:limit].rstrip() + "…" if limit and len(text) > limit else text


def _compose_body(text: str) -> str:
    return "<p>%s</p>" % html_lib.escape(text).replace("\n", "<br>")


def _images(body: str) -> list[str]:
    out = []
    base_host = urllib.parse.urlparse(_base()).hostname or ""
    for _q, url in IMG_TAG.findall(str(body or ""))[:4]:
        url = (url or "").strip()
        if url.startswith("/"):
            url = _base() + url
        if not url.lower().startswith(("http://", "https://")):
            continue
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        if host == base_host or host.endswith(".ruodao.com") or "/uploads/" in url:
            out.append(url)
    return out


class CommunityClient:
    def __init__(self):
        self.lock = threading.Lock()
        self.path = os.path.join(CFG.data_dir, "community.json")
        self._cache = None
        self._cache_at = 0.0
        self._last_post = 0.0

    # -- 登录态 ---------------------------------------------------------
    def _auth(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_auth(self, data: dict):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data or {}, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def auth_status(self) -> dict:
        auth = self._auth()
        user = auth.get("user") if isinstance(auth.get("user"), dict) else {}
        return {
            "logged_in": bool(auth.get("token")),
            "user": {
                "name": str(user.get("name") or ""),
                "avatar": str(user.get("avatar") or ""),
                "email": str(user.get("email") or auth.get("email") or ""),
            } if user else None,
            "login_url": _base() + "/login",
        }

    def _token(self) -> str:
        token = str(self._auth().get("token") or "")
        if not token:
            raise CommunityError("请先用若道账号登录后再发言", status=401)
        return token

    def _request(self, method: str, path: str, *, token: str = "",
                 json_body=None, params=None) -> tuple[int, dict]:
        headers = {"Accept": "application/json", "User-Agent": UA}
        if token:
            headers["Authorization"] = "Bearer " + token
        try:
            resp = requests.request(method, _base() + path, headers=headers,
                                    json=json_body, params=params,
                                    timeout=TIMEOUT)
        except requests.RequestException as exc:
            raise CommunityError("暂时无法连接若道社区，请检查网络后重试") from exc
        try:
            data = resp.json()
        except ValueError:
            data = {}
        return resp.status_code, data if isinstance(data, dict) else {}

    # -- 登录 -----------------------------------------------------------
    def login(self, email: str, password: str) -> dict:
        email = str(email or "").strip()
        password = str(password or "")
        if not email or not password:
            raise CommunityError("请填写若道账号的邮箱和密码", status=400)
        if "@" not in email:
            raise CommunityError("若道账号用的是邮箱，请填写完整邮箱地址", status=400)
        status, obj = self._request("POST", "/api/auth/login",
                                    json_body={"email": email, "password": password})
        data = obj.get("data") if isinstance(obj.get("data"), dict) else {}
        token = str(data.get("token") or data.get("accessToken") or obj.get("token") or "")
        if status != 200 or not token:
            message = str(obj.get("message") or obj.get("errorCode") or "")
            if "invalid email or password" in message.lower():
                message = "邮箱或密码不对"
            elif status == 429:
                message = "尝试太频繁了，过一会儿再试"
            raise CommunityError("登录失败：%s" % (message or ("HTTP %s" % status)),
                                 status=401)
        self._save_auth({"token": token, "email": email, "obtained_at": int(time.time())})
        user = self._fetch_user()
        if user:
            auth = self._auth()
            auth["user"] = user
            self._save_auth(auth)
        self._forget_cache()
        return {"ok": True, "user": user, "auth": self.auth_status()}

    def _fetch_user(self):
        token = str(self._auth().get("token") or "")
        if not token:
            return None
        status, obj = self._request("GET", "/api/users/me", token=token)
        if status != 200:
            return None
        data = obj.get("data") if isinstance(obj.get("data"), dict) else {}
        if isinstance(data.get("user"), dict):
            data = data["user"]
        name = data.get("displayName") or data.get("nickname") or data.get("name") or data.get("username") or ""
        return {
            "id": str(data.get("id") or data.get("userId") or ""),
            "name": _clean_text(name, 40),
            "avatar": str(data.get("avatarUrl") or data.get("avatar") or ""),
            "email": str(data.get("email") or data.get("maskedEmail") or ""),
        }

    def logout(self) -> dict:
        self._save_auth({})
        self._forget_cache()
        return {"ok": True, "auth": self.auth_status()}

    # -- 读取 -----------------------------------------------------------
    def _forget_cache(self):
        with self.lock:
            self._cache = None
            self._cache_at = 0.0

    def _comments_url(self) -> str:
        return "%s/api/content-market/items/%s/comments" % (
            _base(), urllib.parse.quote(_slug()))

    def _fetch(self) -> dict:
        token = str(self._auth().get("token") or "")
        status, obj = self._request(
            "GET", "/api/content-market/items/%s/comments" % urllib.parse.quote(_slug()),
            token=token, params={"page": 1, "size": PAGE_SIZE})
        if status in (401, 403) and token:
            self._save_auth({})
            status, obj = self._request(
                "GET", "/api/content-market/items/%s/comments" % urllib.parse.quote(_slug()),
                params={"page": 1, "size": PAGE_SIZE})
        message = str(obj.get("message") or "")
        if status in (400, 404) and "not found" in message.lower():
            raise CommunityError("not_found", status=404)
        if status != 200 or not obj.get("success"):
            raise CommunityError("若道社区暂时不可用（HTTP %s）" % status)
        data = obj.get("data") if isinstance(obj.get("data"), dict) else {}
        items = data.get("items") if isinstance(data.get("items"), list) else []
        comments = [c for c in (self._comment(raw) for raw in items) if c]
        try:
            total = int(data.get("total"))
        except (TypeError, ValueError):
            total = len(comments)
        return {
            "available": True,
            "item": {
                "slug": _slug(),
                "title": ITEM_TITLE,
                "url": "%s/open-source/%s#comments" % (_base(), _slug()),
                "docs_url": _base() + "/open-source/docs",
                "publish_url": _base() + "/open-source/author",
            },
            "total": max(total, len(comments)),
            "comments": comments,
            "fetched_at": int(time.time()),
        }

    def _comment(self, raw, depth: int = 0):
        if not isinstance(raw, dict):
            return None
        replies = []
        if depth < 1 and isinstance(raw.get("replies"), list):
            for child in raw["replies"]:
                reply = self._comment(child, depth + 1)
                if reply:
                    replies.append(reply)
        return {
            "id": str(raw.get("id") or ""),
            "author": _clean_text(raw.get("userDisplayName"), 40) or "社区用户",
            "body": _clean_text(raw.get("body")),
            "images": _images(raw.get("body")),
            "created_at": _timestamp(raw.get("createdAt")),
            "reply_to": _clean_text(raw.get("replyToUserDisplayName"), 40),
            "owner": bool(raw.get("owner")),
            "replies": replies,
        }

    def snapshot(self, refresh: bool = False) -> dict:
        now = time.time()
        with self.lock:
            cached = self._cache
            fresh = cached is not None and now - self._cache_at < CACHE_TTL
        if cached is not None and fresh and not refresh:
            return self._decorate(dict(cached, cached=True, warning=""))
        try:
            payload = self._fetch()
        except CommunityError as exc:
            if exc.message == "not_found":
                item = {
                    "slug": _slug(), "title": ITEM_TITLE,
                    "url": "%s/open-source/%s#comments" % (_base(), _slug()),
                    "docs_url": _base() + "/open-source/docs",
                    "publish_url": _base() + "/open-source/author",
                }
                return self._decorate({
                    "available": False, "error": "not_found", "item": item,
                    "total": 0, "comments": [],
                    "warning": "Muse2API 还没有在若道社区收录，提交收录后即可在这里讨论",
                })
            with self.lock:
                cached = self._cache
            if cached is not None:
                return self._decorate(dict(cached, cached=True, stale=True,
                                           warning="暂时连不上若道社区，正在显示上次内容"))
            raise
        with self.lock:
            self._cache = payload
            self._cache_at = time.time()
        return self._decorate(dict(payload, cached=False, warning=""))

    def _decorate(self, payload: dict) -> dict:
        payload["auth"] = self.auth_status()
        return payload

    # -- 发言 -----------------------------------------------------------
    def post(self, body: str, parent_id: str = "") -> dict:
        text = _clean_text(body, MAX_BODY + 1)
        if not text:
            raise CommunityError("评论内容不能为空", status=400)
        if len(text) > MAX_BODY:
            raise CommunityError("评论最多 %d 字" % MAX_BODY, status=400)
        now = time.time()
        with self.lock:
            if now - self._last_post < POST_INTERVAL:
                raise CommunityError("发言太快了，稍等一下再发", status=429)
        token = self._token()
        payload = {"body": _compose_body(text)}
        parent_id = str(parent_id or "").strip()
        if parent_id:
            payload["parentCommentId"] = parent_id
        status, obj = self._request(
            "POST", "/api/content-market/items/%s/comments" % urllib.parse.quote(_slug()),
            token=token, json_body=payload)
        if status in (401, 403):
            self._save_auth({})
            raise CommunityError("若道登录已失效，请重新登录", status=401)
        if status != 200:
            raise CommunityError(str(obj.get("message") or ("发表失败（HTTP %s）" % status)),
                                 status=400 if status < 500 else 502)
        with self.lock:
            self._last_post = now
        self._forget_cache()
        return {"ok": True, "result": obj.get("data")}

    def delete(self, comment_id: str) -> dict:
        comment_id = str(comment_id or "").strip()
        if not comment_id:
            raise CommunityError("评论 ID 为空", status=400)
        status, obj = self._request(
            "DELETE", "/api/content-market/comments/%s" % urllib.parse.quote(comment_id),
            token=self._token())
        if status in (401, 403):
            self._save_auth({})
            raise CommunityError("若道登录已失效，请重新登录", status=401)
        if status not in (200, 204):
            raise CommunityError(str(obj.get("message") or ("删除失败（HTTP %s）" % status)),
                                 status=400 if status < 500 else 502)
        self._forget_cache()
        return {"ok": True}


if __name__ == "__main__":
    assert _compose_body("a\nb") == "<p>a<br>b</p>"
    assert _timestamp("2026-12-04T10:00:00Z") > 0
    assert _images('<img src="/uploads/a.png">' and '<p><img src="/uploads/a.png"></p>')
    assert _clean_text("<p>你好<br>世界</p>") == "你好 世界"
    print("community self-check ok")
