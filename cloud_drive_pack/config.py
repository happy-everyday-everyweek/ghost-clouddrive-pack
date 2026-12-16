from __future__ import annotations

from typing import TYPE_CHECKING

from app.config.cfg import BoolValidator, ConfigItem, OptionsValidator
from app.models.pack import PackConfig

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget
    from app.view.components.setting_card_group import CollapsibleSettingCardGroup

# 解析通道：native 为本地移植实现，rule 为文析助手规则引擎（需规则包）
CHANNEL_NATIVE = "native"
CHANNEL_RULE = "rule"
CHANNEL_LABELS = ["本地解析", "规则引擎"]


class CloudDriveConfig(PackConfig):
    channel = ConfigItem("CloudDrive", "Channel", CHANNEL_NATIVE,
                         OptionsValidator([CHANNEL_NATIVE, CHANNEL_RULE]))
    quarkCookie = ConfigItem("CloudDrive", "QuarkCookie", "")
    ucCookie = ConfigItem("CloudDrive", "UcCookie", "")
    baiduCookie = ConfigItem("CloudDrive", "BaiduCookie", "")
    aliyunCookie = ConfigItem("CloudDrive", "AliyunCookie", "")
    xunleiCookie = ConfigItem("CloudDrive", "XunleiCookie", "")
    pan115Cookie = ConfigItem("CloudDrive", "Pan115Cookie", "")
    pan123Token = ConfigItem("CloudDrive", "Pan123Token", "")
    tianyiCookie = ConfigItem("CloudDrive", "TianyiCookie", "")
    c139Cookie = ConfigItem("CloudDrive", "C139Cookie", "")
    wopanCookie = ConfigItem("CloudDrive", "WopanCookie", "")
    feijipanCookie = ConfigItem("CloudDrive", "FeijipanCookie", "")
    ctfileCookie = ConfigItem("CloudDrive", "CtfileCookie", "")
    pikpakCookie = ConfigItem("CloudDrive", "PikpakCookie", "")
    guangyaCookie = ConfigItem("CloudDrive", "GuangyaCookie", "")
    shouldCleanupTransfer = ConfigItem("CloudDrive", "ShouldCleanupTransfer", True,
                                       BoolValidator())

    def settingGroups(self, parent: QWidget) -> list[CollapsibleSettingCardGroup]:
        from qfluentwidgets import ComboBoxSettingCard, FluentIcon, SwitchSettingCard
        from app.view.components.setting_card_group import CollapsibleSettingCardGroup
        from app.view.components.setting_cards import LineEditSettingCard

        group = CollapsibleSettingCardGroup(self.tr("云盘解析"), "cloudDrive", parent)
        group.addSettingCards([
            ComboBoxSettingCard(
                self.channel, FluentIcon.CLOUD, self.tr("解析通道"),
                self.tr("本地解析使用内置实现，规则引擎使用文析助手规则"),
                texts=[self.tr(x) for x in CHANNEL_LABELS], parent=group),
            SwitchSettingCard(
                FluentIcon.DELETE, self.tr("清理临时转存目录"),
                self.tr("下载完成后删除转存到个人网盘的临时目录"),
                self.shouldCleanupTransfer, parent=group),
        ])
        for item, title in (
            (self.quarkCookie, self.tr("夸克网盘 Cookie")),
            (self.ucCookie, self.tr("UC 网盘 Cookie")),
            (self.baiduCookie, self.tr("百度网盘 Cookie")),
            (self.aliyunCookie, self.tr("阿里云盘 Cookie")),
            (self.xunleiCookie, self.tr("迅雷云盘 Token")),
            (self.pan115Cookie, self.tr("115 网盘 Cookie")),
            (self.pan123Token, self.tr("123 云盘 Token")),
            (self.tianyiCookie, self.tr("天翼云盘 Cookie")),
            (self.c139Cookie, self.tr("中国移动云盘 Cookie")),
            (self.wopanCookie, self.tr("中国联通云盘 Cookie")),
            (self.feijipanCookie, self.tr("小飞机网盘 Cookie")),
            (self.ctfileCookie, self.tr("城通网盘 Cookie")),
            (self.pikpakCookie, self.tr("PikPak Cookie")),
            (self.guangyaCookie, self.tr("光鸭云盘 Token")),
        ):
            group.addSettingCard(LineEditSettingCard(
                FluentIcon.CERTIFICATE, title,
                self.tr("登录后从浏览器复制，用于需要账号的下载与转存"),
                item, group, isPassword=True))
        return [group]


cloudDriveConfig = CloudDriveConfig()
