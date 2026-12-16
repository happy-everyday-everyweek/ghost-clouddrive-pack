from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any

from app.i18n import N
from app.models.pack import FeaturePack, TaskParser
from app.models.task import Task, TaskError, TaskFile, TaskOptions
from app.platform.filesystem import toSafeFilename

from .config import cloudDriveConfig
from .http import HttpTransport
from .links import (PLATFORM_NAMES, SHARE_PLATFORMS, ShareLink, hostPlatform,
                    parseShareText, shareIdOf)
from .quark_uc import ResolvedFile

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget
    from app.view.cards.draft_cards import DraftCard
    from app.view.cards.task_cards import TaskCard
    from app.view.components.option_cards import OptionCard

SUPPORTED_PLATFORMS = SHARE_PLATFORMS


def cookieFor(platform: str) -> str:
    mapping = {
        "quark": cloudDriveConfig.quarkCookie,
        "uc": cloudDriveConfig.ucCookie,
        "baidu": cloudDriveConfig.baiduCookie,
        "aliyun": cloudDriveConfig.aliyunCookie,
        "xunlei": cloudDriveConfig.xunleiCookie,
        "pan115": cloudDriveConfig.pan115Cookie,
        "pan123": cloudDriveConfig.pan123Token,
        "tianyi": cloudDriveConfig.tianyiCookie,
        "c139": cloudDriveConfig.c139Cookie,
        "wopan": cloudDriveConfig.wopanCookie,
        "feijipan": cloudDriveConfig.feijipanCookie,
        "ctfile": cloudDriveConfig.ctfileCookie,
        "pikpak": cloudDriveConfig.pikpakCookie,
        "guangya": cloudDriveConfig.guangyaCookie,
    }
    item = mapping.get(platform)
    return str(item.value) if item is not None else ""


async def resolveShare(transport: HttpTransport, link: ShareLink) -> tuple[str, list[ResolvedFile]]:
    """按平台分派解析，返回（任务名，直链列表）。"""
    cookie = cookieFor(link.platform)
    if link.platform in {"quark", "uc"}:
        from .quark_uc import QuarkUcClient, listShare, openShare, resolveQuarkShare
        if link.platform == "quark":
            return await resolveQuarkShare(transport, link, cookie)
        client = QuarkUcClient(transport, False, cookie)
        session = await openShare(client, link)
        files = await listShare(client, session)
        resolved: list[ResolvedFile] = []
        for f in files:
            if f["isDirectory"]:
                continue
            if not cookie:
                raise TaskError("UC 分享下载需要登录账号，请在设置中填写 Cookie")
            from .quark_uc import createFolder, saveShare, resolveDownload
            folder = await createFolder(client, "0", "GhostDownloader临时转存")
            ids = await saveShare(client, session, [f], folder)
            resolved.append(await resolveDownload(client, ids[0], f["name"]))
        return session["title"], resolved
    if link.platform == "lanzou":
        from .lanzou import resolveLanzou
        r = await resolveLanzou(transport, link)
        return r.name, [ResolvedFile(name=r.name, url=r.jumpUrl, headers=r.headers)]
    if link.platform == "pan123":
        from .pan123 import resolvePan123
        return await resolvePan123(transport, link, cookie)
    if link.platform == "tianyi":
        from .tianyi import resolveTianyi
        return await resolveTianyi(transport, link, cookie)
    if link.platform == "aliyun":
        from .aliyun import resolveAliyun
        return await resolveAliyun(transport, link, cookie)
    if link.platform == "baidu":
        from .baidu import resolveBaidu
        return await resolveBaidu(transport, link, cookie)
    if link.platform == "feijipan":
        from .feijipan import resolveFeijipan
        return await resolveFeijipan(transport, link, cookie)
    if link.platform == "ctfile":
        from .ctfile import resolveCtfile
        return await resolveCtfile(transport, link, cookie)
    if link.platform == "pan115":
        from .pan115 import resolvePan115
        return await resolvePan115(transport, link, cookie)
    if link.platform == "xunlei":
        from .xunlei import resolveXunlei
        return await resolveXunlei(transport, link, cookie)
    if link.platform == "wopan":
        from .wopan import resolveWopan
        return await resolveWopan(transport, link, cookie)
    if link.platform == "pikpak":
        from .pikpak import resolvePikpak
        return await resolvePikpak(transport, link, cookie)
    if link.platform == "guangya":
        from .guangya import resolveGuangya
        return await resolveGuangya(transport, link, cookie)
    if link.platform == "c139":
        from .c139 import resolveC139
        return await resolveC139(transport, link, cookie)
    raise TaskError("不支持该网盘链接")


def buildTask(options: TaskOptions, title: str, files: list[ResolvedFile]) -> Task:
    from http_pack.task import HttpTask, HttpTaskStep
    if not files:
        raise TaskError("未解析到可下载文件")
    task = HttpTask(
        name=toSafeFilename(title, fallback="cloud_drive"),
        url=options.url,
        packId="cloud_drive",
        outputFolder=options.outputFolder,
    )
    if len(files) == 1:
        f = files[0]
        task.fileSize = f.size
        task.addStep(HttpTaskStep(
            stepIndex=1, url=f.url, fileSize=f.size,
            headers={**dict(options.headers), **(f.headers or {})},
            clientProfile=options.clientProfile, userAgent=options.userAgent,
            subworkerCount=options.subworkerCount, canUseRangeRequests=f.size > 0,
        ))
        task.name = toSafeFilename(f.name or title, fallback="cloud_drive")
        return task
    task.files = []
    for index, f in enumerate(files, start=1):
        task.files.append(TaskFile(index=index, relativePath=toSafeFilename(f.name, fallback=f"file_{index}"),
                                   size=f.size))
        task.addStep(HttpTaskStep(
            stepIndex=index, fileIndex=index, url=f.url, fileSize=f.size,
            headers={**dict(options.headers), **(f.headers or {})},
            clientProfile=options.clientProfile, userAgent=options.userAgent,
            subworkerCount=options.subworkerCount, canUseRangeRequests=f.size > 0,
            filePath="",
        ))
    task.fileSize = sum(f.size for f in files)
    return task


class CloudDriveParser(TaskParser):
    priority = 60

    def match(self, options: TaskOptions) -> bool:
        platform = hostPlatform(options.url)
        if not platform or platform not in SUPPORTED_PLATFORMS:
            return False
        return bool(shareIdOf(platform, options.url))

    def matchPassive(self, options: TaskOptions) -> bool:
        return self.match(options)

    async def parse(self, options: TaskOptions) -> Task:
        link = parseShareText(options.url)
        if link is None:
            raise TaskError("不支持该链接")
        transport = HttpTransport(headers=dict(options.headers) or None)
        try:
            title, files = await resolveShare(transport, link)
        finally:
            transport.close()
        return buildTask(options, title, files)


class CloudDrivePack(FeaturePack):
    packId = "cloud_drive"
    capturedLinks = N("CloudDrivePack", "夸克、UC、蓝奏、123、天翼等网盘分享链接")
    config = cloudDriveConfig
    parsers = [CloudDriveParser]