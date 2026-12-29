# X08C Alpine 与暮光桌面

这里包含 Redmi X08C 的 ARM64 Alpine 移植、设备树和内核补丁、图形与音频适配、基础桌面、输入法、Tauri 2 宿主和 Mac 开发工具。三个应用独立维护，Mac 运行时只组装页面和本地适配器。

| 组件 | 应用代码 | Mac 可读取的输入 |
| --- | --- | --- |
| [Muse](https://github.com/WangZhuo2015/twilight-muse) | 会话阅读、检索、语音交互 | `--history` 对话 JSON |
| [Apple Music](https://github.com/WangZhuo2015/twilight-apple-music) | 资料库、歌词、队列、播放控制 | `--library` 音乐资料库 XML |
| [小米摄像头](https://github.com/WangZhuo2015/twilight-xiaomi-camera) | 镜头列表、预览、缩放、切换 | `--cameras` 镜头目录 JSON |

## Mac

在 Apple Silicon Mac 上安装 Xcode Command Line Tools、稳定版 Rust 和 Python 3.9 或更新版本。首次构建需要下载 Cargo.lock 固定的依赖。四个仓库平级放置，已有检出可以直接复用。

```sh
for repo in x08c-alpine twilight-muse twilight-apple-music twilight-xiaomi-camera
do
  git clone "https://github.com/WangZhuo2015/$repo.git"
done
cd x08c-alpine
python3 -B workspace.py mac
```

也可以双击 `暮光.command`。按 Esc 返回桌面，按 ⌘Q 退出。直接进入某个应用时可指定 `--page muse`、`--page camera` 或 `--page music`。示例文件路径需替换为自己的输入。

```sh
python3 -B workspace.py mac --page muse --history "$HOME/Documents/conversation.json"
python3 -B workspace.py mac --page music --library "$HOME/Documents/Library.xml"
python3 -B workspace.py mac --page camera --cameras "$HOME/Documents/cameras.json"
```

Mac 使用与板端相同的页面、Rust 命令白名单和匿名 Unix socket。独立 Python 进程只读指定文件，偏好与计时器写入 `~/Library/Application Support/TwilightLocal`。不读取设备配对、调用麦克风、改变音量或扫描网络。不连接第三方账号。图形合成、视频解码、真实播放、云端授权和设备控制仍需在相应环境验证。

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
python3 -B workspace.py assemble --output ../native
```

输出目录必须不存在。组装器只取 Git 已跟踪文件的工作副本，加入新文件后需先 `git add`。只写新目录，不访问设备、不构建镜像、不刷写分区。板端安装器要求已有匹配的 R8 基线。请先核对型号、版本和备份。仓库不提供可直接刷写的系统、固件、专有驱动、账号、授权文件或媒体。

## 许可

本仓库原创代码采用 [GPL-2.0-only](LICENSE)。内核文件和上游补丁遵循原有许可。应用原创代码采用各自仓库中的 MIT 许可。组装后可在 `licenses/` 查看各应用声明。FFmpeg 相关说明见 [FFmpeg-LICENSE.md](apps/FFmpeg-LICENSE.md)。本项目与各品牌方无隶属关系。
