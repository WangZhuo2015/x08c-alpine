# 暮光 · X08C Linux 原生应用

新版入口见 [暮光 Tauri 2](../twilight/README.md)。启用后，desktop-entry 等待图形验证，先启动 Tauri 窗口，失败时恢复下文的 R8 桌面。两版共用音响上的配对数据和板端服务。

以下记录 R8 的界面、历史版本和维护工具。R8 由 desktop.py 使用 Python 和 Pillow 绘制。经典桌面与视频解码器保留在静态 AArch64 程序 x08-native 中，使用 /dev/fb0 和 Linux evdev。桌面、时钟、触控校准、Muse、米家直连和本机音乐入口不依赖 Mac。触控采用单指按下，每次松手后才接受下一次。应用持有显示锁时，时钟暂停重绘，退出后自动恢复。

## 桌面返回与 Muse 首帧

内存可用空间达到 230 MiB 时，桌面在空闲时启动一次性 `muse.py --standby`。它会在本机内存中准备当前配对的动态形象静帧、透明前景和相邻阅读页。可用内存超过 480 MiB 且已授权动态形象时，并行预解码一个 idle 循环，完成后最多保留 32 MiB 匿名帧。闲置期间每 10 秒复核一次，低于 384 MiB 或记录与素材变化时关闭缓存。待命不握有显示层或输入设备，不跟随云端，不收音。点按打开会话时再次核对配对、记录、设置和形象。点「问 Muse」则直接丢弃预排页。待命进程每次只接受一个命令，桌面关闭管道时自行退出。冷启动、静态头像和单层模式仍可使用。预载进程会占用部分内存，引入预解码之前独立启动一次测得 RSS 约 93 MiB，含共享页，不包括新增的匿名动画帧。

桌面在未显示播放信息、无计时任务且状态未变时复用已旋转的首页。应用返回后仍重新写入前后层。音响源码测试 `muse-startup-test.py` 用临时配对和匿名内存校验页面失效、缓存像素及桌面返回。另运行 `panel-test.py` 与 `desktop-test.py`。这些耗时未包含 LCD 实际扫描。

## MT8167 视频解码

x08-native 有两条相互独立的路径。镜头列表中的「低延迟」使用 FFmpeg，硬解模式按需启动本机 VPUD。V4L2 路径使用 MT8167 有状态解码器、MMAP 双队列、分辨率事件和 MM21 分块输出。代码在 vdec.h 和 mm21.h。只解析第一幅关键画面的尺寸、颜色矩阵和量化范围时使用一次 FFmpeg 解码，这一帧的 CPU 输出不参与显示和硬件统计。画面显示和计数均由 CAPTURE 队列返回的有效缓冲区触发。vdec_frames 也包含随后因过期或参考帧策略跳过的输出，frames 是实际完成转换的数目。

首个 IDR 暂存于有界缓冲区，用其真实尺寸调用 OUTPUT 和 CAPTURE 的 VIDIOC_S_FMT，之后的输入继续直接读取到 MMAP。Coral 的 mtk_vcodec_dec.c 在 CAPTURE 格式设置时发送 SET_PARAM_FB_NUM_PLANES，vdec/vdec_common_if.c 的 get_pic_info 依据该值复制平面长度。初始 MM21 两平面请求成功后才申请输入队列，事件之后仍用 G_FMT 和 G_SELECTION 的 COMPOSE_DEFAULT 核对实际输出。拒绝格式替换。

内核接口参见 [V4L2 有状态解码器](https://docs.kernel.org/userspace-api/media/v4l/dev-decoder.html) 和 [Linux MM21 格式](https://docs.kernel.org/userspace-api/media/v4l/pixfmt-yuv-planar.html)。本机代码按 [Coral 驱动 d51d089](https://coral.googlesource.com/linux-mtk/+/d51d089ea374565aa06342dd4eba8ba77011b27f/drivers/media/platform/mtk-vcodec-mt8167/) 中的 G_SELECTION 约定读取可见区域。只支持起点为零的 1280×720、848×480 两种可见尺寸，分配高度须为 32 的倍数。拒绝不一致的步幅、短缓冲区和 MT21C 压缩输出。码流单包上限 2 MiB。重置参考链、分辨率再次变化或硬件进程失败时结束这次解码，普通播放在同一镜头后续重连使用软件解码，仍须等待关键帧。

修正显示归属的 B 槽已完成真机硬解与长播。硬解节省 CPU，本机处理延迟约多一帧。可从镜头列表切回「低延迟」。VPUD 启动器校验内核、显示状态、固件与 M4U，检查两个 IPI 接收线程就绪后才允许打开解码器。固件随预览退出，在镜头切换间复用。硬件不合格时普通播放使用软件解码。应用偏好保存在 /x08/camera/vdec.enabled。只有经过验证的机器启用此项。

独占测试时从 /x08/apps 运行 `python3 -B miloco_local.py --measure 900 --camera 1 --offscreen --vdec`。此命令会连接配对镜头并离屏解码，不写录像、不自动切换软件。核对有效硬件输出、帧数、错误、时延漂移与 VDEC 中断。

在构建机运行 `python3 -B camera-fixtures.py "$OUT" --recovery` 和 `python3 -B camera-fixtures.py "$OUT" --small`。将 recovery.au、small.au 和测试程序放入音响的独立临时目录，再从该目录运行以下检查。mm21-test 用独立逐像素公式检查分块、旋转、缩放和边界。vdec-test 用内存队列和模拟 ioctl 检查格式、帧标签及资源释放。两者都不提供硬解验收证据。仅在没有 /dev/video0 的音响上运行 `PYTHONPATH=/x08/apps python3 -B miloco-decode-test.py /x08/apps/x08-native`，校验真实默认解码、严格模式拒绝和再次播放。测试文件不进应用包。

## 直播中断与重连

启动时等首个关键帧最多 15 秒。每次连接至少交付 30 个允许呈现的包，且首尾间隔达到 8 秒，才按稳定播放处理。稳定后 H.264 连续 3 秒、H.265 连续 5 秒收不到包时关闭旧连接。有包但还在重建参考帧时，总等待时间最多 6 秒。短连接也使用 6 秒。主动退回、切换镜头、连接关闭不等这段超时。已稳定的连接断开或首次追赶积压时，清理旧连接后只等 100 毫秒重试。连续失败按 1、2、4、8 秒退避，单次不超过 8 秒。每段重新等关键帧。等待时间不包含握手、关键帧和解码。

在构建机执行 `python3 -B camera-fixtures.py "$OUT" --recovery` 生成无声 720p 片段。复制 recovery.au、miloco-interrupt-test.py、新版 miloco_local.py 和原版 before.py 到音响独立目录。在该目录执行 `python3 -Bu miloco-interrupt-test.py before miloco_local`。脚本在无网络命名空间内调用音响的 camera-ram，分别测量主动关闭和无包超时，校验显示前的输出帧数及两次连接的关闭顺序。单独验证新版可省略 before。另运行 miloco-local-test.py、miloco-lag-test.py、miloco-pacing-test.py 验证输入、重连和长时积压处理。最后一项使用模拟时序和管道接收器，不测显示器。

## 直播完成时间

在音响应用目录使用 `python3 -B miloco_local.py --measure 900 --camera 1 --offscreen` 可让已配对镜头走真实接收、解码和旋转流程。请在镜头空闲时使用，避免额外拉流。画面只写入进程内存。与 `--display` 互斥，两者都省略时只统计接收与交付。生产播放仍使用原 12 字节头，离屏路径另传入 8 字节视频时间戳。`render_drift_ms` 是完成绘制的时刻相对视频帧时间轴的变化量。连续段超过或等于 200 帧后对比开头和结尾各 100 帧的中位数。这一指标不能给出摄像头曝光到用户目视的总延迟。

## Muse 消息跟手翻页

翻页过程中使用原来的三页缓存。前层只移动聊天的正文窗口，逻辑坐标为 [444,1256) × [125,658)。使用设备树核验过的 fb0 和 `muse_slide`，直接从两个已旋转的 RGBA 页面连续复制到当前屏幕。没有相邻页、绘制库版本不匹配或无法映射时沿用松手翻页。正文以外的触点不会预览。翻页最终位置仍由原手势判断决定，取消时恢复原页。未读状态与页码仍按正式翻页后的位置更新。缓存预排过程中在文本行之间处理形象更新，新的触点和待处理事件会终止收尾动画。

在音响上将 `muse-slide-test.py` 单独放在临时目录，使用 `cd /x08/apps`，执行 `python3 -Bu - --avatar < /临时目录/muse-slide-test.py`。参数 --avatar 仅适用于已缓存动态形象且开启动画的设备。省略它可测无形象模式。脚本使用独立网络命名空间、内存前后层、生成的消息、本地缓存形象和模拟 evdev 事件，检查四方向裁切、回拖、丢失触摸、缺失缓存和帧截止时间。每次滑动生成 12 次移动，输入速率 60 Hz。first_change_ms 从送入按下事件起算，计至第一次消息区绘制完成。release_to_settle_ms 从送入抬手事件起算，计至最终页面写完。两者不包含实际面板扫描、触控芯片和 LCD 响应。

## Muse 显示验证

在音响上把源码目录的 `muse-render-test.py` 和 `muse-render-bench.py` 放到空的临时目录。分别用 `PYTHONPATH=/x08/apps python3 -B muse-render-test.py` 和 `PYTHONPATH=/x08/apps python3 -B muse-render-bench.py` 验证正式安装的应用。前者逐像素比对 ARM64 NEON 旋转、中文排版和缓存失效，后者用临时消息测量排版、绘制、旋转、复制与输入。测试不访问配对记录或屏幕。时间单位为毫秒，复制目标为匿名内存。仅在前后翻页都已预排时使用 warm-turn，连续前进看 next-hit 和 prepare。两者都不包含真实触控和面板刷新时间。

## Muse 消息回归

实时跟随更新会替换正文和分页。同一配对、同一形象文件及动画设置下，双层阅读页继续使用原有解码器与播放时间。切换设置、切换配对、离开阅读器或图层失效时释放播放资源。工具栏和旋转后的头像透明窗口仅在当前形象存活期间复用。更新多行正文时在行间检查动画时钟。

用已配对且缓存了待机短片的音响测试时，将 muse-continuity-test.py 放入独立临时目录，从该目录运行 `PYTHONPATH=/x08/apps python3 -B muse-continuity-test.py`。测试要求有建立独立网络命名空间的权限，可用内存需足以启用 24 Hz。默认断言整个会话仅启动一个解码器。仅测历史版时设置 X08_BASELINE=1 以记录原有重启次数。测试使用临时状态目录、合成对话和内存画面，不记录头像像素。

在音响独立临时目录执行 `PYTHONPATH=/x08/apps python3 -B muse-follow-test.py`，验证新消息定位、手动刷新、更新与读取同时发生、同文不同编号、阅读时收到多条新消息、触控等待与跟随管道、局部刷新失败回退和三页缓存。使用合成消息、匿名管道和内存画面。整页计时含绘制与旋转，三页状态更新时间含局部绘制、旋转和写入缓存。两项都不含实际屏幕或网络。

把 `muse-reply-test.py` 和 `muse-input-test.py` 放到音响的独立临时目录，分别执行 `PYTHONPATH=/x08/apps python3 -B muse-reply-test.py` 与 `PYTHONPATH=/x08/apps python3 -B muse-input-test.py`。前者通过子进程、管道与模拟触摸验证取消、超时、返回、语音重试和回复定位，并逐像素核对等待页局部刷新。计时包含绘制和旋转，单位为毫秒。后者通过模拟会话验证 SDK 事件与历史记录的对应关系，缺少 SDK 时跳过相应测试。两组都不发送真实消息。

## 本机操作

- 轻点时间进入纯时钟。网络、夜间配色和设置入口在右上角。偏好保存在 /x08/desktop.json。计时器可选 1 至 90 分钟，/x08/timer 的正值表示结束时间戳，负值表示暂停时剩余秒数的相反数，零表示取消。到期返回桌面后显示提醒，无提示音。
- 桌面异常退出或 /x08/classic 存在时，启动器转交经典桌面。后者只支持原有计时选项。其他 USB 子命令直接转交 x08-native。
- 从 USB 控制台运行 /x08/apps/x08 calibrate 时，依次点四角和中心的高亮圆点。180 秒超时，只有方向唯一且五点都符合时才更新 /x08/touch-map。X08C 实测方向 3，对应横屏 x = 1279 − 原始 y，横屏 y = 原始 x。原始范围约 800×1280。
- [Muse](https://github.com/WangZhuo2015/twilight-muse/blob/main/adapters/x08c/apps/muse-使用说明.md) 的本机程序在板端用 Python 和 Pillow 排版中文，使用随应用打包的 Muse Gadget SDK。点 Muse 进入实际会话，点「问 Muse」直接输入。配对和同步均由用户主动触发，手机新配对仍需系统蓝牙与网络可用。现有配对可直接连接，详见 [Muse 直连与同步](https://github.com/WangZhuo2015/twilight-muse/blob/main/adapters/x08c/apps/muse-使用说明.md)。打包须包含 SDK 的 data/guide.md。运行 python3 -B muse-direct-test.py 离线校验 DNS 范围、地址选择与缓存。没有将 Mac 的任何账户或聊天放入安装包。
- [Apple Music](https://github.com/WangZhuo2015/twilight-apple-music/blob/main/adapters/x08c/apps/apple-readme.md) 使用音响的独立 Chrome ARM64、Xvfb 和 PulseAudio 打开官方网页。本机播放面板通过私有媒体会话读取播放状态并支持切歌、暂停、进度和音量控制。原 Chromium 保留。真实登录、授权歌曲播放和外放仍待验收。

## 米家摄像头

正式入口使用音响内的 [MIoT 服务](https://github.com/WangZhuo2015/twilight-xiaomi-camera/blob/main/adapters/x08c/apps/miot-README.md)。开机自启、授权、续期、镜头列表、播放与重连都由本机完成。需要可以连接米家的网络。操作、按键与 R8 断流对照见 使用和验收记录。

离屏实测使用 `python3 -B /x08/apps/miloco_local.py --direct --measure 900 --camera 1 --offscreen`，只统计本机直连。若要验证 H.264 硬解，另加 `--vdec`。H.265 流不会伪报硬件帧。下面不带 `--direct` 的历史测量命令仍针对原网关。

## 可选的 Miloco 家庭网关

仅在用户主动选择「家庭网关」时，桌面从音响 Wi-Fi 连接已配对的 Miloco 只读网关，通过 HTTPS 和 WSS 收取列表和 H.264 流。只有网关仍依赖 Mac。部署时将 另行生成的预览配对资料单独放在 /x08/camera/pair.json，目录和文件权限分别为 0700、0600，不包含在应用包。运行 `python3 -B /x08/apps/miloco_local.py --measure 300 --camera 1 --display` 可现场测完整链路，省略 --display 时只统计视频包。USB 控制台保留旧取流方式用于维护。摄像头不保存视频，积压时等待关键帧。主机用 Python 3、Pillow、NumPy 及本机字体生成镜头选择页面。运行 python3 -B control.py desk 后在音响上点摄像头，选择一路，轻点画面返回。终端 Ctrl-C 退出。control.py 还保留 USB 维护时的可选校时、计时和重做触屏校准功能。

## 运行依赖

新增输入与声音依赖用 `apk add --virtual .x08-speech alsa-utils mpg123 libpinyin py3-markdown-it-py` 安装。已有 Python、Pillow、Open Sans、文泉驿、py3-websockets 17 和 Muse SDK 依赖需保留。Apple Music 另见 apple-install。图层布局见 [显示及 GPU 核验](../graphics/README.md)。桌面加载的是本地 JPEG，打包仅复用 tauri-probe/dist 中的画面资源，不启动 WebKit。

## 编译

使用 [FFmpeg 7.1.3 源码](https://ffmpeg.org/releases/ffmpeg-7.1.3.tar.xz)，本次压缩包 SHA-256 为 f0bf043299db9e3caacb435a712fc541fbb07df613c4b893e8b77e67baf3adbe。参见随附许可及 ffmpeg.sh。以下命令在 apps 目录执行，FFMPEG 指向展开后的源码，OUT 为独立输出目录，两个路径均使用绝对路径。依赖 Zig、LLVM 和 Python 3。

```sh
src=$PWD
# SDK 指向固定提交的独立临时源码目录，见下文。
bash build-wake-arm64.sh "$SDK"
cp "$SDK"/linux/wakeword/build/{libmuse_wakeword.so,libvoicevad.so,webrtcvad.LICENSE,wake-notices.txt} "$OUT/"
(cd "$FFMPEG" && sh "$src/ffmpeg.sh")
FFMPEG="$FFMPEG" OUT="$OUT" sh build.sh
OUT="$OUT" sh build-avatar.sh
zig cc -target aarch64-linux-musl -mcpu=cortex_a35 -O2 -ffunction-sections -Wl,--gc-sections -s -static -I"$FFMPEG" touch-test.c -o "$OUT/touch-test"
zig cc -target aarch64-linux-musl -mcpu=cortex_a35 -O2 -ffunction-sections -Wl,--gc-sections -s -static -I"$FFMPEG" camera-test.c -o "$OUT/camera-test"
zig cc -target aarch64-linux-musl -mcpu=cortex_a35 -O3 -UNDEBUG -s -static color-test.c -o "$OUT/color-test"
zig cc -target aarch64-linux-musl -mcpu=cortex_a35 -O3 -s -static color-bench.c -o "$OUT/color-bench"
zig cc -target aarch64-linux-musl -mcpu=cortex_a35 -O3 -UNDEBUG -s -static mm21-test.c -o "$OUT/mm21-test"
zig cc -target aarch64-linux-musl -mcpu=cortex_a35 -O3 -s -static -I"$FFMPEG" vdec-test.c "$FFMPEG/libavcodec/libavcodec.a" "$FFMPEG/libavutil/libavutil.a" -lpthread -lm -o "$OUT/vdec-test"
python3 -B bench.py "$OUT/frames"
python3 -B pack.py "$OUT" "$RELEASE" > "$RELEASE/应用文件.sha256"
```

唤醒库使用原 Android 版固定的 [Muse Gadget SDK 提交](https://github.com/meta/muse-gadget-sdk/tree/dfff3ea5e2b97b493b0b6495cb290dd2221662ed)，只需 linux/wakeword 和 esp32/components/muse_wakeword。构建脚本在 macOS 上使用 Zig 交叉编译 ARM64 musl 库。对临时展开的 ExecuTorch 头文件调整 __assert_fail 声明以匹配 musl。SDK 脚本校验三份依赖，WebRTC VAD 沿用 station/vad-build.sh 的校验值。已有校验包时可在 SDK 路径后传 --offline。模型训练材料归属和依赖许可证随应用发布。

在音响独立临时目录放入 muse-wake-test.py 和旧 APK 里的 assets/sample.pcm（命名为 wake.pcm），执行 `PYTHONPATH=/x08/apps python3 -B muse-wake-test.py`。这会使用原 SDK 和本机共享库，模拟麦克风与发送。缺少样本时会跳过两项原生验证。测试程序与样本不打包。

### 视频性能核对

在板端空目录放入 `miloco-switch-test.py`，用 `PYTHONPATH=/x08/apps python3 -B miloco-switch-test.py` 检查镜头列表完成通知和中途返回。使用真实输入等待逻辑，触摸源替换成管道。两份旧版模块分别命名为 oldlocal.py 和 oldoverlay.py。加 `--compare` 会对照 12 张连接状态页，加 `--baseline` 则使用旧版本执行。

只有桌面空闲且已持有测试所需权限时才用 `--covered`。需要同目录下的 camera-ovl-test.py、miloco-music-test.py 和下文中的 recovery.au、small.au。测试使用原生解码器和后层，桌面遮挡预览画面，前层控件写入内存。每次切换都会核对当前连接页，结束时检查后层恢复、读屏次数与解码器退出情况。在隔离网络中运行时，应保留隔离前的 Wi-Fi 状态用于桌面还原。

在 ARM64 音响运行 color-test 和 color-bench。前者用标量采样结果检查两种分辨率的颜色、缩放、旋转、边缘和行距，后者只计入转换和匿名内存写入，每组 60 帧，单位为毫秒。

完整路径需要真实的 OVL 双图层和闲置桌面。构建机执行 `python3 -B camera-fixtures.py "$OUT"` 生成两段无声 H.264 测试片。将 1280.au、848.au、camera-ovl-test.py 和候选程序 x08-native 放入音响独立临时目录。确认没有计时任务，在该目录运行 `PYTHONPATH=/x08/apps python3 -B camera-ovl-test.py /x08/apps/x08-native ./x08-native`。测试持有显示锁，用不透明桌面遮住后层，每轮暂占屏幕约两秒。脚本直接写入后层并比较各自末帧的校验值，结束后恢复桌面。交换程序顺序可复核。测试素材及脚本不进应用包。

### Muse 形象解码

2026-12-26 已将 Android 同屏布局接入普通会话和无记录首页。左侧动画的逻辑坐标为 (76,147)，原有通话和唤醒继续用 (792,164)。缓存的是带透明窗口的三页正文，窗口下方单独刷新待机光带。未找到短片时保留头像，显式选择静态头像会同时停止光带和视频。隐藏目录、退出阅读、切换到形象管理与通话时释放独占显示资源，返回后重新读取当前配对的缓存。

首页和聊天页在 MemAvailable 大于 200 MiB 时以 24 帧/秒解码，最多 240 帧，约 57 MiB。当前真实短片各 119 帧，占 28.24 MiB RGB 缓冲。通话、消息、唤醒与朗读采用支持局部刷新的正式入口且创建界面时 MemAvailable 大于 260 MiB，会选用相同的 24 帧/秒上限。其余情况按 10 帧/秒处理。内存门槛给音频与解码留出空间。请将 muse.py、muse_ui.py、muse_text.py、muse_avatar.py 和 avatar-decode 同步更新，旧解码器不识别 --smooth 参数。用 python3 -B muse-profile-test.py 核验本机已有形象，需已配对、有待机动画且未手动选择静态。脚本不连接网络，不导出媒体，不向面板写入测试画面。

对已启用双层输出的 24 帧形象，切换短片时在当前 Stage 内最多保留两段已解码完成的备用短片，合计不超过 64 MiB，不包含当前播放缓冲。每次切换先按当前配对重新读取短片，内容摘要一致才从首帧重播。解码进程未退出、退出失败、帧不完整或内存不足时丢弃缓存。切换及动画播放期间会检查 MemAvailable，降到 320 MiB 或以下时回收备用短片。重新加载、退出时关闭所有缓存。这里的缓存只使用匿名内存，不写入账号目录。

在音响正式目录中执行 `python3 -B - < /临时目录/muse-phase-test.py`，使用已配对的本机待机、聆听和工作短片检查六次状态变化。需动态形象开启，内存满足高帧率条件。脚本隔离网络，只在匿名内存中比较图层，不创建真实通话。通话中的按钮布局未改变且后层在用时，只替换短片和更新变化区域，上一帧保持到新短片开始。不同时运行两个形象解码进程。缺片时恢复正常的整页绘制与静态头像。

正式入口直接运行 muse.py。全屏输出函数带有对应的区域输出函数，发消息和朗读不依赖模块的导入名称。只有使用本机输出、存在动态短片且两层布局通过校验时，才打开后层窗口。每次只保存和恢复后层中 288 × 288 的区域。前景保留原有圆形遮罩的反向透明度，字幕、计时与静音控件继续走前层。形象的 RGB24 帧从匿名内存读出，由 muse-blit.so 直接旋转并写入后层 BGRA。形象解码与旋转仍由 CPU 负责。视频缺失时使用静态形象，单层或原生库不可用时回到 Pillow 局部合成。

muse.py、muse_input.py、muse_avatar.py 与 muse-blit.so 一起部署。旋转 RGB 页面时必须强制第四通道为 255，Pillow 的 RGB 内部填充字节可能为零。RGBA 必须保留源透明度。muse-render-test.py 覆盖两种旋转分支，包括经过缩放、裁切和粘贴的页面。

形象解码器和摄像头使用的 FFmpeg 构建相互独立。小程序在运行时加载 Alpine 3.25 的 ffmpeg-libavformat、ffmpeg-libavcodec 和 ffmpeg-libavutil，已实测 9.1-r0。只读本机传入的 MP4 文件描述符，使用非特权用户，不接音轨，不访问网络。build-avatar.sh 只从已校验的 ARM64 开发包取头文件，需在独立的临时输出目录构建。重新部署时保证 /x08 和 /x08/apps 可穿越且 avatar-decode 模式为 0755。换 FFmpeg 主版本后须重新检查头文件、运行库和回归结果。

在主机独立临时目录中用下列命令制作静音解码测试输入。将这两个文件和 muse-avatar-test.py 放入音响临时目录，使用 `PYTHONPATH=/x08/apps python3 -B muse-avatar-test.py`。测试使用临时目录、虚拟形象接口、匿名内存屏幕。缺少样本会跳过原生播放检查。正式应用包不包含测试内容。

```sh
ffmpeg -f lavfi -i 'testsrc2=size=512x512:rate=25:duration=2' -an -c:v libx264 -pix_fmt yuv420p -threads 1 -crf 29 -preset medium -movflags +faststart sample.mp4
ffmpeg -f lavfi -i 'color=color=red:size=320x240:rate=10:duration=0.5' -an -c:v libx264 -pix_fmt yuv420p -threads 1 red.mp4
```

双层验收请将 sample.mp4、muse-plane-test.py、camera-ovl-test.py 放在音响独立测试目录。运行 `PYTHONPATH=/x08/apps python3 -B muse-plane-test.py` 对比两种方式在匿名内存上的开销、合成像素和故障回退。传入 --covered 可在桌面空闲时核对真实后层，先取得显示锁并用原桌面的不透明图像覆盖前层，完成时重绘原桌面。核对的是显示内存，最终面板叠加需目视检查。

RELEASE 是预先建好的发布目录，打包读取工作区 Twilight-X08C.apk 里的 Muse Python 源码和许可。应用包不含系统依赖、原厂固件及配对状态。板端主程序位于 /x08/apps，无线启动脚本位于 /x08/wlan。桌面和 Muse 的 Wi-Fi 设置由 wifi_ui.py 和 wifi_local.py 提供。start 和 saveclock 位于 /x08，inittab 位于 /etc。应用包含上述文件，替换启动文件前请先核对现有系统。touch-test 是独立的离线测试，只通过进程内管道构造事件，不向系统注入触摸。bench.py 生成 300 帧 720p 测试图案。将样本传至临时目录后用 /x08/apps/x08 camera < /tmp/frames 测吞吐，/x08/apps/x08 bench 测经典桌面。
