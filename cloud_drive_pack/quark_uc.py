from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.models.task import TaskError

from .http import HttpTransport, requireJson
from .links import ShareLink

if TYPE_CHECKING:
    pass

# 移植自 wenxi lib/data/providers/quark_uc.dart（AGPL-3.0）


@dataclass(frozen=True)
class ResolvedFile:
    name: str
    url: str
    size: int = 0
    headers: dict[str, str] | None = None


QUARK_BASE = "https://drive-pc.quark.cn"
UC_BASE = "https://pc-api.uc.cn"
QUARK_ORIGIN = "https://pan.quark.cn"
UC_ORIGIN = "https://drive.uc.cn"

QUARK_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "Chrome/130.0.0.0 Safari/537.36 quark-cloud-drive/2.5.20")
UC_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
         "Chrome/120.0.0.0 Safari/537.36")


class QuarkUcClient:
    def __init__(self, transport: HttpTransport, isQuark: bool, cookie: str = ""):
        self.transport = transport
        self.isQuark = isQuark
        self.cookie = cookie
        self.platformName = "夸克" if isQuark else "UC"

    @property
    def base(self) -> str:
        return QUARK_BASE if self.isQuark else UC_BASE

    @property
    def origin(self) -> str:
        return QUARK_ORIGIN if self.isQuark else UC_ORIGIN

    @property
    def product(self) -> str:
        return "ucpro" if self.isQuark else "UCBrowser"

    @property
    def ua(self) -> str:
        return QUARK_UA if self.isQuark else UC_UA

    def headers(self, transfer: bool = False) -> dict[str, str]:
        return {
            "Cookie": self.cookie,
            "User-Agent": self.ua,
            "Origin": "https://fast.uc.cn" if transfer else self.origin,
            "Referer": ("https://fast.uc.cn" if transfer else self.origin) + "/",
            "Content-Type": "application/json;charset=UTF-8",
        }

    def url(self, path: str, extra: dict[str, Any] | None = None) -> str:
        from urllib.parse import urlencode
        params = {"pr": self.product, "fr": "pc", **(extra or {})}
        return f"{self.base}/1/clouddrive/{path}?{urlencode({k: v for k, v in params.items() if v is not None})}"

    def success(self, result) -> dict:
        j = result.json()
        if not isinstance(j, dict):
            raise TaskError("{platform}解析服务返回异常", platform=self.platformName)
        code = j.get("code", 0)
        status = j.get("status", 200 if code == 0 else -1)
        if not result.successful or status != 200:
            message = j.get("message") or f"{self.platformName}请求失败（HTTP {result.status}）"
            raise TaskError("{message}", message=message)
        data = j.get("data")
        return data if isinstance(data, dict) else {"data": data}

    async def post(self, path: str, body: dict, extra: dict | None = None) -> dict:
        return self.success(await self.transport.postJson(
            self.url(path, extra), body, self.headers()))

    async def get(self, path: str, extra: dict | None = None) -> dict:
        return self.success(await self.transport.get(self.url(path, extra), self.headers()))


async def openShare(client: QuarkUcClient, link: ShareLink) -> dict:
    """打开分享，返回 stoken 等会话信息。"""
    payload: dict[str, Any] = {"pwd_id": link.shareId, "passcode": link.passcode}
    if client.isQuark:
        payload["support_visit_limit_private_share"] = True
    else:
        payload["share_for_transfer"] = True
    data = await client.post("share/sharepage/token", payload)
    stoken = data.get("stoken", "")
    if not stoken:
        raise TaskError("{platform}分享打开失败，请检查提取码", platform=client.platformName)
    return {
        "shareId": link.shareId,
        "stoken": stoken,
        "title": data.get("title") or f"{client.platformName}分享",
        "first_fid": data.get("first_fid", ""),
    }


async def listShare(client: QuarkUcClient, session: dict, parentId: str = "") -> list[dict]:
    """列出分享目录下的文件（分页）。"""
    result = []
    seen = set()
    pageSize = 100 if client.isQuark else 50
    for page in range(1, 101):
        extra: dict[str, Any] = {
            "pwd_id": session["shareId"],
            "stoken": session["stoken"],
            "pdir_fid": parentId,
            "_page": page,
            "_size": pageSize,
            "_fetch_total": 1,
        }
        if client.isQuark:
            extra["ver"] = 2
            extra["_sort"] = "file_type:asc,file_name:asc"
        else:
            extra.update({"entry": "ft", "fetch_file_list": 1, "passcode": "",
                          "_fetch_task": 1, "_fetch_share": 1})
        data = await client.get(
            "share/sharepage/detail" if client.isQuark else "transfer_share/detail", extra)
        rawBatch = data.get("list")
        if rawBatch is None:
            rawBatch = (data.get("detail_info") or {}).get("list")
        if not isinstance(rawBatch, list):
            raise TaskError("{platform}文件列表响应不完整，请刷新重试", platform=client.platformName)
        added = 0
        for item in rawBatch:
            fid = item.get("fid") or ""
            if not fid:
                raise TaskError("{platform}文件标识缺失，请刷新列表", platform=client.platformName)
            if fid in seen:
                continue
            seen.add(fid)
            added += 1
            result.append({
                "fid": fid,
                "name": item.get("file_name") or item.get("fname") or "",
                "size": int(item.get("size") or item.get("fsize") or 0),
                "isDirectory": bool(item.get("dir") or item.get("dir") == 1
                                    or item.get("isdir") == 1),
                "token": item.get("share_fid_token") or "",
                "parentId": item.get("pdir_fid") or parentId,
            })
        if len(rawBatch) < pageSize or added == 0:
            break
    return result


async def saveShare(client: QuarkUcClient, session: dict, files: list[dict],
                    targetFolder: str) -> list[str]:
    payload = {
        "pwd_id": session["shareId"],
        "stoken": session["stoken"],
        "pdir_fid": files[0].get("parentId", "") if files else "",
        "to_pdir_fid": targetFolder,
        "fid_list": [f["fid"] for f in files],
        "fid_token_list": [f["token"] for f in files],
        "scene": "link",
    }
    data = await client.post("share/sharepage/save", payload)
    taskId = data.get("task_id", "")
    if not taskId:
        raise TaskError("{platform}转存未返回任务 ID", platform=client.platformName)
    task = await pollTask(client, taskId)
    saveAs = task.get("save_as") or {}
    return [str(fid) for fid in saveAs.get("save_as_top_fids", []) if fid]


async def pollTask(client: QuarkUcClient, taskId: str, delay: float = 0.75,
                   attempts: int = 20) -> dict:
    import asyncio
    for _ in range(attempts):
        data = await client.get("task", {"task_id": taskId, "retry_index": 0})
        if data.get("status") in {3, 4} or data.get("task_status") in {3, 4}:
            raise TaskError("{platform}异步任务失败", platform=client.platformName)
        if (data.get("finished_at") or 0) > 0 or data.get("status") == 2 \
                or data.get("task_status") == 2:
            return data
        await asyncio.sleep(delay)
    raise TaskError("{platform}异步任务超时", platform=client.platformName)


async def createFolder(client: QuarkUcClient, parent: str, name: str) -> str:
    data = await client.post("file", {
        "pdir_fid": parent, "file_name": name, "dir_path": "", "dir_init_lock": False,
    })
    fid = data.get("fid", "")
    if not fid:
        raise TaskError("{platform}创建目录失败", platform=client.platformName)
    return fid


async def resolveDownload(client: QuarkUcClient, fid: str, name: str) -> ResolvedFile:
    data = await client.post("file/download", {"fids": [fid]},
                             {"sys": "win32", "ve": "3.23.2" if client.isQuark else "1.6.1"})
    items = data.get("data")
    if isinstance(items, list):
        candidates = items
    elif isinstance(items, dict):
        candidates = [items]
    else:
        candidates = [data]
    matches = [i for i in candidates if i.get("fid") == fid]
    item = matches[0] if matches else (candidates[0] if len(candidates) == 1 else None)
    if item is None:
        raise TaskError("{platform} 返回的下载文件与所选文件不一致", platform=client.platformName)
    direct = item.get("download_url") or item.get("url") or ""
    if not direct:
        raise TaskError("{platform}没有返回可用下载链接", platform=client.platformName)
    return ResolvedFile(
        name=item.get("file_name") or name,
        url=direct,
        size=int(item.get("size") or 0),
        headers=client.headers(),
    )


async def resolveQuarkShare(transport: HttpTransport, link: ShareLink,
                            cookie: str = "") -> tuple[str, list[ResolvedFile]]:
    client = QuarkUcClient(transport, True, cookie)
    session = await openShare(client, link)
    files = await listShare(client, session)
    resolved: list[ResolvedFile] = []
    if files and not any(f["isDirectory"] for f in files):
        # 公开分享：需登录转存后取直链；若配置了 cookie 则自动转存到临时目录
        if cookie:
            folder = await createFolder(client, "0", "GhostDownloader临时转存")
            ids = await saveShare(client, session, files, folder)
            for fid, f in zip(ids, files):
                resolved.append(await resolveDownload(client, fid, f["name"]))
        else:
            raise TaskError("夸克分享下载需要登录账号，请在设置中填写 Cookie")
    return session["title"], resolved