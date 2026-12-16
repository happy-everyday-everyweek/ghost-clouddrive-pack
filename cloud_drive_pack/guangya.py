from __future__ import annotations

import json
from typing import Any

from app.models.task import TaskError

from .http import HttpTransport
from .links import ShareLink
from .quark_uc import ResolvedFile

# 移植自 wenxi lib/data/providers/guangya.dart（AGPL-3.0）

GUANGYA_API = "https://api.guangyapan.com"
GUANGYA_WEB = "https://www.guangyapan.com"
GUANGYA_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")


def _checked(payload: Any, status: int) -> dict:
    if status == 401:
        raise TaskError("光鸭云盘未授权")
    if not isinstance(payload, dict):
        raise TaskError("光鸭云盘返回了无法识别的数据")
    code = str(payload.get("code") or "")
    if code and code not in ("0", "200"):
        raise TaskError(str(payload.get("message") or payload.get("msg") or
                             f"光鸭请求失败（{code}）"))
    return payload


async def _post(transport: HttpTransport, path: str, body: dict, token: str = "") -> dict:
    headers = {"User-Agent": GUANGYA_UA, "Origin": GUANGYA_WEB,
               "Referer": f"{GUANGYA_WEB}/",
               "Content-Type": "application/json;charset=UTF-8"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    result = await transport.postJson(f"{GUANGYA_API}{path}", body, headers)
    if not result.successful:
        raise TaskError("光鸭请求失败（HTTP {status}）", status=result.status)
    return _checked(result.json(), result.status)


async def resolveGuangya(transport: HttpTransport, link: ShareLink,
                         cookie: str = "") -> tuple[str, list[ResolvedFile]]:
    if not link.shareId:
        raise TaskError("光鸭分享链接无效")
    token = cookie.strip()
    if token.lower().startswith("authorization="):
        token = token.split("=", 1)[1]
    if not token:
        raise TaskError("光鸭分享解析需要先登录，请在设置中填写 Token")
    summary = await _post(transport, "/userres/v1/get_share_access_token",
                          {"shareId": link.shareId, "code": link.passcode}, token)
    accessToken = str(summary.get("accessToken") or summary.get("access_token") or "")
    if not accessToken:
        raise TaskError("光鸭未返回分享凭据，请检查提取码")
    data = await _post(transport, "/userres/v1/get_share_page_files_list",
                       {"parentId": "", "pageSize": 100, "orderBy": 0, "sortType": 0,
                        "accessToken": accessToken}, token)
    raw = data.get("list") or data.get("items") or data.get("files") or []
    resolved: list[ResolvedFile] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        if item.get("isFolder") or item.get("type") == "folder":
            continue
        fileId = str(item.get("fileId") or item.get("id") or "")
        if not fileId:
            continue
        down = await _post(transport, "/userres/v1/get_share_download_url",
                           {"fileId": fileId, "accessToken": accessToken}, token)
        url = str(down.get("signedURL") or down.get("signedUrl") or
                  down.get("downloadUrl") or down.get("download_url") or
                  down.get("url") or "")
        if not url:
            continue
        resolved.append(ResolvedFile(
            name=str(item.get("fileName") or item.get("name") or "file"),
            url=url, size=int(item.get("size") or down.get("size") or 0),
            headers={"User-Agent": GUANGYA_UA, "Referer": f"{GUANGYA_WEB}/"}))
    return "光鸭分享", resolved