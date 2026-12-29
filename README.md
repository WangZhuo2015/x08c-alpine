# X08C Alpine 与暮光桌面

这里包含 Redmi X08C 的 ARM64 Alpine 移植、设备树和内核补丁、图形与音频适配、基础桌面、输入法、Tauri 2 宿主和 Mac 开发工具。三个应用独立维护，Mac 运行时只组装页面和本地适配器。

| 组件 | 应用代码 | Mac 可读取的输入 |
| --- | --- | --- |
| [Muse](https://github.com/WangZhuo2015/twilight-muse) | 会话阅读、检索、语音交互 | `--history` 对话 JSON |
| [Apple Music](https://github.com/WangZhuo2015/twilight-apple-music) | 资料库、歌词、队列、播放控制 | `--library` 音乐资料库 XML |
| [小米摄像头](https://github.com/WangZhuo2015/twilight-xiaomi-camera) | 镜头列表、预览、缩放、切换 | `--cameras` 镜头目录 JSON |

## Mac

在 Apple Silicon Mac 上安装 Xcode Command Line Tools、稳定版 Rust 和 Python 3.9 或更新版本。首次构建需要下载 Cargo.lock 固定的依赖。只检出本仓库即可运行桌面和键盘。按需把应用仓库放在同级目录，已有检出可以直接复用。下面的示例包含全部应用。仅使用可信的源码，组装包含本地 Python 代码。

```sh
for repo in x08c-alpine twilight-muse twilight-apple-music twilight-xiaomi-camera
do
  git clone "https://github.com/WangZhuo2015/$repo.git"
done
cd x08c-alpine
python3 -B workspace.py mac
```

默认 `--apps auto` 只加载已检出的应用。可用 `--apps none` 测纯桌面，或用逗号选择应用。指定的仓库缺失时会报错。`mac`、`check`、`test` 和 `assemble` 共用同一选择规则。

```sh
python3 -B workspace.py mac --apps muse --page muse
python3 -B workspace.py check --apps music,camera
python3 -B workspace.py check --apps none
```

也可以双击 `暮光.command`。按 Esc 返回桌面，按 ⌘Q 退出。直接进入某个应用时可指定 `--page muse`、`--page camera` 或 `--page music`。示例文件路径需替换为自己的输入。

```sh
python3 -B workspace.py mac --page muse --history "$HOME/Documents/conversation.json"
python3 -B workspace.py mac --page music --library "$HOME/Documents/Library.xml"
python3 -B workspace.py mac --page camera --cameras "$HOME/Documents/cameras.json"
```

Mac 使用与板端相同的页面、Rust 命令白名单和匿名 Unix socket。独立 Python 进程只读指定文件，偏好与计时器写入 `~/Library/Application Support/TwilightLocal`。不读取设备配对、调用麦克风、改变音量或扫描网络。不连接第三方账号。图形合成、视频解码、真实播放、云端授权和设备控制仍需在相应环境验证。

## 组合接口

[注册表](twilight/mac/registry.py)固定应用名、输入选项和测试入口。`shell.ready` 返回可用应用清单，桌面只显示相应入口。页面通过宿主路由、键盘和事件接口协作。Mac 仅在首次请求时调用各仓库 `twilight/mac/local_<应用名>.py` 的 `open_local(path)`，接口版本为 `API_VERSION = 1`，返回的实例提供 `loaded` 和 `call(op, args)`。本地输入错误限于当前应用，原始异常不会传给 WebView。三个应用在同一进程内运行，这个接口不隔离恶意代码。

板端由宿主协调播放状态、语音和显示资源。通用显示代码及跨应用测试随基础仓库维护。应用独立测试和 Mac 运行无需板端服务。

## 发布前检查

```sh
python3 -B audit_public.py --staged . ../twilight-muse ../twilight-apple-music ../twilight-xiaomi-camera
```

只列已检出的仓库。检查本地所有引用可达的提交、身份邮箱、提交说明、路径、文件内容和暂存区。使用 GitHub noreply 邮箱。传入 `--binary 可执行文件` 可额外检查本机路径及部分密钥格式。脚本只输出标识和问题类别，不能替代人工审阅。导出资料、配置和运行日志应放在仓库外。

## 回归

```sh
python3 -B workspace.py check
```

该命令运行 Rust 测试、本地文件适配器检查和真实 Tauri 窗口。先通过 IPC 进出各个页面、检查 1280 × 800 视口和偏好保存，再用合成数据测桌面、镜头、键盘、Muse、Apple Music 和讯飞确认流程。窗口隐藏时，只有后半段组件用例模拟前台状态和动画帧。输出中的 visibility 指示真实窗口状态。这些测试不能衡量设备帧率。

若需验证整合后的 Linux 服务逻辑，在 Apple Silicon 上用 Python 3.13、Node.js 22+ 和系统 C 编译器运行以下命令。已有 Pillow 和 markdown-it-py 的 Python 环境可直接使用。

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install Pillow markdown-it-py
.venv/bin/python -B workspace.py test
```

`test` 只在临时目录内进行服务测试、内存合成和渲染检查。三个应用也能在各自仓库单独运行 `node --test twilight/tests/*.test.mjs`。

## 设备端源码

[移植过程](PORT.md)、[ARM64 构建](arm64/README.md)、[显示与加速](graphics/README.md)、[基础组件](apps/README.md)和[板端桌面](twilight/README.md)中的设备实测记录对应拆分前的版本。各文档的相对路径和板端构建脚本以组装后的源码树为准。

```sh
python3 -B workspace.py assemble --apps all --output ../native
```

输出目录必须不存在。组装器只取 Git 已跟踪文件的工作副本，加入新文件后需先 `git add`。只写新目录，不访问设备、不构建镜像、不刷写分区。部分组合可用于源码和服务测试。现有 R8 安装清单要求三个应用齐全及匹配的系统基线，板端打包请使用 `--apps all`。请先核对型号、版本和备份。仓库不提供可直接刷写的系统、固件、专有驱动、账号、授权文件或媒体。

## 许可

本仓库原创代码采用 [GPL-2.0-only](LICENSE)。内核文件和上游补丁遵循原有许可。应用原创代码采用各自仓库中的 MIT 许可。组装后可在 `licenses/` 查看各应用声明。共享的 `apps/apple-scan.c`、`apps/apple-debian-arm64.json`、`apps/miloco-music-test.py`、`twilight/tests/local_motion.py` 和 `twilight/tests/planes_local.py` 保留[原 MIT 许可](apps/display-runtime-MIT.txt)。FFmpeg 相关说明见 [FFmpeg-LICENSE.md](apps/FFmpeg-LICENSE.md)。本项目与各品牌方无隶属关系。
