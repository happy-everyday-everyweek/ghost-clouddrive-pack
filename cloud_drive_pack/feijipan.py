from __future__ import annotations

import hashlib
import json
import secrets
import uuid as uuidlib
from typing import Any
from urllib.parse import quote, urlencode

from app.models.task import TaskError

from .aes import decryptEcb, encryptEcb
from .http import HttpTransport
from .links import ShareLink
from .quark_uc import ResolvedFile

# 移植自 wenxi lib/data/providers/feijipan.dart（AGPL-3.0）

FEIJIPAN_API = "https://api.feijipan.com"
FEIJIPAN_WEB = "https://www.feijipan.com"
FEIJIPAN_KEY = b"dingHao-disk-app"
FEIJIPAN_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
_DEV_MODEL = "chrome"
_DEV_VERSION = "125"


def _encrypt(value: str) -> str:
    return encryptEcb(value.encode(), FEIJIPAN_KEY).hex()


def _decryptDownloadUrl(value: str) -> str:
    if not value or len(value) % 32 or len(value) > 16384:
        raise TaskError("小飞机下载地址格式异常")
    try:
        raw = bytes.fromhex(value)
        return decryptEcb(raw, FEIJIPAN_KEY).decode("utf-8")
    except Exception as e:
        raise TaskError("小飞机下载地址无法解码，请重新获取") from e


def _url(path: str, deviceId: str, extra: dict | None = None) -> str:
    import time
    values = {
        "uuid": deviceId, "devType": 6, "devCode": deviceId,
        "devModel": _DEV_MODEL, "devVersion": _DEV_VERSION,
        "appVersion": "", "timestamp": _encrypt(str(int(time.time() * 1000))),
        **({"extra": 2} if path != "/ws/file/redirect" else {}),
        **(extra or {}),
    }
    return f"{FEIJIPAN_API}{path}?{urlencode(values)}"


def _headers() -> dict[str, str]:
    return {"User-Agent": FEIJIPAN_UA, "Origin": FEIJIPAN_WEB,
            "Referer": f"{FEIJIPAN_WEB}/", "Accept-Language": "zh-CN"}


def _checked(payload: Any, status: int) -> dict:
    if status == 401:
        raise TaskError("小飞机登录已过期，请重新登录")
    if not isinstance(payload, dict):
        raise TaskError("小飞机返回了无法识别的数据")
    if payload.get("code") == -2:
        raise TaskError("小飞机登录已过期，请重新登录")
    if payload.get("status") in (1, 2):
        raise TaskError("小飞机分享需要正确的提取码，请填写后重试")
    if payload.get("status") == -1:
        raise TaskError("小飞机分享已失效或暂不可用")
    return payload


async def resolveFeijipan(transport: HttpTransport, link: ShareLink,
                          cookie: str = "") -> tuple[str, list[ResolvedFile]]:
    deviceId = uuidlib.uuid4().hex
    listing = await transport.get(
        _url("/ws/recommend/list", deviceId,
             {"shareId": link.shareId, "code": link.passcode, "offset": 1,
              "limit": 60, "type": 0}),
        _headers())
    data = _checked(listing.json(), listing.status)
    rows = data.get("list")
    if not isinstance(rows, list):
        raise TaskError("小飞机分享列表格式异常")
    resolved: list[ResolvedFile] = []
    for row in rows:
        items = row.get("fileList") if isinstance(row, dict) and isinstance(
            row.get("fileList"), list) else [row]
        for item in items:
            if not isinstance(item, dict):
                continue
            if int(item.get("fileType") or 0) != 2:
                continue
            fileId = str(item.get("fileId") or item.get("id") or "")
            if not fileId:
                continue
            stamp = str(int(__import__("time").time() * 1000))
            received = await transport.get(
                _url("/ws/file/download", deviceId, {
                    "shareId": link.shareId, "code": link.passcode, "enable": 1,
                    "downloadId": _encrypt(f"{fileId}|"),
                    "auth": _encrypt(f"{fileId}|{stamp}"),
                }), _headers())
            payload = _checked(received.json(), received.status)
            url = _decryptDownloadUrl(str(payload.get("downloadUrl") or ""))
            resolved.append(ResolvedFile(
                name=str(item.get("fileName") or item.get("name") or "file"),
                url=url, size=int(item.get("fileSize") or item.get("size") or 0),
                headers=_headers()))
    return "小飞机分享", resolved