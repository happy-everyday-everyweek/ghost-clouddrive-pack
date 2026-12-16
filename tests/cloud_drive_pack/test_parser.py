from __future__ import annotations

import asyncio
import sys
import types

import pytest


def _ensureAppStub():
    """在 GD3 应用环境外运行测试时，为 app.models.task 提供最小 TaskError。"""
    try:
        import app.models.task  # noqa: F401
        return
    except Exception:
        pass

    appPkg = types.ModuleType("app")
    modelsPkg = types.ModuleType("app.models")
    taskModule = types.ModuleType("app.models.task")

    class TaskError(Exception):
        def __init__(self, message: str, **params):
            super().__init__(message)
            self.message = message
            self.params = params

        def __str__(self) -> str:
            return self.message.format_map(self.params) if self.params else self.message

    taskModule.TaskError = TaskError
    appPkg.models = modelsPkg
    modelsPkg.task = taskModule
    sys.modules.setdefault("app", appPkg)
    sys.modules.setdefault("app.models", modelsPkg)
    sys.modules.setdefault("app.models.task", taskModule)


_ensureAppStub()

from cloud_drive_pack.http import HttpResult  # noqa: E402
from cloud_drive_pack.lanzou import LanzouPage  # noqa: E402
from cloud_drive_pack.links import parseShareText  # noqa: E402
from cloud_drive_pack.quark_uc import QuarkUcClient, listShare, openShare  # noqa: E402


class FakeTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    async def get(self, url, headers=None, params=None):
        self.requests.append(("GET", url, params))
        return self.responses.pop(0) if self.responses else HttpResult(404, b"{}")

    async def postJson(self, url, payload, headers=None):
        self.requests.append(("POST", url, payload))
        return self.responses.pop(0) if self.responses else HttpResult(404, b"{}")

    async def postForm(self, url, payload, headers=None):
        self.requests.append(("FORM", url, payload))
        return self.responses.pop(0) if self.responses else HttpResult(404, b"{}")

    def close(self):
        pass


def _json(status, payload):
    import json
    return HttpResult(status, json.dumps(payload).encode())


def test_quark_open_share_and_list():
    transport = FakeTransport([
        _json(200, {"status": 200, "code": 0, "data": {"stoken": "tok", "title": "我的分享"}}),
        _json(200, {"status": 200, "code": 0, "data": {
            "list": [{"fid": "f1", "file_name": "movie.mp4", "size": 100,
                      "dir": False, "share_fid_token": "ft1"}]}}),
    ])
    client = QuarkUcClient(transport, True, "cookie=1")
    link = parseShareText("https://pan.quark.cn/s/abc123?pwd=ab12")
    session = asyncio.run(openShare(client, link))
    assert session["title"] == "我的分享"
    assert session["stoken"] == "tok"
    files = asyncio.run(listShare(client, session))
    assert files == [{"fid": "f1", "name": "movie.mp4", "size": 100,
                      "isDirectory": False, "token": "ft1", "parentId": ""}]


def test_quark_open_share_requires_passcode():
    transport = FakeTransport([_json(200, {"status": 200, "code": 0, "data": {}})])
    client = QuarkUcClient(transport, True, "")
    link = parseShareText("https://pan.quark.cn/s/abc123")
    with pytest.raises(Exception) as info:
        asyncio.run(openShare(client, link))
    assert "提取码" in str(info.value)


def test_lanzou_page_detects_password_and_ajax():
    html = (
        "<html><body><div class='n_box_3fn'>测试文件.zip</div>"
        "<script>function down_p(){}\n"
        "var ajaxdata='key123';var wp_sign='sign456';\n"
        "var url = './ajaxm.php?file=12345';\n"
        "</script></body></html>")
    page = LanzouPage(html)
    assert page.passwordRequired
    assert page.name == "测试文件.zip"
    assert page.ajaxUrls == ["./ajaxm.php?file=12345"]
    params = page.parameters("ab12")
    assert params == {"action": "downprocess", "sign": "sign456", "p": "ab12", "kd": "1"}


def test_lanzou_page_without_password_uses_websignkey():
    html = (
        "<html><body><div class='n_box_3fn'>文件.bin</div>"
        "<script>var url='/ajax.php?file=999';\n"
        "var data:{action:'downprocess',sign:'s1',websignkey:'wk'};"
        "</script></body></html>")
    page = LanzouPage(html)
    assert not page.passwordRequired
    params = page.parameters()
    assert params["websignkey"] == "wk"
    assert params["sign"] == "s1"