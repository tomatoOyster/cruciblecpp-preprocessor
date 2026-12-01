# CrucibleCpp V3.1.2

发布日期：2026-12-02

本次发布集中修复 GUI 设置持久化、重置缓存和权限问题，并补充外观定制能力。

## Windows GUI

- 新增配色方案：默认青绿、护眼米色、深色护眼、高对比。
- 新增对比度感知的按钮悬停/按下/禁用配色和可读文字颜色。
- 顶部公告与全屏公告字体大小独立设置。
- 新增按钮间距设置，默认 12 px，范围 0–30 px。
- GUI manifest 改为 `requireAdministrator`，启动时请求管理员权限。
- 修复全屏公告没有使用公告字体的问题。
- 修复设置和重置缓存在文件被占用时失败的问题。
- 设置采用 `settings.ini` + HKCU 镜像，带 generation；重置使用注册表标记并在下次启动完成清理。

## CLI

- 新增 `elevate` / `--elevate` 命令，保留原参数并请求 UAC 提权。
- 版本更新为 3.1.2。

## 升级说明

- GUI 启动会弹出 UAC；如果不需要每次提权，请等待后续版本调整。
- CLI 默认不提权，需要时执行 `cruciblecpp-preprocessor.exe elevate ...`。
- 未签名 exe 仍可能触发 SmartScreen；彻底消除需要代码签名或 Microsoft Store 分发。

## 校验

发布资产和 SHA256 见 Release 页面与 `SHA256SUMS.txt`。
