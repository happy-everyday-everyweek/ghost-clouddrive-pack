from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

# 移植自 wenxi lib/domain/links.dart 与 models.dart 的 host 表与提取码规则
# 仅保留分享链接识别所需部分

PLATFORM_HOSTS: dict[str, tuple[str, ...]] = {
    "quark": ("pan.quark.cn",),
    "uc": ("drive.uc.cn", "fast.uc.cn"),
    "xunlei": ("pan.xunlei.com",),
    "baidu": ("pan.baidu.com", "yun.baidu.com"),
    "pan123": ("123pan.com", "www.123pan.com", "123684.com", "123865.com",
               "123912.com", "123pan.cn", "123592.com"),
    "c139": ("caiyun.139.com", "yun.139.com"),
    "tianyi": ("cloud.189.cn",),
    "aliyun": ("www.alipan.com", "www.aliyundrive.com", "alipan.com",
               "aliyundrive.com"),
    "lanzou": ("lanzou.com", "lanzoui.com", "lanzoux.com", "lanzouy.com",
               "lanzouw.com", "lanzouw.com", "lanzn.com", "lanzoup.com",
               "lanzouo.com", "lanzoub.com", "lanzouc.com", "lanzoue.com",
               "lanzouf.com", "lanzoug.com", "lanzouh.com", "lanzoui.com",
               "lanzouj.com", "lanzouk.com", "lanzoul.com", "lanzoum.com",
               "lanzoun.com", "lanzouq.com", "lanzour.com", "lanzous.com",
               "lanzout.com", "lanzouu.com", "lanzouv.com", "lanzouy.com",
               "ilanzou.com"),
    "wopan": ("pan.wo.cn", "wo.cn"),
    "pan115": ("115.com", "115cdn.com", "anxia.com"),
    "ctfile": ("ctfile.com", "545c.com", "ctfile.cn"),
    "feijipan": ("feijipan.com", "cjjdpan.com"),
    "pikpak": ("mypikpak.com", "mypikpak.net", "pikpakdrive.com"),
    "guangya": ("guangyapan.com", "gyprj.com"),
    "weiyun": ("share.weiyun.com", "weiyun.com"),
    "ilanzou": ("www.ilanzou.com", "ilanzou.com"),
    "github": ("github.com",),
}

# 平台名称显示用
PLATFORM_NAMES: dict[str, str] = {
    "quark": "夸克网盘",
    "uc": "UC 网盘",
    "xunlei": "迅雷云盘",
    "baidu": "百度网盘",
    "pan123": "123 云盘",
    "c139": "中国移动云盘",
    "tianyi": "天翼云盘",
    "aliyun": "阿里云盘",
    "lanzou": "蓝奏云",
    "wopan": "中国联通云盘",
    "pan115": "115 网盘",
    "ctfile": "城通网盘",
    "feijipan": "小飞机网盘",
    "pikpak": "PikPak",
    "guangya": "光鸭云盘",
    "weiyun": "腾讯微云",
    "ilanzou": "蓝奏云优享版",
    "github": "GitHub",
}

_HOST_TO_PLATFORM: dict[str, str] = {}
for _platform, _hosts in PLATFORM_HOSTS.items():
    for _host in _hosts:
        _HOST_TO_PLATFORM[_host.removeprefix("www.")] = _platform

# 腾讯微云与蓝奏云优享版在文析助手中仅支持个人网盘管理，不含分享解析
NO_SHARE_PLATFORMS: tuple[str, ...] = ("github", "weiyun", "ilanzou")
SHARE_PLATFORMS: tuple[str, ...] = tuple(
    name for name in PLATFORM_HOSTS if name not in NO_SHARE_PLATFORMS)

# 分享 ID 规则，移植自 links.dart shareId()
_SHARE_ID_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "quark": (re.compile(r"/s/([A-Za-z0-9]+)"),),
    "uc": (re.compile(r"/s/([A-Za-z0-9]+)"),),
    "pan115": (re.compile(r"/s/([A-Za-z0-9]+)"),),
    "xunlei": (re.compile(r"/s/([A-Za-z0-9_-]+)"),),
    "guangya": (re.compile(r"/s/([A-Za-z0-9_-]+)"),),
    "ilanzou": (re.compile(r"/s/([A-Za-z0-9_-]+)"),),
    "pikpak": (re.compile(r"^/s/([A-Za-z0-9_-]+)"),),
    "feijipan": (re.compile(r"^/s/([A-Za-z0-9]{4,64})/?$"),),
    "ctfile": (re.compile(r"^/(f|file|d|dir|s)/([A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*)/?$"),),
    "baidu": (re.compile(r"/s/[A-Za-z0-9_-]([A-Za-z0-9_-]+)"),),
    "tianyi": (re.compile(r"/t/([A-Za-z0-9]+)"),),
    "pan123": (re.compile(r"/(?:s|123pan)/([A-Za-z0-9_-]+)"),),
    "weiyun": (re.compile(r"/(?:s/)?([A-Za-z0-9_-]+)"),),
}

_PASSCODE_LABEL = re.compile(
    r"(?:提取码|访问码|密码|口令|(?<![A-Za-z0-9_])pwd)\s*(?:为|是)?\s*[:：=]?\s*[【\[(（]?\s*([A-Za-z0-9]{1,12})",
    re.IGNORECASE,
)
_PASSCODE_QUERY = re.compile(
    r"[?&](?:pwd|pass|passcode|password)=([A-Za-z0-9]{1,12})", re.IGNORECASE)
_URL_PATTERN = re.compile(
    r"https?://[^\s<>\"'，。；！、【】《》「」“”‘’\u3000\u200b]+", re.IGNORECASE)


@dataclass(frozen=True)
class ShareLink:
    platform: str
    url: str
    shareId: str
    passcode: str = ""

    @property
    def platformName(self) -> str:
        return PLATFORM_NAMES.get(self.platform, self.platform)


def hostPlatform(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    host = host.removeprefix("www.")
    if host in _HOST_TO_PLATFORM:
        return _HOST_TO_PLATFORM[host]
    for suffix, platform in _HOST_TO_PLATFORM.items():
        if host.endswith("." + suffix):
            return platform
    return ""


def _toParts(url: str) -> list:
    from urllib.parse import ParseResult
    parsed = urlparse(url)
    parts = [parsed]
    fragment = parsed.fragment or ""
    if fragment.startswith("/"):
        parts.append(urlparse("https://x" + fragment))
    elif fragment.startswith("?") or "=" in fragment:
        query = fragment[1:] if fragment.startswith("?") else fragment
        parts.append(ParseResult("https", "x", "", "", query, ""))
    return parts


def shareIdOf(platform: str, url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"}:
        return ""
    if platform == "lanzou":
        segments = [s for s in parsed.path.split("/") if s.strip()]
        return segments[-1] if segments else ""
    if platform == "c139":
        return _c139ShareId(url)
    if platform == "aliyun":
        for pattern in (re.compile(r"/s/([A-Za-z0-9]+)"),):
            match = pattern.search(parsed.path)
            if match:
                return match.group(1)
        return ""
    if platform == "wopan":
        query = parse_qs(parsed.query)
        for key in ("surl", "shareId"):
            if query.get(key):
                return query[key][0]
        match = re.search(r"/s/([A-Za-z0-9_-]+)", parsed.path)
        return match.group(1) if match else ""
    if platform == "baidu":
        query = parse_qs(parsed.query)
        if query.get("surl"):
            return query["surl"][0]
    if platform == "pan123":
        query = parse_qs(parsed.query)
        if query.get("sk"):
            return query["sk"][0]
    if platform == "tianyi":
        if parsed.path == "/web/share":
            query = parse_qs(parsed.query)
            if query.get("code"):
                return query["code"][0]
        query = parse_qs(parsed.query)
        if query.get("code"):
            return query["code"][0]
    if platform == "pikpak":
        for part in _toParts(url):
            match = re.search(r"^/s/([A-Za-z0-9_-]+)", part.path)
            if match:
                return match.group(1)
        return ""
    if platform == "feijipan":
        direct = re.match(r"^/s/([A-Za-z0-9]{4,64})/?$", parsed.path)
        if direct:
            return direct.group(1)
        if parsed.path in ("", "/") and parsed.fragment.startswith("/"):
            match = re.match(r"^/s/([A-Za-z0-9]{4,64})/?$", parsed.fragment)
            if match:
                return match.group(1)
        return ""
    if platform == "ctfile":
        for part in reversed(_toParts(url)):
            match = re.match(
                r"^/(f|file|d|dir|s)/([A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*)/?$",
                part.path)
            if match:
                return f"{match.group(1)}/{match.group(2)}"
        return ""
    if platform == "weiyun":
        if parsed.hostname != "share.weiyun.com":
            return ""
        match = re.match(r"/(?:s/)?([A-Za-z0-9_-]+)", parsed.path)
        return match.group(1) if match else ""
    for pattern in _SHARE_ID_PATTERNS.get(platform, ()):
        for part in _toParts(url):
            match = pattern.search(part.path)
            if match:
                return match.group(match.lastindex or 1)
    return ""


def _c139ShareId(url: str) -> str:
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    if query.get("linkCode"):
        return query["linkCode"][0]
    for pattern in (re.compile(r"/w/i/([A-Za-z0-9_-]+)"),
                    re.compile(r"/w/([A-Za-z0-9]+)")):
        match = pattern.search(parsed.path)
        if match:
            return match.group(1)
    if parsed.path.endswith("/m/i"):
        match = re.match(r"^([A-Za-z0-9]+)(?:&|$)", parsed.query)
        if match:
            return match.group(1)
    if query.get("linkID"):
        return query["linkID"][0]
    last = re.search(r"/([A-Za-z0-9]+)$", parsed.path)
    return last.group(1) if last else ""


def passcodeFromUrl(url: str) -> str:
    match = _PASSCODE_QUERY.search(url)
    if match:
        return match.group(1)
    # 片段里的 pwd/pass/passcode/password，或 4 位短码（小飞机、城通、天翼的常见形式）
    parsed = urlparse(url)
    fragment = (parsed.fragment or "").strip()
    if not fragment:
        return ""
    fragmentQuery = fragment.split("?", 1)[1] if "?" in fragment else fragment
    match = _PASSCODE_QUERY.search("?" + fragmentQuery)
    if match:
        return match.group(1)
    return fragment if re.fullmatch(r"[A-Za-z0-9]{4}", fragment) else ""


def parseShareText(text: str) -> ShareLink | None:
    """从分享文案中提取第一条受支持的分享链接与提取码。"""
    urls = _URL_PATTERN.findall(text or "")
    for raw in urls:
        url = raw.rstrip(".,;:!?)]}，。；：！？）】》」")
        platform = hostPlatform(url)
        if not platform or platform == "github":
            continue
        shareId = shareIdOf(platform, url)
        if not shareId:
            continue
        passcode = passcodeFromUrl(url)
        if not passcode:
            labels = _PASSCODE_LABEL.findall(text)
            if labels:
                passcode = labels[0]
        return ShareLink(platform, url, shareId, passcode)
    return None


def supportedPlatforms() -> tuple[str, ...]:
    return tuple(PLATFORM_HOSTS)
