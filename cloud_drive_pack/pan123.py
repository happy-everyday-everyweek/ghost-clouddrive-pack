from __future__ import annotations

import base64
import json
import re
from typing import Any
from urllib.parse import parse_qs, urlparse

from app.models.task import TaskError

from .http import HttpTransport
from .links import ShareLink
from .quark_uc import ResolvedFile

# 移植自 wenxi lib/data/providers/pan123.dart（AGPL-3.0）

PAN123_SHARE_API = "https://yun.123pan.cn/b/api/share/get"
PAN123_DOWNLOAD_API = "https://yun.123pan.cn/api/file/download_info"
PAN123_WEB_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                 "(KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36")
PAN123_DART_UA = "Dart/3.12 (dart:io)"


def _check(json: Any) -> dict:
    if not isinstance(json, dict):
        raise TaskError("123 请求失败")
    code = json.get("code", -1)
    if code in (401, 20101):
        raise TaskError("123 登录已失效，请重新登录")
    if code in (100011, 429):
        raise TaskError("123 请求过于频繁，请稍后重试")
    if code != 0:
        raise TaskError(json.get("message") or f"123 请求失败（code={code}）")
    return json


async def _shareFiles(transport: HttpTransport, key: str, password: str,
                      parent: str = "0", page: int = 1) -> dict:
    params = {
        "limit": 100, "next": 0, "orderBy": "file_name", "orderDirection": "asc",
        "shareKey": key, "ParentFileId": parent, "Page": page,
    }
    if password:
        params["SharePwd"] = password
    result = await transport.get(PAN123_SHARE_API, {"User-Agent": PAN123_DART_UA},
                                 params=params)
    if not result.successful:
        raise TaskError("123 请求失败（HTTP {status}）", status=result.status)
    data = _check(result.json()).get("data")
    if not isinstance(data, dict):
        raise TaskError("123 文件列表响应不完整，请刷新重试")
    if data.get("Expired"):
        raise TaskError("123 分享已失效")
    return data


def _files(data: dict, parent: str) -> list[dict]:
    raw = data.get("InfoList")
    if isinstance(raw, dict):
        raw = raw.get("list")
    if raw is None:
        raw = data.get("infoList")
    if not isinstance(raw, list):
        raise TaskError("123 文件列表响应不完整，请刷新重试")
    files = []
    for j in raw:
        fileId = str(j.get("FileId") or "")
        if not fileId:
            raise TaskError("123 文件标识缺失，请刷新列表")
        etag = str(j.get("Etag") or "")
        files.append({
            "id": fileId,
            "name": str(j.get("FileName") or ""),
            "size": int(j.get("Size") or 0),
            "isDirectory": int(j.get("Type") or 0) == 1,
            "parentId": str(j.get("ParentFileId") or parent),
            "token": json.dumps({
                "s3": str(j.get("S3KeyFlag") or ""), "etag": etag,
                "storage": str(j.get("StorageNode") or ""),
            }),
            "md5": etag if re.match(r"^[A-Fa-f0-9]{32}$", etag) else "",
        })
    return files


def _decodeDownloadUrl(value: str) -> str | None:
    try:
        value = value.strip()
        if not value:
            return None
        raw = parse_qs(urlparse(value).query).get("params", [None])[0] \
            if "://" in value else value
        if not raw:
            return None
        decoded = base64.b64decode(raw).decode("utf-8")
        parsed = urlparse(decoded)
        if parsed.scheme in ("http", "https") and parsed.hostname:
            return decoded
        return None
    except Exception:
        return None


async def _follow(transport: HttpTransport, initial: str) -> str:
    current = initial
    for _ in range(5):
        parsed = urlparse(current)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise TaskError("123 返回的下载地址无效")
        result = await transport.get(current, {"Referer": "https://yun.123pan.cn/",
                                               "User-Agent": PAN123_DART_UA})
        text = result.text().lstrip()
        if not text.startswith("{"):
            return current
        try:
            payload = result.json()
        except Exception:
            return current
        nextUrl = (payload.get("data") or {}).get("redirect_url") or ""
        if not nextUrl or nextUrl == current:
            return current
        current = nextUrl
    raise TaskError("123 下载地址跳转过多，请重新获取")


async def resolvePan123(transport: HttpTransport, link: ShareLink,
                        cookie: str = "") -> tuple[str, list[ResolvedFile]]:
    data = await _shareFiles(transport, link.shareId, link.passcode)
    files = _files(data, "0")
    title = files[0]["name"] if files else "123 分享"
    resolved: list[ResolvedFile] = []
    for f in files:
        if f["isDirectory"]:
            continue
        token = json.loads(f["token"])
        if cookie:
            # 有登录态时通过个人网盘 download_info 获取直链；无登录态回退分享直链
            result = await transport.postJson(
                PAN123_DOWNLOAD_API,
                {"driveId": 0, "type": 0, "etag": token["etag"],
                 "fileId": int(f["id"]) if f["id"].isdigit() else 0,
                 "s3keyFlag": token["s3"], "fileName": f["name"], "size": f["size"]},
                {"Authorization": f"Bearer {cookie}", "Referer": "https://yun.123pan.cn/",
                 "User-Agent": PAN123_WEB_UA})
            payload = _check(result.json()).get("data") or {}
            wrapped = str(payload.get("DownloadUrl") or "")
            if wrapped:
                direct = _decodeDownloadUrl(wrapped) or wrapped
                resolved.append(ResolvedFile(
                    name=f["name"], url=await _follow(transport, direct), size=f["size"],
                    headers={"Referer": "https://yun.123pan.cn/", "User-Agent": PAN123_WEB_UA}))
                continue
        raise TaskError("123 分享下载需要登录账号，请在设置中填写 Token")
    return title, resolved