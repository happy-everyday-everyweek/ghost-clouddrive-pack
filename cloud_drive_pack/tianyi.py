from __future__ import annotations

import hashlib
import json
from typing import Any
from urllib.parse import urlencode

from app.models.task import TaskError

from .http import HttpTransport
from .links import ShareLink
from .quark_uc import ResolvedFile

# 移植自 wenxi lib/data/providers/tianyi.dart（AGPL-3.0）

TIANYI_API = "https://api.cloud.189.cn"
TIANYI_ORIGIN = "https://cloud.189.cn"
TIANYI_WEB_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                 "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")


def _okCode(value: str) -> bool:
    return value in {"0", "0000", "success", "Success"}


def _checked(payload: Any) -> dict:
    if not isinstance(payload, dict):
        raise TaskError("天翼解析服务返回异常")
    for key in ("errorCode", "res_code", "code"):
        code = str(payload.get(key, ""))
        if code and not _okCode(code):
            message = payload.get("errorMessage") or payload.get("res_message") or ""
            if code in {"UserSessionExpired", "SessionExpired"}:
                raise TaskError("天翼登录已失效，请重新登录")
            if code == "ShareNotFound" or "not found" in message.lower():
                raise TaskError("天翼分享不存在或已取消")
            raise TaskError(message or f"天翼请求失败（{code}）")
    return payload


def _sign(params: dict[str, Any]) -> str:
    pairs = sorted(f"{k}={v if v is not None else ''}" for k, v in params.items())
    return hashlib.md5("&".join(pairs).encode()).hexdigest()


async def _api(transport: HttpTransport, path: str, params: dict[str, Any],
               shareCookie: str = "", cookie: str = "") -> dict:
    query = dict(params)
    query["rand"] = "1"
    query["AccessToken"] = query.get("AccessToken", "")
    query["sign"] = _sign(query)
    url = f"{TIANYI_API}/{path}?{urlencode(query)}"
    headers = {
        "Accept": "application/json;charset=UTF-8", "Sign-Type": "1",
        "User-Agent": TIANYI_WEB_UA, "Referer": f"{TIANYI_ORIGIN}/web/",
        "Origin": TIANYI_ORIGIN,
    }
    if shareCookie:
        headers["Cookie"] = shareCookie
    elif cookie:
        headers["Cookie"] = cookie
    result = await transport.get(url, headers)
    if not result.successful:
        raise TaskError("天翼请求失败（HTTP {status}）", status=result.status)
    return _checked(result.json())


async def _shareRead(transport: HttpTransport, path: str, params: dict[str, Any],
                     shareCookie: str = "", cookie: str = "") -> dict:
    return await _api(transport, path, params, shareCookie, cookie)


async def _listShare(transport: HttpTransport, shareId: str, shareMode: str,
                     accessCode: str, parent: str, isFolder: bool,
                     cookie: str = "") -> list[dict]:
    files: list[dict] = []
    seen: set[str] = set()
    shareCookie = f"share_{shareId}={accessCode}" if accessCode else ""
    for page in range(1, 201):
        params: dict[str, Any] = {
            "pageNum": page, "pageSize": 200, "iconOption": 5,
            "orderBy": "lastOpTime", "descending": True,
            "fileId": parent, "shareId": shareId, "shareMode": shareMode or "1",
            "accessCode": accessCode, "isFolder": isFolder,
        }
        if not isFolder:
            params.pop("shareDirFileId", None)
        else:
            params["shareDirFileId"] = parent
        data = await _shareRead(transport, "open/share/listShareDir", params,
                                shareCookie, cookie)
        raw = data.get("fileList")
        if raw is None:
            raw = (data.get("fileListAO") or {}).get("fileList")
        if not isinstance(raw, list):
            raw = []
        added = 0
        for item in raw:
            fid = str(item.get("id") or item.get("fileId") or "")
            name = str(item.get("name") or item.get("fileName") or "")
            if not fid or not name:
                continue
            if fid in seen:
                continue
            seen.add(fid)
            added += 1
            files.append({
                "id": fid, "name": name,
                "size": int(str(item.get("size") or item.get("fileSize") or "0") or 0),
                "isDirectory": bool(item.get("isFolder") or item.get("folder")),
            })
        if len(raw) < 200 or added == 0:
            break
    return files


async def _downloadUrl(transport: HttpTransport, fileId: str, shareId: str,
                       shareCookie: str = "", cookie: str = "") -> str:
    params = {"fileId": fileId, "dt": 1, "shareId": shareId}
    data = await _api(transport, "open/file/getFileDownloadUrl", params,
                      shareCookie, cookie)
    url = str(data.get("fileDownloadUrl") or "")
    if not url:
        raise TaskError("天翼没有返回可用下载链接")
    return url


async def resolveTianyi(transport: HttpTransport, link: ShareLink,
                        cookie: str = "") -> tuple[str, list[ResolvedFile]]:
    code = link.shareId
    accessCode = (link.passcode or "").strip()
    if not code or not code.isalnum():
        raise TaskError("天翼分享链接缺少分享编号")
    info = await _shareRead(transport, "open/share/getShareInfoByCodeV2",
                            {"shareCode": code}, cookie=cookie)
    if not info.get("fileId"):
        raise TaskError("天翼未返回有效分享文件信息")
    if info.get("needAccessCode") and not accessCode:
        raise TaskError("该天翼分享需要访问码，请补充后重新解析")
    shareId = str(info.get("shareId") or "")
    if accessCode or not shareId:
        data = await _shareRead(transport, "open/share/checkAccessCode",
                                {"shareCode": code, "accessCode": accessCode},
                                cookie=cookie)
        shareId = str(data.get("shareId") or "")
    if not shareId.isdigit():
        raise TaskError("天翼没有返回有效分享凭证，请确认访问码")
    title = str(info.get("fileName") or "天翼分享")
    isFolder = bool(info.get("isFolder"))
    shareMode = str(info.get("shareMode") or "1")
    shareCookie = f"share_{shareId}={accessCode}" if accessCode else ""
    files = await _listShare(transport, shareId, shareMode, accessCode,
                             str(info["fileId"]), isFolder, cookie=cookie)
    resolved: list[ResolvedFile] = []
    for f in files:
        if f["isDirectory"]:
            continue
        url = await _downloadUrl(transport, f["id"], shareId, shareCookie, cookie)
        resolved.append(ResolvedFile(name=f["name"], url=url, size=f["size"]))
    return title, resolved