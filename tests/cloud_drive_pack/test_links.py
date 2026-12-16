from __future__ import annotations

import pytest

from cloud_drive_pack.links import (
    PLATFORM_NAMES, SHARE_PLATFORMS, hostPlatform, parseShareText,
    passcodeFromUrl, shareIdOf, supportedPlatforms,
)


@pytest.mark.parametrize(("url", "platform", "shareId"), [
    ("https://pan.quark.cn/s/abc123def456", "quark", "abc123def456"),
    ("https://drive.uc.cn/s/9f8e7d6c", "uc", "9f8e7d6c"),
    ("https://pan.xunlei.com/s/VNabc_123-xy", "xunlei", "VNabc_123-xy"),
    ("https://pan.baidu.com/s/1AbCdEfG", "baidu", "AbCdEfG"),
    ("https://www.123pan.com/s/abcd1234", "pan123", "abcd1234"),
    ("https://yun.139.com/w/i/AbCdEf", "c139", "AbCdEf"),
    ("https://cloud.189.cn/t/abcdef123", "tianyi", "abcdef123"),
    ("https://www.alipan.com/s/abc123xyz", "aliyun", "abc123xyz"),
    ("https://www.lanzoui.com/iAbCd1234", "lanzou", "iAbCd1234"),
    ("https://pan.wo.cn/s/shareABC", "wopan", "shareABC"),
    ("https://115.com/s/swabc123", "pan115", "swabc123"),
    ("https://www.ctfile.com/f/1234567-abcdef", "ctfile", "f/1234567-abcdef"),
    ("https://www.feijipan.com/s/abc12345", "feijipan", "abc12345"),
    ("https://mypikpak.com/s/VNabc123", "pikpak", "VNabc123"),
    ("https://www.guangyapan.com/s/abc123XY", "guangya", "abc123XY"),
])
def test_hostPlatform_and_shareIdOf(url, platform, shareId):
    assert hostPlatform(url) == platform
    assert shareIdOf(platform, url) == shareId


@pytest.mark.parametrize("url", [
    "https://pan.quark.cn/s/abc?pwd=abcd",
    "https://pan.baidu.com/s/1AbCdEfG?passcode=xy12",
    "https://www.feijipan.com/s/abcd1234#ab12",
])
def test_passcodeFromUrl(url):
    assert passcodeFromUrl(url) in {"abcd", "xy12", "ab12"}


def test_parseShareText_extracts_label_passcode():
    text = "链接：https://pan.quark.cn/s/abc123def456 提取码：abcd"
    link = parseShareText(text)
    assert link is not None
    assert link.platform == "quark"
    assert link.shareId == "abc123def456"
    assert link.passcode == "abcd"


def test_parseShareText_keeps_embedded_passcode():
    link = parseShareText("https://pan.baidu.com/s/1AbCdEfG?pwd=xy12")
    assert link is not None
    assert link.passcode == "xy12"


def test_parseShareText_ignores_unsupported():
    assert parseShareText("https://example.com/?a=1") is None
    assert parseShareText("not a url") is None


def test_share_platforms_excludes_non_share():
    assert "github" not in SHARE_PLATFORMS
    assert "weiyun" not in SHARE_PLATFORMS
    assert "ilanzou" not in SHARE_PLATFORMS
    assert set(SHARE_PLATFORMS) <= set(PLATFORM_NAMES)
    assert set(supportedPlatforms()) == set(PLATFORM_NAMES)
