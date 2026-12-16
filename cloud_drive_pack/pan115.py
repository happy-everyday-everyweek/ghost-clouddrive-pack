from __future__ import annotations

import base64
import json
import secrets
from typing import Any

from app.models.task import TaskError

from .http import HttpTransport
from .links import ShareLink
from .quark_uc import ResolvedFile

# 移植自 wenxi lib/data/providers/pan115.dart 与 pan115_crypto.dart（AGPL-3.0）
# 加密算法源自 SheltonZhu/115driver（MIT）的 m115 线协议

_115_N = int(
    "8686980c0f5a24c4b9d43020cd2c22703ff3f450756529058b1cf88f09b86021"
    "36477198a6e2683149659bd122c33592fdb5ad47944ad1ea4d36c6b172aad633"
    "8c3bb6ac6227502d010993ac967d1aef00f0c8e038de2e4d3bc2ec368af2e9f1"
    "0a6f1eda4f7262f136420c07c331b871bf139f74f3010e3c4fe57df3afb71683", 16)

_SEED = bytes([
    0xf0, 0xe5, 0x69, 0xae, 0xbf, 0xdc, 0xbf, 0x8a, 0x1a, 0x45, 0xe8, 0xbe, 0x7d, 0xa6,
    0x73, 0xb8, 0xde, 0x8f, 0xe7, 0xc4, 0x45, 0xda, 0x86, 0xc4, 0x9b, 0x64, 0x8b, 0x14,
    0x6a, 0xb4, 0xf1, 0xaa, 0x38, 0x01, 0x35, 0x9e, 0x26, 0x69, 0x2c, 0x86, 0x00, 0x6b,
    0x4f, 0xa5, 0x36, 0x34, 0x62, 0xa6, 0x2a, 0x96, 0x68, 0x18, 0xf2, 0x4a, 0xfd, 0xbd,
    0x6b, 0x97, 0x8f, 0x4d, 0x8f, 0x89, 0x13, 0xb7, 0x6c, 0x8e, 0x93, 0xed, 0x0e, 0x0d,
    0x48, 0x3e, 0xd7, 0x2f, 0x88, 0xd8, 0xfe, 0xfe, 0x7e, 0x86, 0x50, 0x95, 0x4f, 0xd1,
    0xeb, 0x83, 0x26, 0x34, 0xdb, 0x66, 0x7b, 0x9c, 0x7e, 0x9d, 0x7a, 0x81, 0x32, 0xea,
    0xb6, 0x33, 0xde, 0x3a, 0xa9, 0x59, 0x34, 0x66, 0x3b, 0xaa, 0xba, 0x81, 0x60, 0x48,
    0xb9, 0xd5, 0x81, 0x9c, 0xf8, 0x6c, 0x84, 0x77, 0xff, 0x54, 0x78, 0x26, 0x5f, 0xbe,
    0xe8, 0x1e, 0x36, 0x9f, 0x34, 0x80, 0x5c, 0x45, 0x2c, 0x9b, 0x76, 0xd5, 0x1b, 0x8f,
    0xcc, 0xc3, 0xb8, 0xf5,
])
_CLIENT = bytes([0x78, 0x06, 0xad, 0x4c, 0x33, 0x86, 0x5d, 0x18, 0x4c, 0x01, 0x3f, 0x46])


def _derive(seed: bytes, size: int) -> bytes:
    return bytes(((seed[i] + _SEED[size * i]) & 255) ^ _SEED[size * (size - i - 1)]
                 for i in range(size))


def _xor(data: bytes, key: bytes) -> bytes:
    mod = len(data) % 4
    return bytes(data[i] ^ key[(i if i < mod else i - mod) % len(key)]
                 for i in range(len(data)))


def _rsa(block: bytes) -> bytes:
    value = int.from_bytes(block, "big")
    if value >= _115_N:
        raise TaskError("115 加密响应无效")
    return pow(value, 65537, _115_N).to_bytes(256, "big")


class Pan115Cipher:
    def __init__(self):
        self.key = secrets.token_bytes(16)

    def encode(self, payload: dict[str, Any]) -> str:
        text = json.dumps(payload, separators=(",", ":")).encode()
        body = bytes(reversed(_xor(_xor(text, _derive(self.key, 4)), _CLIENT)))
        data = self.key + body
        output = bytearray()
        for offset in range(0, len(data), 117):
            part = data[offset:offset + 117]
            padded = bytes([0, 2]) + bytes(secrets.randbelow(255) + 1
                                          for _ in range(125 - len(part))) \
                + bytes([0]) + part
            output.extend(_rsa(padded))
        return base64.b64encode(bytes(output)).decode()

    def decode(self, encoded: str) -> dict:
        raw = base64.b64decode(encoded)
        if not raw or len(raw) % 128:
            raise TaskError("115 加密响应长度无效")
        output = bytearray()
        for offset in range(0, len(raw), 128):
            block = _rsa(raw[offset:offset + 128])
            sep = block.index(0, 2) if 0 in block[2:] else -1
            if block[0] != 0 or block[1] not in (1, 2) or sep < 10:
                raise TaskError("115 加密响应填充无效")
            output.extend(block[sep + 1:])
        if len(output) <= 16:
            raise TaskError("115 下载响应为空")
        body = bytes(reversed(_xor(_xor(bytes(output[16:]),
                                        _derive(bytes(output[:16]), 12)),
                                   _derive(self.key, 4))))
        try:
            result = json.loads(body.decode())
        except Exception as e:
            raise TaskError("115 下载响应无法解密，请重试") from e
        if not isinstance(result, dict):
            raise TaskError("115 下载响应格式无效")
        return result


PAN115_API = "https://webapi.115.com"
PAN115_SHARE_API = "https://115cdn.com/webapi"
PAN115_PRO_API = "https://proapi.115.com"
PAN115_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
PAN115_SHARE_UA = PAN115_UA + " 115Browser/27.0.5.7"


def _headers(cookie: str, ua: str) -> dict[str, str]:
    return {"User-Agent": ua, "Referer": "https://115.com/", "Cookie": cookie}


def _checked(payload: Any, status: int) -> dict:
    if status == 401:
        raise TaskError("115 登录已失效，请重新网页登录")
    if not isinstance(payload, dict):
        raise TaskError("115 返回了无法识别的数据")
    if payload.get("state") is False or payload.get("errno") in (99, 401, 990001):
        message = str(payload.get("error") or payload.get("message") or "")
        if not message or "登录" in message:
            raise TaskError("115 登录已失效，请重新网页登录")
        raise TaskError(message)
    return payload


async def resolvePan115(transport: HttpTransport, link: ShareLink,
                        cookie: str = "") -> tuple[str, list[ResolvedFile]]:
    if not cookie:
        raise TaskError("115 分享解析需要先登录，请在设置中填写 Cookie")
    shareParams = {"share_code": link.shareId, "receive_code": link.passcode}
    snap = await transport.get(f"{PAN115_SHARE_API}/share/snap",
                               _headers(cookie, PAN115_UA),
                               params={**shareParams, "cid": 0, "offset": 0, "limit": 1})
    snapData = _checked(snap.json(), snap.status)
    title = str((snapData.get("data") or {}).get("share_title") or "115 分享")
    listing = await transport.get(f"{PAN115_SHARE_API}/share/snap",
                                  _headers(cookie, PAN115_UA),
                                  params={**shareParams, "cid": 0, "offset": 0, "limit": 200})
    listData = _checked(listing.json(), listing.status).get("data") or {}
    raw = listData.get("list")
    if not isinstance(raw, list):
        raise TaskError("115 分享列表响应不完整")
    cipher = Pan115Cipher()
    resolved: list[ResolvedFile] = []
    for item in raw:
        if str(item.get("fid") or "") == "" or item.get("is_dir"):
            continue
        response = await transport.postForm(
            f"{PAN115_PRO_API}/app/share/downurl",
            {"data": cipher.encode({**shareParams, "file_id": item.get("fid")})},
            _headers(cookie, PAN115_SHARE_UA))
        payload = _checked(response.json(), response.status)
        encoded = str(payload.get("data") or "")
        if not encoded:
            raise TaskError("115 没有返回下载信息")
        info = cipher.decode(encoded)
        url = str(info.get("url") or "")
        if not url:
            raise TaskError("115 没有返回可用下载链接")
        resolved.append(ResolvedFile(
            name=str(item.get("n") or item.get("name") or "file"),
            url=url, size=int(item.get("s") or item.get("size") or 0),
            headers={"User-Agent": PAN115_SHARE_UA, "Referer": "https://115.com/"}))
    return title, resolved