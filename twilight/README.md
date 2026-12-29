# 暮光 · 红米 X08C 的 Tauri 2 桌面

桌面、Muse、摄像头、Apple Music 本机面板和拼音输入共用一个 1280 × 800 的 Tauri 2 窗口。默认显示时钟和本机状态。进入应用才加载对应的业务，麦克风、直播、联网授权和浏览器均需明确操作。使用音响直连时可以断开 Mac 和 USB。Muse 的在线回复、米家和 Apple 官方服务仍需网络。

## 怎么用

- 在系统设置的「桌面」里切换「暮光」或「Muse」，选择会保存在本机。首次仍使用「暮光」。两套桌面共用应用、播放控制和设置。
- Muse 桌面只显示已配对账号的官方形象，沿用「我的形象」里的动画开关。轻点形象可确认通话。切换桌面、重启和重新打开页面均不会自动开启麦克风。
- 点「开启语音待机」并确认后，前台持续在本机检测 Hey Muse，不限等待时长。说出唤醒词或轻点形象会接通实时通话，退出待机即停止监听。语音留言仍须确认发送，通话和留言各自的时长规则保持原样。

- 从「Muse」进入连续会话。左侧是配对账号的本机形象，右侧可拖动或惯性滚动。可在顶部搜索、查看目录、切换宽屏和调整字号。「暮光」的「问 Muse」打开语音主页，可点键盘输入。
- 「我的形象」管理同步和动画开关。通话交互参考 [Hey Muse 第三方 Echo Show 固件](https://github.com/wobsoriano/hey-muse/blob/muse/docs/muse.md#the-avatar)。确认通话后，形象移到中央，按连接、聆听、思考、回答切换动作，结束后移回会话左侧。有形象时可手动打开字幕，形象缺失或显示失败时自动显示语音文字。录音可以回听，确认发送后才提交。点击「Hey Muse」并确认才开始本地唤醒词检测。
- 摄像头默认使用「音响直连」。首次在音响完成米家授权，选在线镜头观看。轻点显示控制条，可切镜头、重试或返回。1×、2×、4× 是本地画面裁切，放大后拖动可移动视野。直播只接收视频。手选「家庭网关」才会使用已有的网关配对。
- 直播时点上方「清晰度」，可按镜头选择「自动」「高清」「流畅」。默认自动优先高清。实际档位和分辨率在画面呈现后显示。回退时点原档可重试。高清源的本地放大直接从原图取样，详见[清晰度说明](https://github.com/WangZhuo2015/twilight-xiaomi-camera/blob/main/adapters/x08c/apps/miot-README.md#直播清晰度)。
- 小米智能摄像机 4 变焦版直连后，点「设备变焦」可选广角 1×、长焦 3×、6×、9× 或拖动滑条。点「常看位置」可以让摄像头转到米家中保存的位置。切换镜头或断流后，原镜头的按钮会失效。详见[操作说明及授权范围](https://github.com/WangZhuo2015/twilight-xiaomi-camera/blob/main/adapters/x08c/apps/miot-README.md#直播中的设备变焦与常看位置)。
- [Apple Music](https://github.com/WangZhuo2015/twilight-apple-music/blob/main/adapters/x08c/apps/apple-readme.md#暮光本机音乐) 左栏切换搜索、资料库和最近播放，右侧滚动歌曲或封面。搜索使用本机中英文键盘。点一首歌会从这一行接着播放。底部迷你播放器直接切歌、调节音量和查看歌词或待播。点封面、歌名或上拉封面进入全屏，收起后保留原来的浏览位置。左上角回到时钟并保留当前播放。左下角「账户 → 停止并退出」关闭播放器并保留登录。
- 点「账户」查看本机状态。只有明确点登录时才进入官网。若 Apple 暂未开放资料库，可以沿用当前登录[检查订阅并重试](https://github.com/WangZhuo2015/twilight-apple-music/blob/main/adapters/x08c/apps/apple-readme.md#资料库打不开时)。留在受阻的资料库分类页会自动复查，最多三次。后台仍需要本机 Chrome 和 Apple 的有效音乐授权，出现「试听」表示未获得完整播放。

## 运行结构

`src-tauri` 包含 Rust 宿主和本地命令校验，`web` 是内嵌的页面和触控逻辑。WebKitGTK 使用独立的 UID、临时目录、带授权的私有 X11 显示和隔离的网络空间，只加载打包的页面。Tauri 进程没有公开 HTTP 接口。命令走继承的 Unix socket，前端不接收配对文件、形象原片、摄像头地址或浏览器凭证。

`service` 在音响上运行，使用 Python 对接现有配对、SDK、按键、网络、音量、输入法和显示驱动。视频与形象走独立显示层，像素不经过 JSON。授权窗口、Chrome 内的触摸工具栏和原有故障恢复桌面继续使用板端组件。安装包不包括 SDK 形象资源、聊天记录、个人账号或厂商驱动。

WebKitGTK 通过专用的 GLES 适配层使用 PowerVR GE8300。帧可通过线性 DMA 缓冲传回，Rust 侧提交完整画面，NEON 转换更新区并旋转到 800 × 1280 面板。保留 XWD 读取路径。只把适配库挂载到独立运行环境，切勿覆盖系统或 Chrome 的库。H.264 的 VDEC 是另一条硬件路径。当前 H.265 直连仍使用软件解码。

## 从源码构建

在 Apple Silicon 上准备 Rust、Zig、Homebrew LLVM、Python 3、Node.js 和常用归档工具。从此目录运行。复用已有依赖时可指定 `X08C_INPUT_CACHE` 和编译好的 FFmpeg 7.1.3 目录 `FFMPEG`。输出必须是尚不存在的绝对路径。工作区组装器会解析背景图链接。

```sh
node --test tests/*.test.mjs
python3 -B tests/camera_service.py
python3 -B tests/preview_service.py
python3 -IB tests/catalog_service.py
python3 -IB tests/music_service.py
python3 -IB tests/runtime.py
export X08C_OUTPUT="$PWD/../twilight-out"
sh build-arm64.sh
(cd "$X08C_OUTPUT" && shasum -a 256 -c files.sha256)
shasum -a 256 "$X08C_OUTPUT/files.sha256"
```

目标为已运行 ARM64 R8 的音响。安装器校验的原启动脚本和 9 个板端 Python 模块与 安装器内置的 R8 基线 一致。另有 3 个二进制文件按安装器中的摘要核对。保留设备上通过校验的 `/x08/apps`，单独构建和部署暮光。直接把主分支的 apps 目录覆盖到设备会破坏这些基线。

需要匹配的双显示层、GE8300 启动检查、音响本地 Chrome 和已验证的 Debian 公共库。运行时的附加依赖固定在 `webkit-debian-arm64.json`。板端运行 `python3 -IB install-runtime.py` 会核实当前运行时或建立 `/x08/twilight-runtime`。首次建立时还需同目录或相邻 apps 目录中的 `apple-debian-arm64.json` 和 `build-apple-runtime.py`。只链接匹配的公共库，排除浏览器用户目录。

## 安装和恢复

以下命令在音响本机控制台执行。将完整构建输出解包到仅 root 可写的目录 `$SRC`，使用构建时单独保存的清单 SHA-256 作为 `$SHA`。保留可执行位。不要从待校验的文件自动选取期望值。

```sh
python3 -IB tests/overlay_test.py install-overlay.py "$SRC" "$SHA"
python3 -IB install-overlay.py stage "$SRC" "$SHA"
python3 -IB install-overlay.py check "$SRC" "$SHA"
# 在旧桌面空闲、无直播和播放时启用
python3 -IB install-overlay.py enable "$SRC" "$SHA"
```

`stage` 会校验 R8 基线，写入独立目录，留存旧启动入口。已有不同版本会拒绝覆盖。`check` 只核验安装内容。`enable` 更新启动入口和标记，下次桌面启动时才会加载。它不会终止正在运行的应用，不写引导分区。启动前会等待本机图形验证，失败时回到 R8。可通过 `/run/x08-twilight.state` 核对进程、页面、显示更新数、形象更新数和单调时钟。这个状态文件不含用户文字。

如需回退，在桌面空闲时用相同安装器和版本执行 `python3 -IB install-overlay.py restore "$SRC" "$SHA"`。出现启动故障时，可在本机控制台创建 `/x08/twilight/disabled` 使下一次启动直接使用 R8。若仅需排查直接帧传递，可创建 `/x08/twilight/use-xwd`，下次启动走 X11 读取路径。保留 `rollback`、应用数据和运行库。

## 单独更新摄像头界面

在已启用暮光的音响上，先确认直连服务已更新到支持设备控制的 `miot_service.py` 和 `miot_local.py`。旧版服务仍能预览，但不会提供额外的按钮。不要复制账号目录。

将与现有版本匹配的完整 `files.sha256` 清单和以下四个文件放在 `/x08` 下独立的 0700 暂存目录，保留相对路径。构建时要保留音乐和其他页面的代码，因为 Tauri 将全部前端资源编入同一个可执行文件。

- `x08/twilight/bin/twilight` 和 `x08/twilight/bin/live-view`，0755
- `x08/twilight/service/camera.py` 和 `x08/twilight/service/preview.py`，0644

确认当前桌面空闲、没有播放任务之后，用来自构建端的清单摘要和已核验的安装器执行更新。

```sh
python3 -IB install-overlay.py camera-ui "$SRC" "$SHA"
python3 -IB install-overlay.py check "$SRC" "$SHA"
```

安装器拒绝其他文件和资料库清单的变化，交换目录后重新验证，原版本保留在 `$SRC/previous`。只在空闲时正常退出桌面服务，等待 init 重新启动，核实页面、心跳和新版本。如需回退，将原清单和对应的四个文件放进新的私有暂存目录，用原清单摘要执行相同命令。

### 同时更新音乐和摄像头

两个功能共用一个 Tauri 客户端。以经核验的音乐版本为基础，将摄像头前端一同编译，使用 `media-ui` 一次交换完整桌面。当前带资料库的合版包括以上四个摄像头文件、`bin/apple-music`、`bin/apple_catalog.py`、`bin/apple_catalog.js`、`service/music.py` 和 `service/supervisor.py`。后五项也位于 `x08/twilight` 下。播放器为 0755，其余四项为 0644。保留完整旧版清单和对应的九个文件，用于同样的反向更新。

```sh
python3 -IB install-overlay.py media-ui "$SRC" "$SHA"
python3 -IB install-overlay.py check "$SRC" "$SHA"
```

升级与回退都保留用户资料。安装器不重启当前桌面，待播放和其他前台任务结束后再正常退出桌面进程。重载后核对 `enabled`、桌面心跳和可执行文件。

## 单独更新音乐启动器

已启用暮光时，如果新清单只改变 `x08/twilight/bin/apple-music`，可以单独更新。将新清单和启动器按原有目录结构解压到仅 root 可写的目录，校验安装器和清单摘要后执行以下命令。

```sh
python3 -IB install-overlay.py music "$SRC" "$SHA"
python3 -IB install-overlay.py check "$SRC" "$SHA"
```

安装器核实当前完整安装、R8 依赖和其他文件的摘要，按文件替换并回读。写入报错会恢复原启动器、清单和启用标记。正在运行的浏览器继续用原版本，退出音乐再打开才会加载新版。需要撤回时对原包和原清单摘要执行同一组命令。安装期间请保持供电。

### 音乐面板和浏览器联合更新

当面板和服务的消息协议一起更新时，准备一个位于 `/x08` 下、归 root 所有、权限为 0700 的独立临时目录。变量 `SRC` 指向这个目录，`SHA` 为可信来源给出的完整 `files.sha256` 摘要。除完整清单外，保留以下文件的原始相对路径和权限。

- `x08/twilight/bin/twilight`，0755
- `x08/twilight/bin/apple-music`，0755
- `x08/twilight/service/music.py`，0644
- `x08/twilight/bin/apple_catalog.py` 和 `x08/twilight/bin/apple_catalog.js`，0644。两项必须成对提供，回退到无此模块的 26 项旧版清单时一并省略。

在已启用的暮光桌面空闲、浏览器和媒体任务都已关闭时操作。先核对安装器摘要和清单摘要，再运行以下命令。

```sh
python3 -IB install-overlay.py music-ui "$SRC" "$SHA"
python3 -IB install-overlay.py check "$SRC" "$SHA"
```

安装器核对所有文件和目录，拒绝其他模块的差异。它用硬链接复用未变化的文件，通过一次目录交换启用完整版本。交换后校验失败会恢复原目录。成功时，旧目录保存在 `$SRC/previous`。安装器不会结束进程。保持桌面空闲，正常退出由 init 管理的原暮光桌面服务，待其重新拉起，再检查 `/run/x08-twilight.state` 的新进程、页面和心跳，以及新清单摘要。验证完毕后再清理临时目录。

如需回退，使用另一个权限相同的临时目录，将旧清单放在根目录，按目标清单放好对应的三个或五个文件。使用旧清单摘要执行同一组命令并重新加载空闲桌面。不要用 `restore` 回退单次音乐更新，该操作会切换整套桌面到 R8。

## 在音响上复验

以下测试使用隔离窗口和内存输出。为避免争用，仅在没有另一个暮光 Tauri 实例或 Chrome 时执行。可从临时测试目录运行，测试目录和发布目录分开。

```sh
python3 -IBu tests/kiosk_local.py
python3 -IBu tests/kiosk_handoff.py
# 实际 Tauri 程序和隔离画面，模拟权限恢复。无需账号、网络或音频输出
python3 -IBu tests/music_recovery.py
# 需要已配对、本机已同步动态形象，使用合成消息和模拟通话事件
python3 -IBu tests/installed.py --local
# 继续测试心跳、形象、手势和桌面重入，约三分钟
python3 -IBu tests/installed.py --local --soak
# 将两层像素、触控和背光状态重定向到临时内存，检查旋转、颜色和唤醒
python3 -IBu tests/planes_local.py --local
# 本机模拟语音线路，走 R8 的通话协议和状态机
python3 -IBu tests/voice_loop.py --protocol
# 再用本机配对的形象，从触控到字幕和画面逐项检查
python3 -IBu tests/voice_loop.py --local
# 使用合成 H.265 样本验证镜头切换、缩放、控制条和返回
python3 -IBu tests/camera_loop.py
# 通过隔离窗口点按清晰度、设备变焦、滑条与常看位置，不连接真实设备
python3 -IBu tests/camera_loop.py --controls
python3 -IBu tests/camera_loop.py --soak
```

在 ARM64 开发机可单独编译 `tests/highres_test.c`，用合成纹理验证两种高分辨率、各倍率、行距和颜色转换，追加 `--bench` 只测绘制耗时。`tests/output_test.c` 使用 pthread，固定绘制线程的时序，验证积压时只保留最新可显示帧，以及退出时资源回收。

`python3 -B tests/highres_stream.py --make "$DIR"` 用 FFmpeg 生成两种高分辨率样本。把样本、这个脚本与 `../apps/camera-hevc-test.py` 放在音响的同一临时目录，进入目录运行 `python3 -IBu highres_stream.py . --decoder /x08/twilight/bin/live-view`。测试只打开本地管道、隔离网络内的 Unix 套接字与内存画布。它覆盖 4K 15/20 帧、2880×1620 15 帧，含三种倍率。统计中的 `local_p95_ms` 从压缩数据到达播放进程计到绘制完成，未计入镜头采集、网络或屏幕刷新时间。

语音测试用本地事件和内存输入输出替代远端服务和声卡。`--local` 在隔离的 Tauri 窗口触发通话确认，检查两次麦克风状态确认、中央形象动作、字幕显隐、打断、挂断、回到原会话和桌面。两项测试都不采集音频。

摄像头测试在开发机执行 `python3 -B ../apps/camera-hevc-test.py --make "$DIR"` 生成样本。把 `848.hevc`、`1280.hevc`、`../apps/camera-hevc-test.py` 和 `tests/` 放在音响同一个临时目录内，进入该目录执行命令。用 `--soak` 时每路播放 450 秒。如需提前退出，在该目录创建空文件 `stop-camera-test`。测试用合成帧和内存画面，走安装包的触控操作、R8 的视频队列和本机解码器。

测试高清触控可在开发机用 `camera-hevc-test.py` 的 `make` 函数生成 15 帧的 `3840.hevc` 和 `2880.hevc`，高度各为 2160 和 1620。将样本放到同一临时目录，运行 `python3 -IBu tests/camera_loop.py --controls --hd-width 3840`，再换成 `2880`。测试逐次核对首屏、切档、切换镜头和返回列表，短时返回复用目录，长播退出后重新读取。

2026 年 12 月 27 日，板端隔离测试覆盖 30 个界面状态和 67 个服务及显示检查。Tauri 和 WebKit 进程都持有 PowerVR 渲染设备。此时旧版 HEVC 直播仍在运行。
