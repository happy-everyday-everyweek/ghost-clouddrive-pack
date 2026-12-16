from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

from app.models.task import TaskError

from .http import HttpTransport
from .links import ShareLink
from .quark_uc import ResolvedFile

# 移植自 wenxi lib/data/providers/ctfile.dart（AGPL-3.0）
# 城通分享的验证码/人机挑战无法本地通过，这里只处理无需挑战的公开分享链接。

CTFILE_WEB = "https://www.ctfile.com"
CTFILE_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")


def _headers() -> dict[str, str]:
    return {"User-Agent": CTFILE_UA, "Referer": f"{CTFILE_WEB}/"}


def _checked(payload: Any, status: int) -> dict:
    if not isinstance(payload, dict):
        raise TaskError("城通分享返回了无法识别的数据")
    code = payload.get("code")
    if code == 423:
        raise TaskError("城通分享需要验证码，请使用浏览器完成验证后重试")
    if code not in (200, 0, None):
        raise TaskError(str(payload.get("message") or f"城通请求失败（{code}）"))
    return payload


async def resolveCtfile(transport: HttpTransport, link: ShareLink,
                        cookie: str = "") -> tuple[str, list[ResolvedFile]]:
    shareId = link.shareId
    if not shareId or "/" not in shareId:
        raise TaskError("无法识别城通分享链接")
    kind, _, itemId = shareId.partition("/")
    category = kind[:1]
    query = parse_qs(urlparse(link.url).query)
    endpoint = {"f": "getfile.php", "d": "getdir.php"}.get(category, "getshare.php")
    params: dict[str, str] = {
        "path": kind, category: itemId, "passcode": link.passcode, "url": link.url,
    }
    if category != "f" and query.get("d"):
        params["folder_id"] = query["d"][0]
    if category != "f" and query.get("fk"):
        params["fk"] = query["fk"][0]
    response = await transport.get(f"{CTFILE_WEB}/{endpoint}", _headers(),
                                   params=params)
    if not response.successful:
        raise TaskError("城通请求失败（HTTP {status}），请稍后重试", status=response.status)
    payload = _checked(response.json(), response.status)
    fileInfo = payload.get("file") or {}
    if not isinstance(fileInfo, dict):
        raise TaskError("城通分享响应不完整")
    title = str(fileInfo.get("file_name") or fileInfo.get("folder_name") or "城通分享")
    resolved: list[ResolvedFile] = []
    downUrl = str(fileInfo.get("download_url") or "")
    if downUrl:
        resolved.append(ResolvedFile(
            name=title, url=downUrl, size=int(fileInfo.get("file_size_bytes") or 0),
            headers=_headers()))
    else:
        for item in fileInfo.get("file_list") or []:
            if not isinstance(item, dict) or item.get("file_type") == "folder":
                continue
            url = str(item.get("download_url") or "")
            if not url:
                continue
            resolved.append(ResolvedFile(
                name=str(item.get("file_name") or "file"), url=url,
                size=int(item.get("file_size_bytes") or 0), headers=_headers()))
    if not resolved:
        raise TaskError("城通没有返回可用下载链接，请确认分享是否公开可下载")
    return title, resolved