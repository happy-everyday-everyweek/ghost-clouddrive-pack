from __future__ import annotations

import json
from typing import Any

from app.models.task import TaskError

from .http import HttpTransport
from .links import ShareLink
from .quark_uc import ResolvedFile

# 移植自 wenxi lib/data/providers/xunlei.dart（AGPL-3.0）
# 迅雷分享解析需要登录后的 access_token（来自 Cookie 字段 accessToken）

XUNLEI_API = "https://api-pan.xunlei.com"
XUNLEI_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")


def _headers(token: str) -> dict[str, str]:
    headers = {"User-Agent": XUNLEI_UA, "Referer": "https://pan.xunlei.com/",
               "Origin": "https://pan.xunlei.com"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _checked(payload: Any, status: int) -> dict:
    if status == 401:
        raise TaskError("迅雷登录已过期，请重新登录")
    if not isinstance(payload, dict):
        raise TaskError("迅雷返回了无法识别的数据")
    if payload.get("error") or payload.get("error_code"):
        raise TaskError(str(payload.get("error_description") or payload.get("error") or
                             "迅雷请求失败"))
    return payload


async def resolveXunlei(transport: HttpTransport, link: ShareLink,
                        cookie: str = "") -> tuple[str, list[ResolvedFile]]:
    token = cookie.strip()
    if token.lower().startswith("accesstoken="):
        token = token.split("=", 1)[1]
    if not token:
        raise TaskError("迅雷分享解析需要先登录，请在设置中填写 access_token")
    if not link.shareId:
        raise TaskError("迅雷分享链接缺少分享 ID")
    params = {"share_id": link.shareId, "pass_code": link.passcode,
              "limit": 100, "page_token": "", "thumbnail_size": "SIZE_LARGE"}
    result = await transport.get(f"{XUNLEI_API}/drive/v1/share", _headers(token),
                                 params=params)
    data = _checked(result.json(), result.status)
    shareStatus = str(data.get("share_status") or "")
    if shareStatus in ("PASS_CODE_EMPTY", "PASS_CODE_NEED"):
        raise TaskError("该迅雷分享需要提取码")
    if shareStatus == "PASS_CODE_ERROR":
        raise TaskError("迅雷分享提取码错误")
    title = str(data.get("title") or "迅雷分享")
    passCodeToken = str(data.get("pass_code_token") or "")
    files = data.get("files") or []
    resolved: list[ResolvedFile] = []
    for item in files:
        if item.get("kind") and "folder" in str(item.get("kind")).lower():
            continue
        fileId = str(item.get("id") or "")
        if not fileId:
            continue
        down = await transport.get(
            f"{XUNLEI_API}/drive/v1/share/file_info", _headers(token),
            params={"share_id": link.shareId, "pass_code_token": passCodeToken,
                    "file_id": fileId, "with_thumbnail": "true"})
        info = _checked(down.json(), down.status)
        url = str(info.get("web_content_link") or "")
        if not url:
            medias = info.get("medias") or []
            if medias and isinstance(medias[0], dict):
                url = str(medias[0].get("link") or "")
        if not url:
            continue
        resolved.append(ResolvedFile(
            name=str(item.get("name") or "file"), url=url,
            size=int(item.get("size") or 0),
            headers={"User-Agent": XUNLEI_UA, "Referer": "https://pan.xunlei.com/"}))
    return title, resolved