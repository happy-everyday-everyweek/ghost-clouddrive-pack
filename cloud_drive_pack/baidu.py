from __future__ import annotations

import hashlib
import json
from typing import Any
from urllib.parse import urlencode

from app.models.task import TaskError

from .http import HttpTransport
from .links import ShareLink
from .quark_uc import ResolvedFile

# 移植自 wenxi lib/data/providers/baidu.dart（AGPL-3.0）
# 百度分享列表走 /rest/2.0/xpan/share，转存走 /share/transfer，直链走 /api/filemetas。

BAIDU_API = "https://pan.baidu.com"
BAIDU_WEB_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
BAIDU_APP_UA = ("netdisk;13.15.4;android-android;13;JSbridge4.4.0;jointBridge;1.1.0;")
BAIDU_APP_ID = "250528"


def _cookiePairs(cookie: str) -> dict[str, str]:
    pairs = {}
    for part in cookie.split(";"):
        if "=" in part:
            name, _, value = part.partition("=")
            pairs[name.strip()] = value.strip()
    return pairs


def _appToken(cookie: str) -> str:
    bduss = _cookiePairs(cookie).get("BDUSS", "")
    return hashlib.md5(bduss.encode()).hexdigest() if bduss else ""


def _appParams(cookie: str) -> dict[str, str]:
    return {"app_id": BAIDU_APP_ID, "clienttype": "1", "version": "13.15.4",
            "channel": "", "bdstoken": _appToken(cookie)}


def _webHeaders(cookie: str) -> dict[str, str]:
    headers = {"User-Agent": BAIDU_WEB_UA}
    if cookie:
        headers["Cookie"] = cookie
    return headers


def _checked(payload: Any, status: int) -> dict:
    if status == 401:
        raise TaskError("百度登录已失效，请重新网页登录")
    if not isinstance(payload, dict):
        raise TaskError("百度返回了无法识别的数据")
    if payload.get("errno") not in (None, 0):
        raise TaskError(str(payload.get("show_msg") or payload.get("errmsg") or
                             f"百度请求失败（errno={payload.get('errno')}）"))
    return payload


async def _shareList(transport: HttpTransport, surl: str, sekey: str,
                     directory: str, cookie: str) -> dict:
    cookieStr = cookie
    if sekey:
        pairs = _cookiePairs(cookie)
        pairs = {k: v for k, v in pairs.items() if k.lower() != "bdclnd"}
        pairs["BDCLND"] = sekey
        cookieStr = "; ".join(f"{k}={v}" for k, v in pairs.items())
    params = {"method": "list", "shorturl": surl, "page": 1, "num": 100,
              "root": 1 if directory in ("", "/") else 0, "dir": directory or "/"}
    if sekey:
        params["sekey"] = sekey
    headers = _webHeaders(cookieStr)
    headers["Referer"] = f"{BAIDU_API}/s/1{surl}"
    result = await transport.get(f"{BAIDU_API}/rest/2.0/xpan/share",
                                 headers, params=params)
    if not result.successful:
        raise TaskError("百度分享请求失败（HTTP {status}），可切换为账号下载",
                        status=result.status)
    return _checked(result.json(), result.status)


async def resolveBaidu(transport: HttpTransport, link: ShareLink,
                       cookie: str = "") -> tuple[str, list[ResolvedFile]]:
    if not cookie:
        raise TaskError("百度分享解析需要登录账号，请在设置中填写 Cookie")
    # Link 解析器存的是 /s/1 之后的短 ID，官方接口要求带上前缀 1
    surl = link.shareId if link.shareId.startswith("1") else f"1{link.shareId}"
    sekey = ""
    if link.passcode:
        verify = await transport.postForm(
            f"{BAIDU_API}/share/verify?surl={surl}",
            {"pwd": link.passcode, "vcode_str": "", "vcode": ""},
            {**_webHeaders(cookie), "Referer": f"{BAIDU_API}/s/1{surl}"})
        payload = _checked(verify.json(), verify.status)
        sekey = str(payload.get("randsk") or "")
        if not sekey:
            raise TaskError("百度没有返回分享凭证，请检查提取码")
    data = await _shareList(transport, surl, sekey, "/", cookie)
    title = str(data.get("title") or "百度分享")
    shareId = str(data.get("share_id") or "")
    uk = str(data.get("uk") or "")
    rows = data.get("list") or []
    resolved: list[ResolvedFile] = []
    for item in rows if isinstance(rows, list) else []:
        if int(item.get("isdir") or 0) == 1:
            continue
        fsId = str(item.get("fs_id") or "")
        if not fsId:
            continue
        dlink = await _dlink(transport, fsId, cookie)
        if not dlink:
            continue
        resolved.append(ResolvedFile(
            name=str(item.get("server_filename") or item.get("filename") or "file"),
            url=dlink, size=int(item.get("size") or 0),
            headers={"Cookie": cookie, "User-Agent": BAIDU_APP_UA,
                     "Referer": f"{BAIDU_API}/"}))
    if not resolved:
        raise TaskError("百度没有返回可用下载链接，请确认分享文件是否可下载")
    return title, resolved


async def _dlink(transport: HttpTransport, fsId: str, cookie: str) -> str:
    params = {**_appParams(cookie), "dlink": 1, "fsids": json.dumps([int(fsId)])
              if fsId.isdigit() else json.dumps([fsId])}
    result = await transport.get(f"{BAIDU_API}/api/filemetas",
                                 {"Cookie": cookie, "User-Agent": BAIDU_APP_UA},
                                 params=params)
    if not result.successful:
        raise TaskError("百度取直链失败（HTTP {status}）", status=result.status)
    payload = _checked(result.json(), result.status)
    entries = payload.get("info") or []
    for entry in entries:
        if str(entry.get("fs_id")) == fsId:
            return str(entry.get("dlink") or "")
    return ""