from __future__ import annotations

import json as jsonlib
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

if TYPE_CHECKING:
    import wreq

DEFAULT_TIMEOUT = 30


def _taskError(message: str, **params):
    from app.models.task import TaskError
    return TaskError(message, **params)


@dataclass
class HttpResult:
    status: int
    body: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)

    @property
    def successful(self) -> bool:
        return 200 <= self.status < 300

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        try:
            return jsonlib.loads(self.body)
        except Exception as e:
            raise _taskError("解析服务返回了无法识别的数据") from e


class HttpTransport:
    """基于 GD3 客户端（wreq）的简单请求封装，便于测试时替换。"""

    def __init__(self, headers: dict[str, str] | None = None, timeout: int = DEFAULT_TIMEOUT):
        self._client: wreq.Client | None = None
        self._headers = dict(headers or {})
        self._timeout = timeout

    def client(self) -> "wreq.Client":
        if self._client is None:
            from app.client import buildClient
            self._client = buildClient(headers=self._headers or None, timeout=self._timeout)
        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    async def get(self, url: str, headers: dict[str, str] | None = None,
                  params: dict[str, Any] | None = None) -> HttpResult:
        if params:
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}{urlencode({k: v for k, v in params.items() if v is not None})}"
        return await self._request("GET", url, headers=headers)

    async def postJson(self, url: str, payload: Any, headers: dict[str, str] | None = None) -> HttpResult:
        merged = {"content-type": "application/json;charset=UTF-8", **(headers or {})}
        return await self._request("POST", url, headers=merged,
                                   body=jsonlib.dumps(payload).encode())

    async def postForm(self, url: str, payload: dict[str, Any],
                       headers: dict[str, str] | None = None) -> HttpResult:
        merged = {"content-type": "application/x-www-form-urlencoded", **(headers or {})}
        return await self._request("POST", url, headers=merged,
                                   body=urlencode(payload).encode())

    async def _request(self, method: str, url: str, headers: dict[str, str] | None = None,
                       body: bytes | None = None) -> HttpResult:
        client = self.client()
        requestHeaders = dict(headers or {})
        if method == "GET":
            response = await client.get(url, headers=requestHeaders or None)
        else:
            response = await client.request(method, url, headers=requestHeaders or None,
                                            body=body)
        try:
            status = response.status.as_int()
            raw = await response.bytes()
            responseHeaders = {bytes(k).decode().lower(): bytes(v).decode()
                               for k, v in response.headers}
            return HttpResult(status, raw, responseHeaders)
        finally:
            response.close()


def requireJson(result: HttpResult) -> Any:
    if not result.successful:
        raise _taskError("解析服务响应异常（HTTP {status}）", status=result.status)
    return result.json()