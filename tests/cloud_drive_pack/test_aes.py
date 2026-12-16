from __future__ import annotations

from cloud_drive_pack import aes


def test_aes128_known_vector():
    key = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
    plain = bytes.fromhex("00112233445566778899aabbccddeeff")
    rounds = aes._expand(key)
    assert aes._encryptBlock(plain, rounds).hex() == "69c4e0d86a7b0430d8cdb78070b4c55a"
    assert aes._decryptBlock(bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a"), rounds) == plain


def test_ecb_roundtrip():
    key = b"dingHao-disk-app"
    for text in (b"", b"short", b"x" * 15, b"y" * 16, b"z" * 33, "中文测试".encode()):
        cipher = aes.encryptEcb(text, key)
        assert len(cipher) % 16 == 0
        assert aes.decryptEcb(cipher, key) == text


def test_cbc_roundtrip():
    key = b"PVGDwmcvfs1uV3d1"
    iv = b"0123456789abcdef"
    for text in (b"", b"abc", b"x" * 31, "移动云盘分享".encode()):
        cipher = aes.encryptCbc(text, key, iv)
        assert len(cipher) % 16 == 0
        assert aes.decryptCbc(cipher, key, iv) == text
