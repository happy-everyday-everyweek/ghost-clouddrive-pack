from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from app.models.task import TaskError

from .http import HttpTransport
from .links import ShareLink
from .quark_uc import ResolvedFile

# 移植自 wenxi lib/data/providers/aliyun.dart（AGPL-3.0）

ALIYUN_API = "https://api.aliyundrive.com"
ALIYUN_WEB_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                 "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")


def _headers(shareToken: str = "", cookie: str = "") -> dict[str, str]:
    headers = {
        "User-Agent": ALIYUN_WEB_UA,
        "Referer": "https://www.aliyundrive.com/",
        "Origin": "https://www.aliyundrive.com",
        "Content-Type": "application/json;charset=UTF-8",
    }
    if shareToken:
        headers["x-share-token"] = shareToken
    if cookie:
        headers["Authorization"] = cookie
    return headers


def _checked(payload: Any) -> dict:
    if not isinstance(payload, dict):
        raise TaskError("阿里云盘返回了无法识别的数据")
    if payload.get("code") and payload.get("message"):
        code = str(payload.get("code"))
        message = str(payload.get("message"))
        if code in {"ShareLink.NotFound", "ShareLink.Forbidden"}:
            raise TaskError("阿里分享链接已失效")
        if "share_pwd" in code.lower() or "提取码" in message:
            raise TaskError("阿里分享提取码错误")
        raise TaskError(message)
    return payload


async def _post(transport: HttpTransport, path: str, body: dict,
                shareToken: str = "", cookie: str = "") -> dict:
    result = await transport.postJson(ALIYUN_API + path, body,
                                      _headers(shareToken, cookie))
    if not result.successful:
        raise TaskError("阿里云盘请求失败（HTTP {status}）", status=result.status)
    return _checked(result.json())


async def _shareToken(transport: HttpTransport, shareId: str, passcode: str) -> str:
    data = await _post(transport, "/v2/share_link/get_share_token",
                       {"share_id": shareId, "share_pwd": passcode})
    token = str(data.get("share_token") or "")
    if not token:
        raise TaskError("阿里未返回分享凭据，请检查提取码")
    return token


async def _listShare(transport: HttpTransport, shareId: str, shareToken: str,
                     parent: str = "root") -> list[dict]:
    files: list[dict] = []
    seen: set[str] = set()
    marker = ""
    for _ in range(1000):
        data = await _post(transport, "/adrive/v2/file/list_by_share", {
            "share_id": shareId, "parent_file_id": parent, "limit": 200,
            "marker": marker, "all": False, "fields": "*",
            "url_expire_sec": 14400, "order_by": "name", "order_direction": "ASC",
        }, shareToken)
        items = data.get("items")
        if not isinstance(items, list):
            raise TaskError("阿里云盘未返回有效文件列表，请重试")
        added = 0
        for item in items:
            fileId = str(item.get("file_id") or "")
            if not fileId or fileId in seen:
                continue
            seen.add(fileId)
            added += 1
            files.append({
                "id": fileId,
                "name": str(item.get("name") or ""),
                "size": int(item.get("size") or 0),
                "isDirectory": item.get("type") == "folder",
                "shareId": str(item.get("share_id") or shareId),
                "driveId": str(item.get("drive_id") or ""),
                "fileId": str(item.get("file_id") or ""),
            })
        marker = str(data.get("next_marker") or "")
        if not marker or added == 0:
            break
    return files


async def _downloadUrl(transport: HttpTransport, file: dict, shareToken: str,
                       cookie: str = "") -> str:
    # 分享文件直链：/v2/file/get_download_url 需要 drive_id 与 file_id
    body = {"drive_id": file["driveId"], "file_id": file["fileId"],
            "expire_sec": 14400}
    try:
        data = await _post(transport, "/v2/file/get_download_url", body,
                           shareToken, cookie)
    except TaskError:
        data = await _post(transport, "/v2/file/get", {
            "drive_id": file["driveId"], "file_id": file["fileId"],
            "fields": "*", "url_expire_sec": 14400,
        }, shareToken, cookie)
    for key in ("download_url", "url", "cdn_url"):
        url = str(data.get(key) or "")
        if url.startswith(("http://", "https://")):
            return url
    raise TaskError("阿里云盘没有返回可用下载链接")


async def resolveAliyun(transport: HttpTransport, link: ShareLink,
                        cookie: str = "") -> tuple[str, list[ResolvedFile]]:
    if not link.shareId:
        raise TaskError("阿里分享链接无效")
    info = await _post(transport, "/adrive/v3/share_link/get_share_by_anonymous",
                       {"share_id": link.shareId})
    title = str(info.get("share_name") or "阿里云盘分享")
    shareToken = await _shareToken(transport, link.shareId, link.passcode)
    files = await _listShare(transport, link.shareId, shareToken)
    resolved: list[ResolvedFile] = []
    for f in files:
        if f["isDirectory"]:
            continue
        url = await _downloadUrl(transport, f, shareToken, cookie)
        resolved.append(ResolvedFile(name=f["name"], url=url, size=f["size"]))
    return title, resolved