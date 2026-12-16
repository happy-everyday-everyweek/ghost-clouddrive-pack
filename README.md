# ghost-clouddrive-pack

Ghost-Downloader-3 的云盘分享解析 Feature Pack，移植自 [文析助手（AsterLink）](https://github.com/z7786/wenxi)。

## 支持的网盘

夸克网盘、UC 网盘、迅雷云盘、百度网盘、123 云盘、中国移动云盘、天翼云盘、阿里云盘、蓝奏云、中国联通云盘、115 网盘、城通网盘、小飞机网盘、PikPak、光鸭云盘。

腾讯微云与蓝奏云优享版在文析助手中仅支持个人网盘管理，不提供分享解析，本插件也不包含。

## 安装

把 `cloud_drive_pack` 目录复制到 Ghost-Downloader-3 的 `features/` 目录下，重启应用。设置页会自动出现「云盘解析」分组，可以填写各平台 Cookie 或 Token。

## 使用

在 GD3 的添加任务框粘贴分享链接，可以连同「提取码：xxxx」一起粘贴。解析完成后会生成带文件列表的任务，选择要下载的文件即可。

## 设置项

解析通道：本地解析（内置实现）或规则引擎（预留）。清理临时转存目录：下载完成后清理由本插件创建的临时转存目录。各平台 Cookie 或 Token：登录后从浏览器复制。

## 依赖

需要 Ghost-Downloader-3 ≥ 4.6.2，并依赖内置的 `http_pack` 提供下载步骤。

## 许可

AGPL-3.0，与文析助手保持一致，详见 LICENSE。
