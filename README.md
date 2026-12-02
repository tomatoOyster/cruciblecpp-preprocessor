# CrucibleCpp Preprocessor

<p align="center">
  <a href="https://github.com/tomatoOyster/cruciblecpp-preprocessor/releases/tag/v3.1.4"><img alt="Release v3.1.4" src="https://img.shields.io/github/v/release/tomatoOyster/cruciblecpp-preprocessor?color=087f78&amp;label=release"></a>
  <a href="LICENSE"><img alt="License: CC BY-NC 4.0" src="https://img.shields.io/badge/license-CC%20BY--NC%204.0-087f78.svg"></a>
  <a href="LICENSE-MIT"><img alt="Legacy license: MIT" src="https://img.shields.io/badge/legacy%20license-MIT-087f78.svg"></a>
  <a href="https://hfsdr.cn"><img alt="Website hfsdr.cn" src="https://img.shields.io/badge/website-hfsdr.cn-087f78.svg"></a>
  <a href="https://github.com/tomatoOyster/cruciblecpp-vscode"><img alt="VS Code extension" src="https://img.shields.io/badge/VS%20Code-extension-087f78.svg"></a>
</p>

<p align="center">
  <img alt="Windows x64" src="https://img.shields.io/badge/platform-Windows%20x64-073b3a.svg">
  <img alt="GCC 13 / 14 / 15" src="https://img.shields.io/badge/GCC-13%20%7C%2014%20%7C%2015-073b3a.svg">
  <img alt="C++20" src="https://img.shields.io/badge/C%2B%2B-20-073b3a.svg">
  <img alt="No runtime dependencies" src="https://img.shields.io/badge/dependencies-0-073b3a.svg">
</p>

> **V3.1.4** — Windows x64 独立 C++ 预处理器，同时提供 CLI 和原生 Windows GUI；自动发现 PATH 中的 GCC 头文件目录，直接替代 `g++ -E` 的预处理步骤。
>
> [下载 V3.1.4](https://github.com/tomatoOyster/cruciblecpp-preprocessor/releases/tag/v3.1.4) · [GUI Windows x64](https://github.com/tomatoOyster/cruciblecpp-preprocessor/releases/download/v3.1.4/cruciblecpp-preprocessor-v3.1.4-win64-gui.zip) · [Changelog](CHANGELOG.md) · [License](LICENSE)
>
> 官网：[hfsdr.cn](https://hfsdr.cn) · [官网源码（MIT）](https://github.com/tomatoOyster/cruciblecpp-website)

一个用 C++20 实现的独立 C++ 预处理器，提供两个独立前端：

- `cruciblecpp-preprocessor.exe`：CLI，适合脚本、构建系统和编辑器集成
- `cruciblecpp-gui.exe`：原生 Windows GUI，适合日常交互式使用；启动时需要管理员权限（UAC）
- CLI 需要提权时使用：`cruciblecpp-preprocessor.exe elevate` 或 `--elevate`

两个前端共用同一套 `cpp_preproc` 核心，输出和诊断语义一致。兼容矩阵锁定为：

> **Windows x64 + MinGW-w64 UCRT64 + GCC 15.2.0 + GCC 13/14/15 的 C++11 / C++14 / C++17 / C++20**

它读取一个源文件，完成翻译阶段 1–4（文件读取、续行、预处理 token 化、预处理指令与宏展开），输出可交给该 GCC 继续编译的 `.i` 文本。

## 目录

- [Windows GUI（正式版）](#windows-gui正式版)
- [官方 VS Code 插件](#官方-vs-code-插件)
- [预编译头（PCH）](#预编译头pch)
- [功能](#功能)
- [目录结构](#目录结构)
- [构建](#构建)
- [使用](#使用)
- [CMake 依赖图集成](#cmake-依赖图集成)
- [设计说明](#设计说明)
- [测试](#测试)
- [已知限制](#已知限制)
- [许可证](#许可证)
- [示例](#示例)

---

## Windows GUI（正式版）

从 **V3.1.0** 起，Windows GUI 作为正式组件发布，不再是预览功能。它和 CLI 共用同一个 `cpp_preproc` 核心，不需要安装 Qt、WebView2、Electron、Dear ImGui、Scintilla 或 JSON 库。

![CrucibleCpp Windows GUI](docs/gui-main.png)

```text
cruciblecpp-preprocessor.exe   命令行版本
cruciblecpp-gui.exe            原生 Win32 GUI
```

### 下载

- [GUI Windows x64 压缩包](https://github.com/tomatoOyster/cruciblecpp-preprocessor/releases/download/v3.1.4/cruciblecpp-preprocessor-v3.1.4-win64-gui.zip)
- [GUI 独立 exe](https://github.com/tomatoOyster/cruciblecpp-preprocessor/releases/download/v3.1.4/cruciblecpp-gui.exe)
- [CLI Windows x64 压缩包](https://github.com/tomatoOyster/cruciblecpp-preprocessor/releases/download/v3.1.4/cruciblecpp-preprocessor-v3.1.4-win64.zip)

### GUI 功能

- 选择源文件和输出 `.i`，两者必须显式选择；为空时点击“预处理”会提示“请先选择目录”。
- 自动检测 PATH 中的 GCC，也可以手动指定 `g++.exe`。
- 选择 C++11 / C++14 / C++17 / C++20。
- 在工作线程中执行预处理，不阻塞界面；支持取消。
- 只读输出查看器，显示 `.i` 内容和结构化诊断。
- 选项对话框：
  - Include 目录
  - 宏定义
  - PCH 策略：ignore / warn / error / report
  - 输出行标记
  - 保留注释
- 将当前输出与 `g++ -E` 对比；对比时忽略行标记和空行，差异显示在诊断区。
- 把 `.i` 直接交给 GCC 编译为 `.exe`，编译错误和退出码显示在诊断区。
- 复制等价的 CLI 命令，便于把 GUI 操作迁移到脚本。
- 拖放源文件到窗口。
- 记住 GCC、C++ 标准和选项设置；源文件/输出路径每次都从空白开始。
- 自绘按钮、悬停动画、DPI 和窗口尺寸自适应的输出/诊断布局。
- 设置：每次启动展示公告（默认开启）；显示或隐藏“对比 g++ -E”按钮（默认开启）；重置本地缓存。
- 外观设置：12 个 UI 颜色块可单独或 Ctrl 多选改色，使用系统全功能调色盘；界面、代码、顶部公告、全屏公告字体大小，以及字间距、按钮间距；设置窗口全屏模式。
- 颜色和字体设置保存在 `settings.ini`，并镜像到注册表，重启后保留。
- 启动时从 `https://hfsdr.cn/announcement.ini` 异步拉取公告，顶部卡片展示；可在设置中选择每次启动都展示，或关闭后仅在公告 ID 变化时展示，并支持展开全屏阅读。

### 设置与重置本地缓存

GUI 在下面两处保存同一份状态（设置、用户协议、启动次数和公告已读状态）：

```text
%APPDATA%\CrucibleCpp\settings.ini
HKEY_CURRENT_USER\Software\CrucibleCpp\Settings
```

两份存储都带有递增的版本号，读取时采用较新的一份；任一侧写入失败都不会让旧设置复活。

设置窗口提供“重置本地缓存”，点击后二次确认，确认后清空上述两份存储并退出。重置先写入 `reset.pending` 标记，再执行删除；即使中途崩溃或个别文件被占用，下次启动也会继续完成清理。清空后下次启动重新展示用户协议并使用默认设置。

GUI 已通过 manifest 固定为管理员权限启动。CLI 默认普通权限，只有显式执行 `elevate` / `--elevate` 才重新以管理员身份启动。

如果启动时提示无法写入设置缓存，或重置提示权限不足，请先检查安全软件（如火绒、联想电脑管家等）是否拦截了本程序对 `%APPDATA%` 和 `HKEY_CURRENT_USER\Software\CrucibleCpp` 的访问，并把 `cruciblecpp-gui.exe` 加入信任列表。

### 自动更新

GUI 启动后并行检查 GitHub 与 `hfsdr.cn` 两个更新源，选择响应更快的有效源。发现新版本时弹出正方形“发现新版本”窗口，显示当前版本、最新版本和更新说明；点击“更新”后自动下载 **GUI + CLI 两个 exe**、分别校验 SHA-256、创建临时更新器、等待主程序退出、替换两个 exe 并重启。

- 设置中可关闭“开启自动版本检查”，默认开启
- 右上角有关闭按钮
- 下载显示总进度
- 校验失败会删除无效文件并要求重试
- 更新过程需要 GUI 已有的管理员权限
- 更新失败会保留旧版本并重启

### 强制版本控制

管理后台的“版本控制”页面可以写入服务器 `updates/policy.ini`：

- 强制更新开关
- 目标版本 / 最低版本
- GUI 和 CLI 下载地址及 SHA-256
- 强制提示文字

客户端每次启动都会读取该策略。强制更新开启且版本不匹配时，会弹出不可跳过的“必须更新版本”窗口；只能立即更新或退出程序，且不受“开启自动版本检查”设置影响。

### 用户名与随机 ID

设置中的“身份与用户名”区域可以查看只读随机 ID、设置用户名，或提交更换随机 ID 的申请。

- 随机 ID 与设备绑定，客户端不能直接修改
- 设备绑定使用 Windows MachineGuid 的 SHA-256 哈希，不上传原始机器码
- 用户名 2-24 位，支持中文、字母、数字、下划线和短横线，全局不可重复
- 用户名每天只能修改一次，重复保存当前用户名不算修改
- 更换随机 ID 每天只能申请一次
- 管理后台可以查看所有用户名和更换申请
- 管理员同意后由服务端生成新的随机 ID，客户端下次启动自动同步
### 封禁与申诉

管理后台可以按用户设置封禁范围（仅 GUI / GUI+CLI）、解封时间和原因，也可以强制修改用户名。被封禁的 GUI 启动后显示原因和解封时间，并提供申诉入口；管理员在“封禁申诉”页面同意后立即解封。CLI 会在启动时检查仅 GUI+CLI 的封禁并退出。

### 匿名使用统计

GUI 和 CLI 会向 `https://hfsdr.cn/api/telemetry` 发送匿名使用统计：

- 随机匿名安装 ID
- 启动事件
- 成功预处理事件
- 版本
- 平台
- 前端类型（GUI / CLI）

不会上传源码、文件路径、文件名、GCC 路径、Include 目录或宏定义。匿名 ID 保存在 HKCU 的 `Software\CrucibleCpp\Telemetry`；重置本地缓存后会生成新的 ID。

统计后台：

```text
https://hfsdr.cn/admin/
```

需要密码访问，显示最近 5 分钟在线用户、累计用户、启动次数和预处理次数。

### 意见反馈

设置 → 颜色与调色盘下方提供“意见反馈”下拉区，可直接输入内容并点击“提交反馈”，不需要跳转网页或使用邮箱。

反馈会连同匿名安装 ID、版本和平台提交到 `https://hfsdr.cn/api/feedback`，保存在管理后台的“意见反馈”区域；不会附加源码、文件路径或文件名。

管理后台源码（不含密码配置、数据库和日志）：

```text
https://hfsdr.cn/downloads/cruciblecpp-admin-source.zip
```

### GUI 公告

公告文件位于服务器：

```text
/www/wwwroot/hfsdr.cn/announcement.ini
```

格式：

```ini
[announcement]
enabled=1
id=20261126-gui-announcement-1
title=CrucibleCpp GUI 公告
body=公告内容。
link=https://github.com/tomatoOyster/cruciblecpp-preprocessor/releases
link_text=查看 Release
```

- `enabled=0` 关闭公告
- 默认每次启动都会显示公告；在设置中关闭“每次启动展示公告”后，手动关闭会记住当前公告 ID，只有 ID 变化时才再次显示
- `body` 支持 `\n` 换行
- 公告较长时可点击“展开全屏”阅读
- 公告请求失败时静默忽略，不影响预处理

### 典型流程

```text
选择源文件
  → 选择输出 .i
  → 自动检测 GCC
  → 选择 C++ 标准
  → 预处理
  → 查看输出/诊断
  → 对比 g++ -E 或编译 .i
```

“对比 g++ -E”和“编译 .i”都使用 GUI 当前选择的 GCC 路径和 C++ 标准，不需要额外配置。

### 命令行启动

GUI 也支持无交互启动，便于脚本和自动化测试：

```powershell
cruciblecpp-gui.exe --input src\main.cpp --output build\main.i --run
```

可选参数：

```text
--input <file>     源文件
--output <file>    输出 .i
--gcc <g++.exe>    指定 GCC
--run              启动后立即预处理
```

### 构建

```powershell
cmake -S . -B build -G "MinGW Makefiles" -DCMAKE_BUILD_TYPE=Release
cmake --build build --target cruciblecpp-gui
```

### 设计边界

- GUI 仅支持 Windows x64。
- 预处理核心只支持 GCC 13 / 14 / 15，不支持 Clang/MSVC。
- GUI 和 CLI 的输出语义一致；GUI 不绕过预处理器，也不使用另一套实现。
- 输出查看器当前使用原生只读 Edit 控件；超大文件会按显示上限截断预览，但完整 `.i` 仍写入磁盘。

## 官方 VS Code 插件

官方插件：**[CrucibleCpp for VS Code](https://github.com/tomatoOyster/cruciblecpp-vscode)**

- 下载 VSIX：[GitHub Releases](https://github.com/tomatoOyster/cruciblecpp-vscode/releases/latest)
- 功能：预处理当前文件、只读 `.i` 预览、Problems 诊断、保存 `.i`、与 `g++ -E` diff、读取 `compile_commands.json`、查看 GCC include 路径。
- 安装：从 Release 下载 `.vsix` 后执行
  ```powershell
  code --install-extension path\to\cruciblecpp-vscode-0.5.0.vsix
  ```
- 插件需要本仓库构建的 `cruciblecpp-preprocessor.exe`；如果不在工作区 `build`/`bin` 中，在 VS Code 设置里配置 `cruciblecpp.executable`。
- 宏动画和 include 图需要 CrucibleCpp **2.2.0** 或更新版本；PCH 策略设置需要 **2.3.0** 或更新版本。

## 预编译头（PCH）

GCC 的 `g++ -E` **不会使用** `.gch`；PCH 只在真正编译时使用。因此本预处理器对 PCH 的语义是：

- 默认忽略 `<header>.gch`，读取头文件源码并正常预处理。
- 不解析 GCC 的二进制 PCH 格式；该格式与 GCC 版本、目标平台和选项绑定。
- 如果只有 `.gch` 而没有头文件源码，会明确报错，行为与 `g++ -E` 一致。
- `-include` 强制包含的 `cmake_pch.hxx` 也按源码处理，兼容 CMake 的 PCH 布局。
- `.gch` 不会进入 depfile、include 图或宏 trace。

PCH 诊断策略：

```text
--pch=ignore    默认，静默忽略
--pch=warn      发现 .gch 时输出 warning
--pch=error     发现 .gch 时直接报错
--pch=report    在 --analysis-json 的 "pch" 数组中记录被忽略的 PCH
```

构建系统传入的 `-Winvalid-pch` / `-Wno-invalid-pch` 会作为兼容参数接受。

### PCH 缓存管理

通过 `--pch-cache <dir>` 启用。缓存目录是真正的产物目录：

```text
<dir>/
  artifacts/<key>.gch      PCH 快照
  manifests/<key>.meta     依赖、哈希、编译器/选项签名
  deps/<key>.d             Make 依赖文件
  stamps/<key>.options     编译选项戳
  locks/<key>.lock/        并发锁
  tmp/                     原子写入临时文件
```

缓存行为：

- 同一 PCH 首次登记为 miss，之后命中为 hit。
- 缓存键由头文件和 `.gch` 路径生成；manifest 记录：
  - 头文件内容哈希、大小、mtime
  - `.gch` 内容哈希、大小、mtime
  - 编译器路径、版本、大小、mtime
  - 预处理选项哈希
  - 工具版本
  - 快照哈希
- 头文件更新、编译器变化、选项变化、工具版本变化都会使条目失效。
- 头文件比 `.gch` 新时报告 stale。
- 空文件、错误 GCC PCH magic、GCC PCH 内容哈希不匹配、快照损坏都会报告 corrupt。
- 每个缓存键使用目录锁，支持多进程并发；超时可配置。
- manifest、快照和依赖文件使用临时文件 + rename 原子写入。
- 同一输入和选项重复构建会产生相同 manifest；缓存快照就是原始 `.gch` 字节。
- 每次运行输出 hit/miss/stale/corrupt/evicted/lock/bytes/hitRate 统计。
- 清理策略支持最大条目数、最大字节数、最大天数；正常结束也会执行清理。
- 生成的 `.d` 依赖包含：
  - `pch.h`
  - 编译器可执行文件
  - 选项 stamp
  - manifest

CLI：

```text
--pch-cache <dir>
--pch-cache-stats <file>
--pch-cache-max-entries <n>
--pch-cache-max-size <bytes>
--pch-cache-max-age <days>
--pch-cache-lock-timeout <ms>
--pch-cache-gc
```

缓存不会让预处理器直接读取 GCC PCH；它管理并验证外部生成的 `.gch`，为构建系统提供依赖、失效、统计和并发安全。

**范围声明：**

- 支持 `#include "..."` 和 `#include <...>`。
- 引号头：当前文件目录 → `-I` → `-isystem` → PATH 中 GCC 的 include 目录。
- 尖括号头：`-I` → `-isystem` → PATH 中 GCC 的 include 目录；**不搜索当前文件目录**。
- 启动时从 `PATH` 查找 `g++.exe` / `gcc.exe` / `c++.exe`，执行 `g++ -E -v` 获取其隐式 include 搜索列表；不需要手动传 `-isystem`。
- `-nostdinc` 可关闭自动发现；显式 `-I` / `-isystem` 仍然有效。
- 硬编码 GCC 15.2 的 GCC 13/14/15 的 C++11 / C++14 / C++17 / C++20 预定义宏 profile；include 路径在运行时查询，宏 profile 不查询。
- CMake 仍可把 `CMAKE_CXX_IMPLICIT_INCLUDE_DIRECTORIES` 作为 `-isystem` 显式传入；现在这是可选的。
- 只针对 Windows x64 + MinGW-w64 UCRT64 + GCC 15.2.0 + C++20；不支持其他 ABI/GCC 版本/Linux/MSVC/Clang。
- 提供 CMake/Ninja 可用的 depfile（`-MD/-MF/-MT`）。

项目不依赖第三方库，核心代码只在标准库之上实现（`GccProfileData.inc` 是从 GCC 15.2 生成并硬编码的数据）。

快速试用见 **[TRY_ME.md](TRY_ME.md)**；完整目标、现状和剩余差距见 **[GCC_COMPAT_TARGET.md](GCC_COMPAT_TARGET.md)**。

## 功能

- 文件读取：
  - UTF-8 BOM 处理、CRLF/CR 归一化为 LF；
  - 反斜杠续行（line splicing）；
  - raw string 内容不参与续行；
  - 最后一行缺少换行时补全并给出 warning。
- 预处理 token 化：
  - 标识符、pp-number、字符串/字符字面量、raw string、用户定义字面量后缀；
  - 字符串前缀 `u8`、`u`、`U`、`L`；
  - 注释、digraph（`<%`、`%>`、`<:`、`:>`、`%:`、`%:%:`）；
  - 最长匹配标点；
  - 通用字符名（UCN）和 UTF-8 标识符。
- 宏：
  - 对象宏、函数宏、空参数、可变参数宏；
  - 标准 hide set / blue paint 语义；
  - 实参预展开；
  - `#` 字符串化、`##` token 粘贴、placemarker；
  - C++20 `__VA_OPT__`；
  - GNU 扩展：`, ## __VA_ARGS__` 逗号消除、命名可变参数。
- 条件编译：
  - `#if`、`#ifdef`、`#ifndef`、`#elif`、`#else`、`#endif`；
  - C++23 的 `#elifdef`、`#elifndef`、`#warning`（作为扩展也可在较早标准下使用）；
  - `defined`、`__has_include`、`__has_include_next`、`__has_cpp_attribute`；
  - `__has_builtin`、`__has_attribute`、`__has_feature`、`__has_extension`（GCC profile 兼容集合）；
  - 硬编码 GCC 15.2 预定义宏（`__GNUC__`、`_WIN32`、`__x86_64__`、`__SIZEOF_*`、`__cpp_*` 等）；
  - 整数常量、优先级、短路求值、除零诊断；
  - `#if` 字符常量：普通、`L`、`u`、`U`、`u8`，多字符常量、UTF-8 源码字符、`\x`/`\ooo`/UCN；行为对齐 GCC 15.2 / Windows x64。
  - `-trigraphs`：可选的 GCC 9 个 trigraph 序列翻译。
- 文件包含：
  - `#include "..."`：当前文件目录 → `-I` / `-isystem`；
  - `#include <...>`：`-I` / `-isystem`，不搜索当前文件目录；
  - 宏展开后的 quote/angle include；
  - `#include_next`；
  - `__has_include(<...>)` / `__has_include("...")`；
  - include 深度限制；
  - `#pragma once` 与 include guard 的语义处理（guard 不做额外缓存优化）；
  - `-MD/-MMD` + `-MF/-MT/-MQ` 生成 CMake/Ninja depfile；
  - 已用真实 libstdc++ 头（`<vector>`、`<string>`、`<iostream>`、`<filesystem>` 等）验证。
- 特殊指令：
  - `#line`、`#error`、`#warning`、空指令 `#`；
  - `#pragma once`、`push_macro`、`pop_macro`、`message`；
  - 未知 pragma 默认原样透传；
  - `_Pragma`，包括在宏中生成 pragma。
- 预定义宏：
  - `__FILE__`、`__LINE__`、`__DATE__`、`__TIME__`、`__TIMESTAMP__`；
  - `__cplusplus`、`__STDC_HOSTED__`、`__STDCPP_DEFAULT_NEW_ALIGNMENT__`；
  - `__COUNTER__`、`__INCLUDE_LEVEL__`、`__BASE_FILE__`。
- 输出：
  - 规范化 token 间隔，避免输出后 token 粘连；
  - 默认输出 GNU 风格行标记 `# <line> "<file>"`，`-P` 可关闭；
  - 支持保留注释（`-C`）；
  - 支持 stdout 或原子替换写入 `-o` 文件。
- 诊断：
  - `文件:行:列: error/warning/note`；
  - include 栈；
  - 最大错误数量；
  - 非零退出码。

## 目录结构

```text
cruciblecpp-preprocessor/
├── README.md
├── CMakeLists.txt
├── Makefile
├── include/
│   ├── Preprocessor.h
│   ├── Token.h
│   ├── Charset.h
│   ├── FileReader.h
│   ├── GccDiscovery.h
│   ├── Tokenizer.h
│   ├── MacroRegistry.h
│   ├── MacroExpander.h
│   ├── ConditionalEngine.h
│   ├── IncludeHandler.h
│   ├── SpecialOperator.h
│   └── OutputWriter.h
├── src/
│   ├── main.cpp
│   ├── Preprocessor.cpp
│   ├── Token.cpp
│   ├── Charset.cpp
│   ├── FileReader.cpp
│   ├── GccDiscovery.cpp
│   ├── Sha256.cpp
│   ├── PchCache.cpp
│   ├── GccHasTables.cpp
│   ├── Tokenizer.cpp
│   ├── MacroRegistry.cpp
│   ├── MacroExpander.cpp
│   ├── ConditionalEngine.cpp
│   ├── IncludeHandler.cpp
│   ├── SpecialOperator.cpp
│   ├── OutputWriter.cpp
│   └── GccProfileData.inc   # 从 MinGW GCC 15.2 生成的硬编码宏 profile
├── tests/
│   ├── CMakeLists.txt
│   ├── check_depfile.cmake
│   ├── test_simple.cpp
│   ├── test_function_macro.cpp
│   ├── test_conditional.cpp
│   ├── test_include/
│   │   ├── main.h
│   │   └── sub.h
│   ├── test_pound_ops.cpp
│   ├── test_gcc_profile.cpp
│   ├── test_character_constants.cpp
│   ├── test_charset_latin1.cpp
│   ├── test_charset_gbk.cpp
│   ├── test_charset_exec_gbk.cpp
│   ├── test_charset_unsigned.cpp
│   ├── test_standard_headers.cpp
│   ├── test_windows_header.cpp
│   ├── test_angle_header_name.cpp
│   └── negative/
│       └── ...（应失败的输入，包括缺失的尖括号头）
├── tools/
│   └── generate_gcc_profile.ps1
├── examples/
│   ├── hello.cpp
│   └── advanced_macro.cpp
└── output/
    └── .gitkeep
```

## 构建

### CMake（推荐）

需要 CMake 3.20+、支持 C++20 的编译器，以及可用的构建工具（Ninja、Make 或 MSVC）。

```bash
cmake -S . -B build
cmake --build build
ctest --test-dir build --output-on-failure
```

在 Windows + MinGW 下：

```powershell
cmake -S . -B build -G "MinGW Makefiles"
cmake --build build
ctest --test-dir build --output-on-failure
```

如果环境没有 Ninja/Make，也可以直接用 g++ 编译：

```powershell
g++ -std=c++20 -Wall -Wextra -Iinclude `
    src/Sha256.cpp src/PchCache.cpp src/GccHasTables.cpp `
    src/Charset.cpp src/Token.cpp src/FileReader.cpp src/GccDiscovery.cpp src/Tokenizer.cpp `
    src/MacroRegistry.cpp src/MacroExpander.cpp `
    src/ConditionalEngine.cpp src/IncludeHandler.cpp `
    src/SpecialOperator.cpp src/OutputWriter.cpp `
    src/Preprocessor.cpp src/main.cpp `
    -lshell32 -o cruciblecpp-preprocessor.exe
```

`-lshell32` 仅 Windows 需要，用于读取 Unicode 命令行参数。

### GCC 15.2 profile

`src/GccProfileData.inc` 是从 MinGW GCC 15.2 生成的 GCC 13/14/15 的 C++11 / C++14 / C++17 / C++20 预定义宏 profile。换 GCC 版本或目标标准时需要重新生成：

```powershell
.\tools\generate_gcc_profile.ps1
```

脚本等价于：

```powershell
g++ -std=c++20 -dM -E -x c++ - > gcc_profile.txt
# 去掉 #define __cplusplus 行后，包装成 src/GccProfileData.inc 中的 raw string
```

当前实现会过滤 `__cplusplus`，由 `-std` 选择 GCC 13/14/15 的 C++11 / C++14 / C++17 / C++20 profile；profile 与 **GCC 15.2.0 / x86_64 / UCRT64** 绑定。`-D` 可以覆盖 profile 宏，源码级重定义仍报错。

如果目标机器是 MSVCRT 版 MinGW、32 位 GCC、或其他 GCC 小版本，必须重新生成 profile；当前 profile 不保证与它们一致。

### Makefile

`Makefile` 是 CMake 的薄包装：

```bash
make
make test
```

## 使用

```powershell
# 输出到 stdout（默认带行标记）
.\build\cruciblecpp-preprocessor.exe examples\hello.cpp

# 输出到文件
.\build\cruciblecpp-preprocessor.exe -P examples\hello.cpp -o output\hello.i

# 添加 include 目录、定义宏
.\build\cruciblecpp-preprocessor.exe -I include -DDEBUG=1 input.cpp -o output\input.i

# 保留注释、关闭行标记
.\build\cruciblecpp-preprocessor.exe -C -P input.cpp -o output\input.i
```

编译输出的示例：

```powershell
g++ -std=c++20 -fsyntax-only output\hello.i
```

### 命令行选项

```text
-o, --output <file...>       输出文件；单文件可省略，多文件必须按输入顺序给出
-I, --include-dir <dir>      用户头文件目录（可重复）
-isystem <dir>               系统头文件目录（可重复；优先于自动发现）
-nostdinc                    关闭 PATH 中 GCC 的自动 include 发现
--print-gcc-includes         打印发现的 GCC include 目录并退出
-D, --define <name[=value]>  定义宏（可重复，按顺序应用）
-U, --undef <name>           取消宏（可重复，按顺序应用）
-include <file>              强制包含文件（可重复）
-P, --no-line-markers        不输出行标记
-C, --keep-comments          保留注释
-std=<c++11|c++14|c++17|c++20>     选择对应 profile（默认 c++20）
-finput-charset=<name>       源文件字符集（默认 UTF-8）
-fexec-charset=<name>        执行字符集，影响 #if 字符常量（默认 UTF-8）
-funsigned-char              普通 char 按无符号处理
-fsigned-char                普通 char 按有符号处理（默认）
--analysis-json <file>       输出 include 边和宏展开 trace 的 JSON
--pch=ignore|warn|error|report
                             PCH 策略（默认 ignore）
--pch-cache <dir>            启用 PCH 产物缓存
--pch-cache-stats <file>     输出缓存命中率 JSON
--pch-cache-max-entries <n>  最大缓存条目数（默认 256）
--pch-cache-max-size <bytes> 最大缓存字节数（默认 512 MiB）
-trigraphs                  启用 trigraph 翻译（默认按 C++20 不翻译）
--pch-cache-max-age <days>   最大缓存天数（默认 30）
--pch-cache-lock-timeout <ms> 并发锁等待超时（默认 10000）
--pch-cache-gc               强制清理
-MD, -MMD                    生成 CMake/Ninja depfile
-MF <file>                   依赖文件路径
-MT <target>                 依赖目标
-MQ <target>                 依赖目标（Make 转义）
-MP                          兼容 CMake（当前无额外动作）
-Werror                      警告视为错误
-fdiagnostics-color=<mode>   auto | always | never
-fno-diagnostics-color       关闭诊断颜色
-fdiagnostics-show-caret     显示源码行和 caret（默认）
-fno-diagnostics-show-caret  关闭源码行和 caret
-fdiagnostics-show-option    显示 [-W...]（默认）
-fno-diagnostics-show-option 关闭 [-W...]
-W<name> / -Wno-<name>       启用/关闭单个 warning
-Werror=<name>               单个 warning 视为 error
-Wno-error=<name>            单个 warning 不升级为 error
-Wall / -Wextra              常用 warning 组
-Wundef                      #if 中未定义标识符
-Wunused-macros              未使用的用户宏
-Wcomment / -Wtrigraphs      注释/trigraph warning
-Wdate-time                  __DATE__/__TIME__ warning
-Wexpansion-to-defined       宏展开产生的 defined
-Wmultichar                  多字符常量
-Wendif-labels               #else/#endif 尾部 token
-Wbuiltin-macro-redefined    重定义内置宏
-Wsystem-headers             显示系统头 warning
-Wno-system-headers          隐藏系统头 warning（默认）
--strict                     未知 pragma 视为错误
--drop-unknown-pragmas       丢弃未知 pragma
--no-output-on-error         发生错误时不写输出文件
--max-errors <n>             最大错误数（默认 20）
--max-include-depth <n>      include 最大深度（默认 200）
-v, --verbose                输出处理统计
-newyear                     输出距离下一个 1 月 1 日的天数并退出
--help                       帮助
--version                    版本
```

`-D` 也支持函数宏：

```powershell
.\build\cruciblecpp-preprocessor.exe -D "F(x)=x+1" input.cpp
```

### 多文件

输入在前、输出在后：

```powershell
.\build\cruciblecpp-preprocessor.exe -P `
    main.cpp iii.cpp yingt.cpp `
    -o main.i iii.i yingt.i
```

或重复 `-o`：

```powershell
.\build\cruciblecpp-preprocessor.exe -P `
    main.cpp iii.cpp `
    -o main.i -o iii.i
```

输入与输出数量必须一致；`-MD` depfile 目前只支持单输入。

`-D` / `-U` 按出现顺序应用。例如：

```powershell
-D FOO=1 -U FOO -D FOO=2
```

最终 `FOO` 为 `2`。

### 标准库头

启动时会从 `PATH` 查找 GCC，调用：

```text
g++ -std=c++20 -E -v -x c++ -
```

解析 `#include <...> search starts here:` 到 `End of search list.` 之间的目录，自动加入尖括号搜索路径。

因此直接这样即可：

```powershell
.\build\cruciblecpp-preprocessor.exe -P input.cpp -o output\input.i
```

查看实际发现的路径：

```powershell
.\build\cruciblecpp-preprocessor.exe --print-gcc-includes
```

关闭自动发现：

```powershell
.\build\cruciblecpp-preprocessor.exe -nostdinc -isystem D:/path/to/include input.cpp -o output\input.i
```

`-v` 也会打印使用的 GCC 路径和每个 include 目录。

CMake 仍可显式传 `CMAKE_CXX_IMPLICIT_INCLUDE_DIRECTORIES`，但不再是必需步骤。

### 退出码

| 码 | 含义 |
|---|---|
| 0 | 成功 |
| 1 | 预处理错误（诊断已输出） |
| 2 | 命令行、输入/输出文件错误 |

## CMake 依赖图集成

不要把本工具硬塞进 `CMAKE_CXX_COMPILER_LAUNCHER`；它是替代 `-E` 的独立预处理步骤。推荐用 `add_custom_command` + `DEPFILE`：

```cmake
# 可选：显式传 GCC 隐式 include 目录。
# 不传时，预处理器会从 PATH 自动发现。
set(CPP_PRE_INCLUDES)
foreach(dir IN LISTS CMAKE_CXX_IMPLICIT_INCLUDE_DIRECTORIES)
    list(APPEND CPP_PRE_INCLUDES -isystem "${dir}")
endforeach()

add_custom_command(
    OUTPUT  ${CMAKE_CURRENT_BINARY_DIR}/main.i
    COMMAND cruciblecpp-preprocessor
            -I ${CMAKE_CURRENT_SOURCE_DIR}/include
            ${CPP_PRE_INCLUDES}
            -MD -MF ${CMAKE_CURRENT_BINARY_DIR}/main.i.d
            -MT ${CMAKE_CURRENT_BINARY_DIR}/main.i
            -o ${CMAKE_CURRENT_BINARY_DIR}/main.i
            ${CMAKE_CURRENT_SOURCE_DIR}/main.cpp
    DEPFILE ${CMAKE_CURRENT_BINARY_DIR}/main.i.d
    DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/main.cpp
    VERBATIM
)

add_custom_target(preprocess_main ALL
    DEPENDS ${CMAKE_CURRENT_BINARY_DIR}/main.i)
```

然后可以把生成的 `.i` 作为 GCC 的编译输入。依赖文件记录实际读取的 quote/angle include；修改任一头文件都会触发重新预处理。

## 设计说明

### 处理流程

```text
main
  -> Preprocessor
       -> FileReader      读文件、归一化、续行
       -> Tokenizer       字符 -> 预处理 token
       -> 逻辑行分组
            -> 指令：ConditionalEngine / MacroRegistry / IncludeHandler / SpecialOperator
            -> 普通文本：MacroExpander -> OutputWriter
       -> 输出文件
```

### 宏展开

`MacroExpander` 使用 hide set 语义：

- 宏替换产生的 token 带上“当前宏名”的隐藏集；
- 重新扫描时，隐藏集里的宏不会再次展开；
- 实参预展开与 `#`/`##` 的“原始实参”规则分开处理；
- `##` 使用 placemarker 表示空实参；
- `__VA_OPT__` 在替换前展开为内容或 placemarker。

这可以正确处理：

```cpp
#define A A
A                         // A，不递归

#define f(x) x
f(f(1))                   // 1

#define g(x) g(x)
g(1)                      // g(1)，蓝漆

#define CAT(a, b) a##b
CAT(, x)                  // x
```

### 行号与诊断

- 源文件中的 `#line` 会改变后续 token 的 presumed line/file；
- 输出默认使用 GNU 行标记 `# <line> "<file>"`，因为 GCC 把 `.i` 当作已预处理文件，不重新执行 `#line`；
- `-P` 关闭行标记；
- 诊断中的 `文件:行:列` 使用 presumed file/line。

## 测试

当前包含 **65 个 CTest 用例**（正例会预处理后再用 GCC 编译，负例验证退出码；`differential_corpus` 会与 `g++ -E` 做差分；配置 `GCC_TESTSUITE_DIR` 后为 66 个）。

> 测试规则：新增正例必须使用 `add_compile_case`，保证 `.i` 会被 GCC 实际接受；如果单独增加只做预处理的 `add_test`，必须再配一个 `compile_*` 测试。

差分测试：

```powershell
python tests/differential/run_differential.py `
  --gcc g++ `
  --preprocessor build\cruciblecpp-preprocessor.exe `
  --corpus tests\differential\corpus
```

它会比较退出码、诊断 severity/行号、预处理 token 流，并检查两边输出能否被 GCC 编译。`CTest` 中的 `differential_corpus` 会自动运行。

可选接入 GCC 15.2 的 `g++.dg/cpp` testsuite：

```powershell
cmake -S . -B build-cmake `
  -DGCC_TESTSUITE_DIR="C:/gcc-15.2.0/gcc/testsuite/g++.dg/cpp"
```

配置后 CTest 会多一个 `gcc_testsuite_cpp`。当前结果是 **46 pass、0 fail、31 skip**；skip 主要是 C++98 模式、`-pedantic-errors`、`#embed` 的 `-O2`/ABI 组合和依赖其他 testsuite fixture 的用例。

真实项目 corpus：

第三方源码不进入仓库，只放在 `.gitignore` 的 `tests/corpus-cache/`：

```powershell
python tests\\realworld\\fetch_realworld.py
python tests\\realworld\\run_realworld.py `
  --gcc g++ `
  --preprocessor build\\cruciblecpp-preprocessor.exe
```

当前接入：

- nlohmann/json 3.11.3（固定 URL + SHA-256）
- fmt 11.0.2（archive + SHA-256）
- spdlog 1.15.3（archive + SHA-256，含 bundled fmt）

测试覆盖：

- 对象宏、`#undef`、重定义、预定义宏；
- 函数宏、嵌套展开、递归、空参数、可变参数、`__VA_OPT__`；
- `#`、`##`、placemarker、非法/空拼接；
- 条件编译、`defined`、`#elifdef`、表达式优先级、短路；
- include 搜索、include guard、`#pragma once`、`__has_include`；
- 尖括号 `<sub.h>`、Windows 反斜杠/双斜杠 header name、真实 libstdc++ 标准头（`<vector>`/`<string>`/`<iostream>` 等）和 `<windows.h>`；
- 不传 `-isystem` 的 PATH 自动发现标准头测试；
- 多文件三输入三输出测试；
- GCC 15.2 profile、`__has_builtin`/`__has_attribute`；
- `#line`、`#error`、`#warning`、pragma；
- CMake depfile（`-MD -MF -MT`）与依赖内容检查；
- 负例：未闭合条件、未闭合宏调用、缺失 quote/angle include、非法重定义、未闭合字符串、`-nostdinc` 下的标准头。

每个正例测试会先把 `.i` 输出编译一遍，确保输出是有效 C++。

## 已知限制

- 不实现 C++20 modules 的 `import`/`export` 语义；`import` 作为普通 token 输出。
- 需要系统 `PATH` 中能找到 `g++.exe` / `gcc.exe` / `c++.exe`；找不到时标准库头无法自动解析，可手动传 `-isystem`。
- 自动发现只支持 Windows；其他平台会退化为显式 `-I` / `-isystem`。
- `-nostdinc` 关闭自动发现；显式路径仍然有效。
- 硬编码 GCC 15.2 的 GCC 13/14/15 的 C++11 / C++14 / C++17 / C++20 宏 profile；C++23/C++26 会回退到 C++20 profile 并警告。
- `__has_builtin` / `__has_attribute` / `__has_cpp_attribute` / `__has_feature` / `__has_extension` 的完整 GCC 15.2 表由 GCC 15.2 源码和实际编译器查询生成，见 `include/GccHasData.inc`；换 GCC 版本需用 `tools/generate_gcc_has_data.py` 重新生成。
- trigraph 默认保持 GCC 的 C++20 行为（不翻译）；传入 `-trigraphs` 时按 GCC 的 nine trigraph 序列翻译，并参与反斜杠换行拼接。
- 不解析 GCC 二进制 PCH 格式；支持 `.gch` 的 ignore/warn/error/report 策略和外部 PCH artifact 缓存。`g++ -E` 本身不使用 PCH。
- 未知 preprocessing directive 现在是 error；未知 `#pragma` 默认透传，`--strict` 时作为 error。
- include guard 通过正常 `#ifndef` 语义处理，未做“检测 guard 后跳过整个文件”的性能优化。
- 字符常量按 GCC 15.2 / Windows x64 实现：普通字符使用所选执行字符集，`wchar_t` 为 16 位。
- 支持 `-finput-charset` / `-fexec-charset` 的常用值：`UTF-8`、`UTF-16`、`UTF-16LE/BE`、`GBK`/`CP936`、`CP1252`、`ISO-8859-1`、`ASCII`、`CP<n>`。`-fexec-charset` 影响 `#if` 字符常量；GCC `-E` 对普通字符串字面量保留源码拼写，CrucibleCpp 也保持一致，不在预处理阶段转码 `.i` 中的字符串。
- 支持 `-funsigned-char` / `-fsigned-char`；`-funsigned-char` 同时定义 `__CHAR_UNSIGNED__`。
- `#if` 字符常量的边界行为已按 GCC 15.2 / Windows x64 对齐：`u8` 多字节报 error 但仍取最后一个 UTF-8 code unit；`L` 非 BMP 报 warning 并取低 surrogate；`u` 非 BMP 报 error 并取低 surrogate；`\x` 超出目标宽度报 warning 并使用低位。
- depfile 记录实际处理的 quote/angle include，也记录 `__has_include` / `__has_include_next` 找到的探测头文件，与 GCC `-MD` 一致。
- `#pragma GCC system_header` 和来自 `-isystem` 的头会抑制普通警告；`-Wsystem-headers` 可重新显示。`#pragma GCC diagnostic push/pop/ignored/warning/error` 已维护独立诊断状态。
- 已支持 `#pragma GCC poison`（含 poisoned note）、`#pragma GCC dependency`（缺失文件 fatal、过期 warning）、`#pragma GCC target/optimize/visibility` 透传；`#pragma GCC poison/dependency` 不写入 `.i`。

## 许可证

**V3.0.0 及以后：CC BY-NC 4.0**，见 [LICENSE](LICENSE) 和 [NOTICE](NOTICE)。

**V2.9.0 及以前：MIT**，旧许可证文本保留在 [LICENSE-MIT](LICENSE-MIT)。

CC BY-NC 4.0 允许署名、非商业性的共享和改编；商业使用需要单独授权。发行说明见 [CHANGELOG.md](CHANGELOG.md)。

## 联系开发者

QQ邮箱:**3482490231@qq.com**

outlook邮箱:**yywxdm@outlook.com**

个人网站:[hfhf.top](https://hfhf.top)

TG:[t.me/hfswcq](t.me/hfswcq)

## 示例

```powershell
.\build\cruciblecpp-preprocessor.exe -P examples\advanced_macro.cpp -o output\advanced_macro.i
g++ -std=c++20 output\advanced_macro.i -o output\advanced_macro.exe
.\output\advanced_macro.exe
```



