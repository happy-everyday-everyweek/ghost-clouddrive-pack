from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlparse

from app.models.task import TaskError

from .http import HttpTransport
from .links import ShareLink

# 移植自 wenxi lib/data/providers/lanzou_protocol.dart 与 lanzou.dart（AGPL-3.0）
# 仅做静态页面解析，不执行页面脚本

_VAR_PATTERN = re.compile(
    r"""\b([A-Za-z_$][\w$]*)\s*=\s*('(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*")""")
_NUM_VAR_PATTERN = re.compile(
    r"\b(?:var|let|const)\s+([A-Za-z_$][\w$]*)\s*=\s*(\d+)\s*(?:;|,|$)")
_COMMENT_LINE = re.compile(r"//[^\n]*")
_COMMENT_BLOCK = re.compile(r"/\*.*?\*/", re.DOTALL)


def _literal(token: str) -> str | None:
    if len(token) < 2 or token[0] not in "'\"":
        return None
    inner = token[1:-1]
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "r": "\r", "t": "\t"}.get(
        m.group(1), m.group(1)), inner)


def _stripComments(source: str) -> str:
    source = _COMMENT_BLOCK.sub(" ", source)
    return _COMMENT_LINE.sub("", source)


class LanzouPage:
    def __init__(self, source: str):
        self.source = source
        scripts = re.findall(r"<script[^>]*>(.*?)</script>", source, re.DOTALL | re.IGNORECASE)
        self.script = _stripComments("\n".join(scripts))
        self.variables: dict[str, str] = {}
        for match in _VAR_PATTERN.finditer(self.script):
            value = _literal(match.group(2))
            if value:
                self.variables[match.group(1)] = value
        for match in _NUM_VAR_PATTERN.finditer(self.script):
            self.variables.setdefault(match.group(1), match.group(2))

    @property
    def passwordRequired(self) -> bool:
        return bool(re.search(r"\bfunction\s+down_p\s*\(", self.script)
                    or re.search(r'<input[^>]+type=["\']password["\']', self.source))

    @property
    def unavailable(self) -> bool:
        return bool(re.search(r"文件(?:夹)?取消分享了|文件(?:夹)?不存在|文件(?:夹)?已取消分享|来晚了.*取消",
                              self.source))

    @property
    def isFolder(self) -> bool:
        return bool(re.search(
            r"""(?:\burl|['"]url['"])\s*:\s*['"](?:\./|/)?filemoreajax\.php(?:\?[^'"]*)?['"]""",
            self.script))

    @property
    def iframe(self) -> str:
        match = re.search(r'<iframe[^>]+src=["\']([^"\']+)["\']', self.source)
        return match.group(1).strip() if match else ""

    @property
    def ajaxUrls(self) -> list[str]:
        endpoints = []
        for match in re.finditer(
                r"""(?:\burl|['"]url['"])\s*[=:]\s*('(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*")""",
                self.script):
            literal = _literal(match.group(1))
            if literal and re.search(r"(?:^|[./])ajax(?:m|file)?s?\.php$",
                                     urlparse(literal).path) and \
                    re.match(r"^\d+$", _queryParam(literal, "file") or ""):
                endpoints.append(literal)
        return list(dict.fromkeys(endpoints))

    def _properties(self, source: str) -> dict[str, str]:
        result: dict[str, str] = {}
        pattern = re.compile(
            r"""(?:['"]([A-Za-z_$][\w$]*)['"]|([A-Za-z_$][\w$]*))\s*:\s*"""
            r"""('(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|[A-Za-z_$][\w$]*|\d+)""")
        for match in pattern.finditer(source):
            raw = match.group(3)
            resolved = _literal(raw) or self.variables.get(raw)
            if resolved is None and raw.isdigit():
                resolved = raw
            if resolved is not None:
                result[match.group(1) or match.group(2)] = resolved
        return result

    def parameters(self, passcode: str | None = None) -> dict[str, str]:
        objects = []
        for match in re.finditer(r"\bdata\s*:\s*\{([^{}]*)\}", self.script, re.DOTALL):
            fields = self._properties(match.group(1))
            if fields.get("action") == "downprocess":
                objects.append(fields)
        fields = next((o for o in reversed(objects) if o.get("sign")), {})
        sign = fields.get("sign") or self.variables.get("wp_sign", "")
        if not sign or not self.ajaxUrls:
            raise TaskError("蓝奏分享页面格式已变化，请稍后重试")
        if self.passwordRequired:
            if not passcode:
                raise TaskError("此蓝奏分享需要提取码，请填写后重新解析")
            return {"action": "downprocess", "sign": sign, "p": passcode, "kd": "1"}
        ajaxdata = self.variables.get("ajaxdata") or fields.get("signs", "")
        key = fields.get("websignkey") or ajaxdata
        if not key:
            raise TaskError("蓝奏分享页面缺少下载参数，请稍后重试")
        return {
            "action": "downprocess", "sign": sign,
            **({"signs": ajaxdata} if ajaxdata else {}),
            "websignkey": key, "websign": fields.get("websign", ""),
            "kd": "1", "ves": "1",
        }

    @property
    def name(self) -> str:
        patterns = [
            r'<div[^>]*class=["\'][^"\']*n_box_3fn[^"\']*["\'][^>]*>([^<]+)',
            r'<title>([^<]*)</title>',
        ]
        for pattern in patterns:
            match = re.search(pattern, self.source, re.IGNORECASE)
            if match:
                text = match.group(1).strip()
                text = re.sub(r"\s*[-—|]\s*蓝奏(?:云|网盘).*$", "", text, flags=re.IGNORECASE)
                if text and text != "蓝奏云":
                    return text
        return self.variables.get("filename", "")

    @property
    def displaySize(self) -> int:
        match = re.search(r"(?:文件大小|大小)\s*[:：]\s*([0-9]+(?:\.[0-9]+)?)\s*([KMGT]?)(?:i?B)?",
                          self.source, re.IGNORECASE)
        if not match:
            return 0
        return _toSize(float(match.group(1)), match.group(2))


def _queryParam(url: str, key: str) -> str:
    from urllib.parse import parse_qs
    values = parse_qs(urlparse(url).query).get(key)
    return values[0] if values else ""


def _toSize(value: float, unit: str) -> int:
    power = ["", "K", "M", "G", "T"].index(unit.upper() or "") if unit.upper() in \
        ["", "K", "M", "G", "T"] else 0
    return int(value * (1024 ** power))


@dataclass
class LanzouResolved:
    name: str
    jumpUrl: str
    referer: str
    headers: dict[str, str]


async def resolveLanzou(transport: HttpTransport, link: ShareLink) -> LanzouResolved:
    pageResult = await transport.get(link.url)
    if not pageResult.successful:
        raise TaskError("蓝奏分享页面被拦截（HTTP {status}），请稍后重试", status=pageResult.status)
    page = LanzouPage(pageResult.text())
    if page.unavailable:
        raise TaskError("蓝奏文件已取消分享或不存在")
    if page.passwordRequired and not link.passcode:
        raise TaskError("此蓝奏分享需要提取码，请填写后重新解析")
    if page.isFolder:
        raise TaskError("暂不支持蓝奏文件夹分享，请使用文件分享链接")
    downloadPage = page
    referer = link.url
    if not page.passwordRequired and page.iframe:
        frameUrl = urljoin(link.url, page.iframe)
        frameResult = await transport.get(frameUrl, {"Referer": link.url})
        if not frameResult.successful:
            raise TaskError("蓝奏下载页面响应异常（HTTP {status}）", status=frameResult.status)
        downloadPage = LanzouPage(frameResult.text())
        referer = frameUrl
        if downloadPage.unavailable:
            raise TaskError("蓝奏文件已取消分享或不存在")
    fields = downloadPage.parameters(link.passcode)
    ajaxUrl = urljoin(referer, downloadPage.ajaxUrls[0])
    result = await transport.postForm(ajaxUrl, fields, {"Referer": referer,
                                                        "User-Agent": _LANZOU_UA})
    if result.status == 429:
        raise TaskError("蓝奏请求过于频繁，请稍后再试")
    if not result.successful:
        raise TaskError("蓝奏解析服务响应异常（HTTP {status}），请稍后重试", status=result.status)
    data: Any
    try:
        data = result.json()
    except Exception as e:
        raise TaskError("蓝奏返回了验证页面，请稍后重试或在分享页完成验证") from e
    if not isinstance(data, dict) or data.get("zt") != 1:
        info = str(data.get("inf", "")) if isinstance(data, dict) else ""
        if re.search(r"密码|提取码", info):
            raise TaskError("蓝奏提取码错误，请检查后重新解析")
        if re.search(r"不存在|取消|过期|删除", info):
            raise TaskError("蓝奏文件已取消分享或不存在")
        if re.search(r"频繁|次数|稍后", info):
            raise TaskError("蓝奏请求过于频繁，请稍后再试")
        raise TaskError("蓝奏解析失败，请确认分享链接和提取码后重试")
    domain = str(data.get("dom", "")).strip()
    path = str(data.get("url", "")).strip()
    if not domain or not path or path == "0" or path.startswith("/") or "://" in path:
        raise TaskError("蓝奏未返回有效下载地址，请重新解析")
    name = str(data.get("inf") or "").strip()
    if not name or name in {"0", "1", "null", "undefined", "true", "false", "ok", "success"}:
        name = page.name or downloadPage.name
    if not name:
        raise TaskError("蓝奏未返回文件名称，请重新解析")
    origin = f"https://{domain.lstrip('/')}" if not domain.startswith("http") else domain
    return LanzouResolved(
        name=name, jumpUrl=f"{origin.rstrip('/')}/file/{path}",
        referer=urljoin(link.url, "/"), headers={"User-Agent": _LANZOU_UA})


_LANZOU_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")