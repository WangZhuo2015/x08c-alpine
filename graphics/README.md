# X08C 的 GE8300 图形栈

## B 槽实机结果 · 2026-12-26

第 4 版 B 槽的按键、背光、GE8300 和应用验收见本机控制与米家直连。该版包含 mt8167-keypad-pwm.patch，重启后已核对按键中断和全局音量，两个显示层的 PWM 时钟均由内核持有。H.264 仍使用已验证的 VDEC，米家直连原始 H.265 使用本机软件解码。

前一版本以显示恢复与本机加速的镜像摘要、增量包与安装回读为准。初期 GPU 记录保留了驱动和用户态的原始验收过程。B 槽运行 Linux 7.3 ARM64，已验证 PowerVR Rogue GE8300、OpenGL ES 3.2、两种 DMA-BUF 全帧像素、Muse 页面处理、Chrome ANGLE 与两路摄像头的 MT8167 VDEC。用户已确认 B 槽实际显示，A 槽保留原内核。

应用以外的验证通过 gpu-local.py 在独立网络、挂载和 PID 命名空间执行。用户态首次打开前需要已核对的固件。muse-surface.h 复用相同 EGL 初始化，使用独立的 Linux 系统 DMA-BUF，渲染器通过继承的无名套接字返回描述符。客户端只在成对的 CPU 同步区间内访问这两块缓冲区。

## 显示合成与 3D 分工

2026-12-26 已在 X08C 将开机时启用的 OVL1 用作静态背景，OVL2 用作桌面前景。L2 仍在 /chosen 下保留 fb0，新增的 L1 是根节点下的 fb1。两个显示层的物理起点和通道顺序分别通过设备树核对。桌面在首次绘制、重新取得画面控制权或切换配色时写入背景，前景有透明区域。计时器每秒只更新 64,896 字节。用 `touch /x08/single-plane` 并重启桌面可强制回退，删除这个标志后恢复双层。Miloco 在双层模式下将视频写入 L1，L2 保持透明或显示播放操作栏。退出时还原两层。硬解使用 VDEC 处理 H.264，色彩转换与旋转由 CPU 完成。低延迟模式以软件解码。固定功能叠加层、PowerVR 3D 和硬件视频解码分别验证。

从已校验镜像生成更新镜像可运行 `python3 -B layers.py /路径/boot64.img.zst /路径/boot64-OVL.img`。脚本拒绝其他基线镜像，只输出文件，移除新增节点后重新反编译并比较完整设备树。两层数据回读与渲染匹配，面板最终合成效果仍需目视确认。

Apple Music 采用同一套显示节点校验和单层退路。后层保留网页，前层放置本机工具栏、键盘和播放面板。前后层的像素顺序相反，写入后层时按 BGRA 处理。仅窗口未变化时复用后层。显示控制器负责合成，网页本身仍由 Chrome 软件渲染。维护方式见 [Apple Music](https://github.com/WangZhuo2015/twilight-apple-music/blob/main/adapters/x08c/apps/apple-readme.md)。

Muse 动态形象在后层写入 288 × 288 的局部窗口，由前层的反向圆形遮罩和其余界面一起合成。前层不随每个视频帧重绘。原生库使用 NEON 旋转并转换颜色通道，CPU 解码。没有动态短片时保留单层前景，校验与回退见 [应用维护说明](../apps/README.md)。

## PowerVR

2026-12-26 RAM 诊断修订 0003 已将 Clark 的两路时钟来源对齐 X08C 真机采样。ARM64 构建器调用 accel_clocks.py 校验设备树，防止套用旧版的 SLOW、AXI 来源或改动引擎时钟上限。安装系统未改变，实际诊断启动仍待确认。实测和复查步骤包含当前速率、驱动选择器和验证限制。

在仓库根目录用 Python 3、dtc 和 zstd 运行以下只读检查。脚本只用于本机可信的原始 ext4 备份，内存保存非空块，不挂载分区，不导出二进制文件。库名和版本标记来自文件内字符串。

```sh
python3 -B graphics/stock-gpu.py "$BACKUP"
```

- 原机为 ARM32 Linux 4.4.146，启用 MTK ION、rgx clark 1.10ED。设备树给出 0x13000000/0x80000、0x13ffe000/0x1000、SPI 185 低电平、400 MHz、十路时钟和 MFG、MFG_2D、MFG_ASYNC 电源域。
- A 卷出现重建文件系统的标记。B 卷仍有原厂图形文件。libsrv_um.so 和 gralloc.mt8167.so 为 ARM32 Android 用户态，版本 1.10@5130912，BVNC 22.40.54.30。Alpine AArch64 不能直接加载这些库。该标识来自软件包，最终应在驱动探测时读硬件核对。
- B 卷 rgx.fw.signed.22.40.54.30 为 1,359,872 字节的 MIPS ELF。目标内核[固件解析](https://github.com/lscorcia/linux/blob/2fb2bc1fd01cec9dce5431e88c7a78cc5dc335f5/drivers/gpu/drm/imagination/pvr_fw.c#L95-L144)从倒数 4096 字节起读取头部，原厂值 0x02000000 与[要求的版本 3](https://github.com/lscorcia/linux/blob/2fb2bc1fd01cec9dce5431e88c7a78cc5dc335f5/drivers/gpu/drm/imagination/pvr_fw_info.h)不符。后面还需验证布局、开放驱动标志和完整 BVNC。仅改文件名无法加载。
- [Mesa 的支持表](https://docs.mesa3d.org/drivers/powervr.html)列出的 GE8300 均未受支持，且均非此 BVNC。需要获取适配该版本的主线固件和 Mesa 设备信息，并验证硬件实际绘制。Xvfb、软件 Vulkan 或成功点亮屏幕都无法证明 GPU 已参与绘制。
- [Coral MT8167 设备树](https://coral.googlesource.com/linux-mtk/+/refs/heads/master/arch/arm64/boot/dts/mediatek/mt8167.dtsi)的寄存器和中断与本机相同，[启动记录](https://github.com/google-coral/edgetpu/issues/588)有 22.40.54.30。[下游 KMD](https://coral.googlesource.com/linux-mtk/+/refs/heads/master/drivers/misc/mediatek/gpu/gpu_rgx/)有 m1.11_5516664 和 m1.9ED4917962，均与原机 DDK 不同。[构建规则](https://coral.googlesource.com/board-excelsior/+/refs/heads/master/packages.mk)将 excelsior-img-fw 指定为二进制包。可参考供电、时钟与初始化，未核实有可直接安装的匹配 Alpine 用户态。
- Coral 的[用户态目标](https://coral.googlesource.com/board-excelsior/+/refs/heads/master/arch.mk)为 arm64。[软件源模板](https://coral.googlesource.com/board-excelsior/+/refs/heads/master/multistrap.conf)指向 mendel-linux.org 的 BSP 仓库。本次查询该域名未解析成功，无法核验软件包是否仍可获取、是否包含匹配 EGL/GLES 及其 C 库依赖。

## VDEC 与 H.264 实播

在 B 槽进行的本地 VPUD 验证已启动固件 0.2.14。首次离屏 H.264 测试在设置格式时触发内核空指针。现行 add-video.sh 已加入 Linux 7.3 文件句柄修复，ARM64 虚拟机通过 7 个驱动回调测试。B 槽真机已完成 848×480 和 720p 硬解，各 75 帧与软解的旋转后画面摘要一致。晚间新版修正显示寻址后，在两路真实镜头分别运行 900 秒并核对帧计数与硬件中断。VPUD 只随摄像头按需启动和退出，内核不符、显示异常或固件服务不可用时保留软件解码。

stock-gpu.py 同时核对原机视频解码组件。原厂设备树的 `mediatek,mt8167-vdec` 在 0x16020000，范围 0x10000，SPI 184。原版 32 位内核启用 MTK_VIDEOCODEC_DRIVER，未启用 MTK_VPU_SUPPORT。原版 vendor_b 的 libMtkOmxVdecEx、libMtkOmxCore、libvcodecdrv 和 libvcodec_oal 都是 ARM32。视频配置列有 OMX.MTK.VIDEO.DECODER.AVC。未在原机 vendor/bin 中发现 vpud。

当前真机 resolved.config 未启用 MEDIA_SUPPORT、IOMMU_SUPPORT、COMMON_CLK_MT8167_VDECSYS 和 DRM。x08c64.dtb 有 vdecsys、larb 和 IOMMU 的描述，没有与原机相同的 vdec 节点。音响没有 /dev/video* 或 /dev/dri。新增设备树节点本身不能提供编解码器。

[联发科视频接口说明](https://genio.mediatek.com/doc/iot-yocto/latest/sw/yocto/app-dev/video/video-common.html)列出 V4L2、mtk-vcodec-dec 和 vpud 的依赖关系。其 [5.15 BSP 的 mtk-vcodec-mt8167 移植记录](https://gitlab.com/mediatek/aiot/bsp/linux/-/merge_requests/467/commits)针对 MT8365，依赖 VCU 和相应的 VPUD。没有证据表明这些二进制组件与 X08C 的 MT8167、当前 7.3.0 内核和 Alpine ARM64 匹配。板上 FFmpeg 仍用 CPU 解码。NEON 用于颜色转换、缩放、旋转和网页图像搬运。硬解验收应核实实际工作的设备节点、解码格式、硬件提交和返回帧、错误处理与延迟。

## 2026-12-26 第二次验证

旧系统仍为 OVL 双图层。新的 ARM64 构建说明和诊断记录 已覆盖 X04G 内核、X08C 补丁、MediaTek VCU、V4L2 解码和 Clark DRM。使用与 Coral 同一套 DDK 1.11.5516664。独立虚拟机复现并修复了驱动初始化阶段对无设备 DMA 的空指针访问。QEMU 通过 /init 仅证明启动路径。此前仅含 VDEC 的版本通过 fastboot boot 发送后未收到真机 USB 诊断，约 79 秒后回到原系统，A、B 原始哈希均未变化。没有将诊断镜像写入任何分区。

已另从 [Google Coral Mendel Eagle](https://dl.google.com/coral/mendel/excelsior/excelsior-eagle-20201210233645.zip) 官方归档核对 ARM64 用户态。为避免安装其他发行版的共享库，使用独立工作目录，输入文件名为 eagle.zip。仅限自行取得并获准使用的原件。需要 debugfs 和 readelf，禁止对非可信镜像运行可执行文件。

```sh
python3 -B "$GRAPHICS/coral-sparse.py"
python3 -B "$GRAPHICS/coral-runtime.py" fs check
zig cc -target aarch64-linux-gnu.2.28 -Os -s "$GRAPHICS/arm64-abi.c" -ldl -o check/abi
```

脚本读取 ARM64 ext4，不挂载分区。确认 libsrv_um.so 的版本和 BVNC 22.40.54.30、122880 字节固件和 libvpud_vcodec.so 的 H.264 接口。音响上临时目录内的 glibc 加载器对 vpud 完成依赖枚举，六个 PowerVR 与 EGL/GLES 共享对象通过立即重定位。测试未运行 vpud，未初始化 EGL，未触碰现有系统库。私有目录内不挂载 /dev，ABI 检查返回 77 为缺少设备节点。另在当前宿主系统确认没有 /dev/dri 或 /dev/video*。验证用临时目录已删除。无厂商二进制进入交付包。下一步需要真机驱动绑定、固件加载、GPU 离屏绘制回读以及真实 H.264 输入的硬件提交、中断、正确出帧与延迟对比。诊断镜像不含此用户态。

## 驱动源码复核

同一提交重新请求 Gitiles 生成的压缩包，tar 内时间戳可变化。构建阶段对每个归档的常规文件验证路径、权限和内容，按 Git 顺序重建根目录对象，同时按相对路径字节排序，连续拼接路径、零字节和文件的 SHA-256 原始摘要，核对整体 SHA-256。只把已验证的内存内容写入新目录。驱动文件来自 [GPU](https://coral.googlesource.com/linux-mtk/+/d51d089ea374565aa06342dd4eba8ba77011b27f/drivers/misc/mediatek/gpu/gpu_rgx/) 和 [多媒体平台](https://coral.googlesource.com/linux-mtk/+/d51d089ea374565aa06342dd4eba8ba77011b27f/drivers/media/platform/) 下三个子目录。

2026-12-26 复核 GPU 437、解码 30、VCU 6 份源码和 VCU 头文件。测试重排和更改时间后仍通过，改内容、重命名、缺失、软链接、重复路径、可执行权限和越界路径均被拒绝。空目录复用实际补丁脚本完成两组驱动补丁应用，无偏移或模糊匹配。未替换已有诊断内核。

## 复查默认渲染器

将 egl-check.py 复制到音响临时目录，X96 空闲时运行 `python3 -IBu egl-check.py`。脚本从 root 降到 music 后清空环境，分别在无窗口和临时 Xvfb 上建立 16 × 16 的 EGL 像素缓冲区，读取 GL_RENDERER。2026-12-26 两条路径都返回 llvmpipe，Xvfb 还报告不能取得 DRI3 设备。可创建 ES 3.2 上下文不足以证明 GE8300 被使用。未来需分别检查驱动、图形会话、WebKit 实际合成和上屏延迟。

## GE8300 离屏路径和 Muse 形象对照

从独立临时目录编译。只在音响临时目录执行，不替换任何图形库。两个目标使用同一 C 源，分别链接 Alpine 和私有 glibc 的动态加载器。

```sh
zig cc -target aarch64-linux-musl -O2 -Wall -Werror -s -dynamic "$GRAPHICS/avatar-gles.c" -ldl -o gles
zig cc -target aarch64-linux-gnu.2.28 -O2 -Wall -Werror -s "$GRAPHICS/avatar-gles.c" -ldl -o gles-gnu
```

- 以无特权用户在本机运行 `./gles --control`。使用无窗口 EGL，显式选择 Mesa 的 llvmpipe 软件实现，永远只报告对照结果。配套的 `python3 -IB avatar-neon-check.py` 从 root 隔离网络后降权，调用已安装的 muse-blit.so，使用同一 RGB 序列，以 Pillow 为独立参考。
- 无参数运行使用 renderD128 和 GBM，限定字符设备 226:128 以及 PowerVR GE8300 渲染器。首次打开前要求 sysfs 可见，设备绑定到 pvrsrvkm，且 /lib/firmware/rgx.fw.22.40.54.30 可读、大小 122880 字节、末尾 4 KiB 信息块符合 Eagle 对应 DDK 的布局和 BVNC。无设备、无权限或其他渲染器返回 77。需要驱动、匹配的固件及用户态。提取私有环境时可给 coral-runtime.py 的输出目录参数后增加 `--gbm`，在私有目录中使用对应的 glibc 加载器、DRI 搜索路径和非特权账号运行 gles-gnu。此次未取得真机渲染节点，未运行私有栈。
- GLES 以纹理上传 RGB24，执行方向和通道转换，读回独立的 288 × 288 RGBA 帧缓冲对象。连续生成 26 帧并逐字节验证，前两帧不计时。计时包括上传和读回。NEON 直接写入 3200 字节步长的匿名内存。两者都不触及面板。离屏结果不能证明 WebKit、Tauri、H.264 解码或显示控制器使用了 GPU。

### 首次打开的条件

[Clark 源码](https://coral.googlesource.com/linux-mtk/+/d51d089ea374565aa06342dd4eba8ba77011b27f/drivers/misc/mediatek/gpu/gpu_rgx/m1.11_5516664/) 的 module_common.c 在首次打开时执行 PVRSRVDeviceInitialise，pvrsrv.c 中某些初始化失败会将设备标为 BAD。现有内存诊断包只查询设备绑定，不含固件，不能在该环境里尝试首次 GPU 绘制。图形测试程序的保护条件针对当前专用镜像和 Eagle 用户态。若在隔离环境中运行，须能看到实际系统的 sysfs 及内核使用的同一份只读固件。文件头检查无法替代已校验的厂商来源、多版本匹配和真实设备出帧。

同目录的 firmware-test.c 用临时稀疏文件核对元数据，不含固件或厂商代码。使用 avatar-gles.c 相同的 musl 编译参数，输入改为 firmware-test.c，输出改名 fwcheck，普通用户运行即可。2026-12-26 两个 ABI 编译通过，音响上执行 musl 版，验证了模拟元数据、缺少节点时返回 77 与强制软件对照。未用真实 Eagle 文件验证头部检查。
