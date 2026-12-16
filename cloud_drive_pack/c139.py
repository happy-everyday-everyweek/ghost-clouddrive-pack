from __future__ import annotations

import base64
import gzip
import hashlib
import json
import secrets
from datetime import datetime
from typing import Any
from urllib.parse import quote

from app.models.task import TaskError

from .aes import decryptCbc, encryptCbc
from .http import HttpTransport
from .links import ShareLink
from .quark_uc import ResolvedFile

# 移植自 wenxi lib/data/providers/c139.dart（AGPL-3.0）

C139_KEY = b"PVGDwmcvfs1uV3d1"
C139_SHARE_BASE = "https://share-kd-njs.yun.139.com/yun-share/richlifeApp/devapp"
C139_UA = ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) "
           "Chrome/150.0.0.0 Mobile Safari/537.36")


def _calculateSign(body: str, timestamp: str, random: str) -> str:
    chars = sorted(quote(body, safe=""))
    digest = lambda text: hashlib.md5(text.encode()).hexdigest()
    joined = "".join(chars)
    part1 = digest(base64.b64encode(joined.encode()).decode())
    part2 = digest(f"{timestamp}:{random}")
    return digest(part1 + part2).upper()


def _signHeader(body: str) -> str:
    now = datetime.now()
    timestamp = now.strftime("%Y-%m-%d %H:%M:%S")
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    random = "".join(secrets.choice(alphabet) for _ in range(16))
    return f"{timestamp},{random},{_calculateSign(body, timestamp, random)}"


def _encrypt(body: str) -> str:
    nonce = secrets.token_bytes(16)
    cipher = encryptCbc(body.encode(), C139_KEY, nonce)
    return base64.b64encode(nonce + cipher).decode()


def _decrypt(value: str) -> str:
    try:
        raw = base64.b64decode(value.strip())
        if len(raw) <= 16:
            raise ValueError("139 加密响应长度无效")
        plain = decryptCbc(raw[16:], C139_KEY, raw[:16])
        if plain[:2] == b"\x1f\x8b":
            plain = gzip.decompress(plain)
        return plain.decode("utf-8")
    except Exception as e:
        raise TaskError("139 响应无法解密") from e


def _headers() -> dict[str, str]:
    return {
        "hcy-cool-flag": "1", "Accept-Encoding": "identity",
        "x-deviceinfo": "||3|12.27.0|||||chrome 150.0.0.0|360X444|zh-cn|||",
        "x-huawei-channelsrc": "10245500", "x-mm-source": "0002",
        "Content-Type": "application/json;charset=UTF-8", "User-Agent": C139_UA,
        "Origin": "https://yun.139.com", "Referer": "https://yun.139.com/",
        "Accept": "application/json, text/plain, */*",
    }


async def _share(transport: HttpTransport, path: str, operation: str,
                 body: dict, cookie: str = "", anonymous: bool = False) -> dict:
    plain = json.dumps({operation: body}, separators=(",", ":"))
    headers = _headers()
    if not anonymous:
        headers["mcloud-sign"] = _signHeader(plain)
        if cookie:
            headers["Authorization"] = cookie
    result = await transport.postJson(f"{C139_SHARE_BASE}/{path}", _encrypt(plain), headers)
    if not result.successful:
        raise TaskError("移动分享请求失败（HTTP {status}）", status=result.status)
    try:
        payload = json.loads(_decrypt(result.text()))
    except TaskError:
        raise
    except Exception:
        payload = result.json()
    return payload if isinstance(payload, dict) else {}


async def resolveC139(transport: HttpTransport, link: ShareLink,
                      cookie: str = "") -> tuple[str, list[ResolvedFile]]:
    if not link.shareId:
        raise TaskError("139 分享链接缺少链接 ID")
    generalPayload = await _share(
        transport, "IOutLink/getOutLinkGeneral", "getOutLinkGeneralReq",
        {"linkID": link.shareId, "isPasswd": 1, "account": ""}, anonymous=True)
    records = (generalPayload.get("data") or {}).get("outLinkGeneral") or []
    general = records[0] if isinstance(records, list) and records else {}
    title = str(general.get("lkName") or "中国移动云盘分享")
    password = link.passcode or str(general.get("passwd") or general.get("password") or "")
    if (general.get("isPasswd") or general.get("isPasswd") == "1") and not password:
        raise TaskError("该移动分享需要访问码，请补充后重新解析")
    infoPayload = await _share(
        transport, "IOutLink/getOutLinkInfoV6", "getOutLinkInfoReq",
        {"linkID": link.shareId, "passwd": password, "parentCatalogID": "root",
         "begin": 1, "count": 200, "type": 0, "account": ""}, cookie=cookie)
    data = infoPayload.get("data") or {}
    raw = data.get("fileList") or data.get("catalogList") or []
    resolved: list[ResolvedFile] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        fileId = str(item.get("fileId") or item.get("id") or "")
        if not fileId or str(item.get("type")) in ("folder", "1", "2"):
            continue
        down = await _share(
            transport, "IOutLink/getDownLoadUrl", "getOutLinkDownloadReq",
            {"linkID": link.shareId, "fileId": fileId, "passwd": password,
             "account": ""}, cookie=cookie)
        url = str((down.get("data") or {}).get("downloadUrl") or "")
        if not url:
            continue
        resolved.append(ResolvedFile(
            name=str(item.get("fileName") or item.get("name") or "file"),
            url=url, size=int(item.get("fileSize") or item.get("size") or 0)))
    return title, resolved