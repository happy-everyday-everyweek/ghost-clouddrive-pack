from __future__ import annotations

import json
from typing import Any

from app.models.task import TaskError

from .http import HttpTransport
from .links import ShareLink
from .quark_uc import ResolvedFile

# 移植自 wenxi lib/data/providers/pikpak.dart（AGPL-3.0）

PIKPAK_API = "https://api-drive.mypikpak.com"
PIKPAK_CLIENT_ID = "YNxT9w7GMdWvEOKa"
PIKPAK_UA = ("ANDROID-com.pikcloud.pikpak/1.19.1 "
             "ProtocolVersion/200 ClientID/YNxT9w7GMdWvEOKa "
             "SDKVersion/1.3.1.0.0 DeviceID/9c0ee1a3f2f1b0a1")


def _headers(device: str) -> dict[str, str]:
    return {
        "User-Agent": PIKPAK_UA, "X-Device-Id": device,
        "X-Client-Id": PIKPAK_CLIENT_ID,
    }


def _checked(payload: Any, status: int) -> dict:
    if status == 401:
        raise TaskError("PikPak 未授权")
    if not isinstance(payload, dict):
        raise TaskError("PikPak 返回了无法识别的数据")
    if payload.get("error") or payload.get("error_code"):
        message = str(payload.get("error_description") or payload.get("error") or "")
        if "share" in message.lower() and "not" in message.lower():
            raise TaskError("PikPak 分享不存在或已取消")
        raise TaskError(message or "PikPak 请求失败")
    return payload


async def resolvePikpak(transport: HttpTransport, link: ShareLink,
                        cookie: str = "") -> tuple[str, list[ResolvedFile]]:
    import secrets
    device = secrets.token_hex(16)
    shareId = link.shareId
    if not shareId:
        raise TaskError("无法识别 PikPak 分享链接")
    params = {"share_id": shareId, "limit": 100, "thumbnail_size": "SIZE_SMALL"}
    if link.passcode:
        params["pass_code"] = link.passcode
    opening = await transport.get(f"{PIKPAK_API}/drive/v1/share",
                                  _headers(device), params=params)
    data = _checked(opening.json(), opening.status)
    status = str(data.get("share_status") or "")
    if status in ("PASS_CODE_EMPTY", "PASS_CODE_NEED"):
        raise TaskError("该 PikPak 分享需要提取码")
    if status == "PASS_CODE_ERROR":
        raise TaskError("PikPak 分享提取码错误")
    passCodeToken = str(data.get("pass_code_token") or "")
    if not passCodeToken:
        raise TaskError("PikPak 未返回分享访问凭据")
    title = str(data.get("title") or "PikPak 分享")
    files = data.get("files") or []
    resolved: list[ResolvedFile] = []
    for item in files:
        if item.get("kind") == "drive#folder" or item.get("folder_type"):
            continue
        fileId = str(item.get("id") or "")
        if not fileId:
            continue
        detail = await transport.get(f"{PIKPAK_API}/drive/v1/share/file_info",
                                     _headers(device),
                                     params={"share_id": shareId, "pass_code_token": passCodeToken,
                                             "file_id": fileId})
        info = _checked(detail.json(), detail.status)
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
            headers={"User-Agent": PIKPAK_UA}))
    return title, resolved