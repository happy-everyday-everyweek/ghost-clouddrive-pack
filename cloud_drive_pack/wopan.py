from __future__ import annotations

import base64
import hashlib
import json
import secrets
from typing import Any

from app.models.task import TaskError

from .aes import decryptCbc, encryptCbc
from .http import HttpTransport
from .links import ShareLink
from .quark_uc import ResolvedFile

# 移植自 wenxi lib/data/providers/wopan.dart（AGPL-3.0）

WOPAN_ORIGIN = "https://panservice.mail.wo.cn"
WOPAN_CLIENT_ID = "1001000021"
WOPAN_CLIENT_SECRET = "XFmi9GS2hzk98jGX"
WOPAN_IV = b"wNSOYIB1k1DjY5lA"
WOPAN_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")


def _key(channel: str, access: str = "") -> bytes:
    if channel == "api-user":
        return WOPAN_CLIENT_SECRET.encode()
    if len(access) < 16:
        raise TaskError("联通云盘访问令牌无效，请重新登录")
    return access[:16].encode()


def _encrypt(data: dict, channel: str, access: str = "") -> str:
    plain = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    return base64.b64encode(encryptCbc(plain.encode(), _key(channel, access),
                                       WOPAN_IV)).decode()


def _decode(value: Any, channel: str, access: str = "") -> Any:
    if isinstance(value, (dict, list)):
        return value
    if not isinstance(value, str) or not value:
        raise TaskError("联通云盘返回的数据为空")
    try:
        plain = decryptCbc(base64.b64decode(value), _key(channel, access), WOPAN_IV)
        return json.loads(plain.decode("utf-8"))
    except Exception as e:
        raise TaskError("联通云盘响应解密失败，请刷新或重新登录") from e


def _header(channel: str, key: str, sequence: int) -> dict[str, str]:
    import time
    milliseconds = int(time.time() * 1000)
    sign = hashlib.md5(f"{key}{milliseconds}{sequence}{channel}".encode()).hexdigest()
    return {"key": key, "resTime": milliseconds, "reqSeq": sequence,
            "channel": channel, "sign": sign, "version": ""}


async def _post(transport: HttpTransport, key: str, body: dict,
                access: str = "") -> Any:
    envelope = {
        "header": _header("100002", key, secrets.randbelow(89999) + 100000),
        "body": {
            "clientId": WOPAN_CLIENT_ID, "secret": True,
            "secretType": "ClientSecret",
            "param": _encrypt(body, "api-user"),
        },
    }
    result = await transport.postJson(f"{WOPAN_ORIGIN}/wohome/dispatcher", envelope,
                                      {"User-Agent": WOPAN_UA, "Origin": WOPAN_ORIGIN,
                                       "Referer": f"{WOPAN_ORIGIN}/h5/wocloud_ai/login",
                                       "Client-Id": "1001000035", "X-YP-Client-Id": "1001000035"})
    if not result.successful:
        raise TaskError("联通云盘请求失败（HTTP {status}）", status=result.status)
    payload = result.json()
    if not isinstance(payload, dict):
        raise TaskError("联通云盘返回了无法识别的数据")
    bodyField = payload.get("body")
    if bodyField is None:
        return payload
    if isinstance(bodyField, str):
        try:
            return _decode(bodyField, "api-user")
        except TaskError:
            return payload
    return bodyField if isinstance(bodyField, (dict, list)) else payload


async def resolveWopan(transport: HttpTransport, link: ShareLink,
                       cookie: str = "") -> tuple[str, list[ResolvedFile]]:
    shareId = link.shareId
    if not shareId:
        raise TaskError("联通分享链接无效")
    listing = await _post(transport, "ShareFileDetail",
                          {"shareId": shareId, "shareCode": link.passcode})
    data = listing if isinstance(listing, dict) else {}
    title = str(data.get("shareName") or data.get("title") or "联通云盘分享")
    rows = data.get("fileList") or data.get("list") or []
    resolved: list[ResolvedFile] = []
    for item in rows if isinstance(rows, list) else []:
        if not isinstance(item, dict) or int(item.get("type") or 0) != 1:
            continue
        fileId = str(item.get("id") or item.get("fileId") or "")
        if not fileId:
            continue
        down = await _post(transport, "GetFileDownloadUrl",
                           {"shareId": shareId, "shareCode": link.passcode,
                            "fileId": fileId})
        downData = down if isinstance(down, dict) else {}
        url = str(downData.get("downloadUrl") or downData.get("url") or "")
        if not url:
            continue
        resolved.append(ResolvedFile(
            name=str(item.get("name") or item.get("fileName") or "file"), url=url,
            size=int(item.get("size") or item.get("fileSize") or 0),
            headers={"User-Agent": WOPAN_UA, "Referer": f"{WOPAN_ORIGIN}/"}))
    return title, resolved