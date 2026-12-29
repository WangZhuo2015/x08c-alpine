# Redmi X08C · ARM64 Linux

目前设备运行 64 位 Alpine、暮光桌面和本机应用。新版的时钟桌面、Muse、摄像头、Apple Music 面板与输入法共用 [Tauri 2 应用](twilight/README.md)。旧版 R8 保留用于恢复。操作和实测结果 分别记录了两版的验证范围。

## 2026-12-25 更新 · AArch64 真机已启动

A/B 两槽已改用 arm64/ 里的独立启动方案。参见[暮光桌面和应用](apps/README.md)。[真机记录和构建说明](arm64/README.md)。下面按时间保留此前的 RAM 诊断和 ARMv7 过渡实验。旧镜像不能用于覆盖当前安装。

## 早期 ARM64 Linux 内存启动实验

这份板级配置用于在已解锁的 X08C 上验证 64 位内核能否接管硬件。内核为 7.3.0-x08c-ram，用户空间为 Alpine 3.25.1 aarch64。设备树关闭了 eMMC，诊断程序只使用内存文件系统。

## 复现构建

使用 [MT8167 内核源代码](https://github.com/lscorcia/linux/tree/2fb2bc1fd01cec9dce5431e88c7a78cc5dc335f5)，固定提交为 `2fb2bc1fd01cec9dce5431e88c7a78cc5dc335f5`。以下命令从本目录执行，假设已经在 ARM64 Linux 上准备好内核编译依赖，镜像打包需要 Python 3、bsdtar、fdtget 和 fdtput。ALPINE 指向已验证的 Alpine 3.25.1 AArch64 基础根文件系统压缩包，解包后应包含 BusyBox 和 musl 加载器。

```sh
NATIVE=$PWD
LINUX=/path/to/linux
OUT=/path/to/kernel-build
ALPINE=/path/to/alpine-minirootfs-3.25.1-aarch64.tar.gz
test "$(git -C "$LINUX" rev-parse HEAD)" = 2fb2bc1fd01cec9dce5431e88c7a78cc5dc335f5 || exit 1
cp "$NATIVE/mt8167-xiaomi-x08c-ram.dts" "$NATIVE/x08c-emmc.dtsi" "$NATIVE/x08c-audio.dtsi" "$LINUX/arch/arm64/boot/dts/mediatek/"
make -C "$LINUX" ARCH=arm64 O="$OUT" KCONFIG_ALLCONFIG="$NATIVE/ram-kernel.config" allnoconfig
make -C "$LINUX" ARCH=arm64 O="$OUT" -j6 Image.gz mediatek/mt8167-xiaomi-x08c-ram.dtb
python3 "$NATIVE/make-ram-image.py" "$OUT/arch/arm64/boot/Image.gz" \
    "$OUT/arch/arm64/boot/dts/mediatek/mt8167-xiaomi-x08c-ram.dtb" "$ALPINE" "$NATIVE/ram-test"
```

打包会生成新的实验编号和 `boot-ram.img`，要求输出目录尚不存在。PID 1 读取实际内核架构和设备树型号，将本轮编号写到控制台和可用的 pstore，并在 X08C 上尝试以 USB 产品名报告架构与编号。

## 2026-12-25 实测

| 环境 | 观察结果 |
| --- | --- |
| QEMU Cortex-A35 | 本次编译的内核和同一份 initramfs 执行到 PID 1，回报 `arch=aarch64 alpine=3.25.1 model=linux,dummy-virt`。 |
| 已解锁的 X08C | 发送 3658 KiB 和 Booting 均返回 OKAY。fastboot 消失约 62 秒后同一 USB 端口重新出现 MT65xx Preloader，随后 Android 从 B 槽启动完成。USB、pstore 和 last_kmsg 均未收到本轮 Linux 回执。 |
| 存储 | 原厂系统实测 eMMC 为 8 位、200 MHz、HS200、1.8 V 信号。新内核下的存储读写尚未验证。此次未写入 A、B 分区，也未切换活动槽。 |

真机仍缺带本轮编号的 Linux 启动证据。厂商复位记录中的主核最后 PC 落在原厂设备树预留给 ATF 的范围内，该记录没有实验编号，无法定位本轮复位原因。下一步需要观察 fastboot 交接到内核后、Preloader 再次出现前的输出。原厂 Linux 控制台配置为 UART0、921600 波特；LK 的输出波特率和主板接脚仍待核实。



## 内置诊断程序与屏幕回执

X08C 原厂 Android 的运行时命令行含有 `skip_initramfs`、`init=/init` 和指向原厂分区的 `root=PARTUUID=…`。尚无证据表明 fastboot 临时启动也会传入这些参数。下面的配置将诊断程序和启动参数编进内核，同时从内核中移除 MMC 支持。即便引导程序传入原厂设备树，此内核也无法访问 eMMC。

在上节复制好设备树后执行以下命令。PREP 应使用不含空格的绝对路径。给 Android 镜像保留一份相同的外部内存盘，以兼容原镜像布局。内核配置会忽略这份外部内存盘，打包器也会核对完整的 cpio 已经编入内核。

```sh
PREP=/path/to/new-prepared-probe
python3 "$NATIVE/make-ram-image.py" prepare-builtin "$ALPINE" "$PREP"
make -C "$LINUX" ARCH=arm64 O="$OUT" KCONFIG_ALLCONFIG="$NATIVE/ram-kernel.config" allnoconfig
"$LINUX/scripts/config" --file "$OUT/.config" \
    --disable MMC --set-str INITRAMFS_SOURCE "$PREP/initramfs.cpio" \
    --enable INITRAMFS_COMPRESSION_NONE --enable INITRAMFS_FORCE \
    --set-str CMDLINE 'earlycon rdinit=/init clk_ignore_unused pd_ignore_unused maxcpus=1 cpuidle.off=1 printk.always_kmsg_dump=Y panic=12' \
    --enable CMDLINE_FORCE
make -C "$LINUX" ARCH=arm64 O="$OUT" olddefconfig
make -C "$LINUX" ARCH=arm64 O="$OUT" -j6 Image.gz mediatek/mt8167-xiaomi-x08c-ram.dtb
python3 "$NATIVE/make-ram-image.py" --builtin "$OUT/arch/arm64/boot/Image.gz" \
    "$OUT/arch/arm64/boot/dts/mediatek/mt8167-xiaomi-x08c-ram.dtb" "$PREP" "$NATIVE/ram-builtin-test"
```

`fb-info.c` 通过只读 fbdev ioctl 获取当前屏幕布局。原厂 Android 上实测面板为 `jd9366ab3_wxga_dsi_vdo_boe`，DSI 原生分辨率 800×1280，步长 3200 字节。红、绿、蓝、透明通道均为 8 位，偏移依次为 0、8、16、24，对应 `a8b8g8r8`。设备树和显示驱动均报告显示保留区从 `0x7e7c0000` 开始，长度 18 MiB。Android 驱动使用三页，查询时的纵向偏移为 2560。fbdev 报告的时序字段全部为无符号最大值，不能用来设定 DSI 面板时序。

诊断设备树将保留区的第一页描述为固件帧缓冲，大小 4,096,000 字节。LK 交接时实际扫描哪一页仍待现场观察。如果 Linux 能注册该帧缓冲，PID 1 会向 tty1 输出实际架构和本轮编号，并尝试通过 USB 和 pstore 报告。原厂 Android 下的显示参数不能单独证明 Linux 已能点亮屏幕。[Linux 固件帧缓冲绑定](https://github.com/torvalds/linux/blob/master/Documentation/devicetree/bindings/display/simple-framebuffer.yaml)

屏幕输入和输出使用不同方向。原厂 FocalTech 驱动在 I²C 总线 1 的 0x38 地址，报告 IC ID 0x5822、五点触控，输入坐标 X 为 0–1280、Y 为 0–800。之后适配横屏界面时需要用实机四角触摸配准，避免把帧缓冲的 800×1280 直接当作触摸轴范围。

## ARM32 入口计时对照

本机原厂启动镜像在 bootopt 第三项选择 32 位，板级 ARM64 测试镜像选择 64 位。只读核对本机 LK 的启动流程可见，早期加载设备树时会解析启动分区的镜像头。USB boot 在复制内核时使用已经选定的架构，之后才追加 USB 镜像命令行。在所检查的 USB 路径中没有找到重新根据这条命令行选择架构的步骤。同类公开实现也有这个顺序。[启动参数解析](https://github.com/dguidipc/gemini-lk/blob/master/lk/app/mt_boot/mt_boot.c) · [USB boot 流程](https://github.com/dguidipc/gemini-lk/blob/master/lk/app/mt_boot/sys_commands.c)

`handoff-check.S` 是独立的 ARM32 计时对照。按 ARM Linux 启动约定检查 r0 和 r2 中的设备树指针及头部标记。匹配时等待 8 秒，否则等待 17 秒。随后请求标准 PSCI 0.2 SYSTEM_RESET。测试没有文件系统和存储驱动，只使用 CPU 定时器和固件的正常重启请求。若执行未到入口、计时器不可用或固件不执行重启，主机均可能等不到预期时间信号。[ARM 启动约定](https://docs.kernel.org/arch/arm/booting.html) · [Linux PSCI 接口](https://github.com/torvalds/linux/blob/master/include/uapi/linux/psci.h)

从本目录构建，DTB 为上述 ARM64 诊断设备树。计时程序仅检查设备树头部，完全独立于 Linux 用户空间。

```sh
clang --target=arm-none-eabi -c handoff-check.S -o check.o
llvm-objcopy --only-section=.text -O binary check.o check.bin
python3 make-handoff-check.py check.bin "$DTB" control.img
time qemu-system-arm -machine virt,virtualization=on -cpu cortex-a15 -m 1024 -display none -nodefaults -no-reboot -kernel check.bin
time qemu-system-arm -machine virt,virtualization=on -cpu cortex-a15 -m 1024 -display none -nodefaults -no-reboot -device loader,file=check.bin,addr=0x40200000,cpu-num=0,force-raw=on
```

QEMU 两个入口实测分别为 8.04 秒和 17.06 秒。真机上，fastboot 断开至同一 USB 端口出现 Preloader 相隔 61.569 秒，随后回到 Android B 槽。两个预期信号都没有观察到。这个间隔与原厂镜像和 ARM64 镜像的实测接近。计时对照也没有证明已经交接到内核入口。缺少直接的早期执行记录时，无法把复位归因于某条具体指令。

屏显诊断已改成在 tty1 可用时直接写入，兼容关闭 CONFIG_FB_DEVICE 的内核。已从模拟机的帧缓冲读回两行提示。X08C 真机上只观察到短暂文字，具体内容未能确认。

## 2026-12-25 晚间复测与日志布局修正

原厂 Android 的 ramoops 模块报告 ftrace_size 为 4096。将诊断设备树的 ftrace-size 补为 4096 后，在 QEMU 的同一预留区读回 console 环形缓冲头，地址由 0x544d0000 移到 0x544cf000。打包器会拒绝旧的日志布局。请使用更新后的板级源码重新编译 DTB。原厂预留区起始地址和长度、console、pmsg、record 和 ftrace 大小均须与本机匹配。

新增 ARM32 对照只依赖最早的物理地址交接和内存日志。它在 MMU 和数据缓存关闭、找到有效且已满的 console 环形缓冲时追加一个编号，再请求 PSCI 重启。未匹配时跳过写入。可用以下命令在主机测试，需准备 LLVM 和 QEMU。测试覆盖两种布局、环形回绕、错误签名、越界游标和未满缓冲。

```sh
python3 test-entry-log.py
```

以下命令从 native 目录执行，输出目录应为空。BOOT_B 指向本机解锁前的 boot_b.img.zst。工具核对原厂镜像摘要，只取原始内核后附的基础设备树。生成物仅供 RAM 诊断。

```sh
ID=$(python3 -c 'import secrets; print(secrets.token_hex(8))')
clang --target=arm-none-eabi -DPROBE_ID="\"$ID\"" -c entry-log.S -o "$OUT/entry.o"
llvm-objcopy --only-section=.text -O binary "$OUT/entry.o" "$OUT/entry.bin"
python3 make-handoff-check.py --stock "$OUT/entry.bin" "$BOOT_B" "$OUT/entry.img"
```

真机 ARM32 入口对照与修正后的 ARM64 诊断分别在 61.607 秒和 61.548 秒后再次出现 Preloader。两次均未找到编号。缺少编号也可能源于未满足日志写入条件或日志未能保留。固件对独立的标准 continue 命令返回 FAILnot support on security，不能据此判定 boot 命令被拒绝。最终 B 槽开机正常，四个系统分区与备份一致。尚未验证真机 ARM64 内核交接。

## A 槽独立启动结果 · 2026-12-25

原有 Android 设备树补丁依赖其基础树中的符号，直接叠加到 ARM64 测试树会报 FDT_ERR_BADOFFSET。独立的 x08c-linux.dtso 已在主机验证可叠加。A 槽使用内置 ARM64 Alpine 诊断内核与匹配补丁测试时，Preloader 约每 70 秒重新出现，未读到 ARM64 回执。重复启动后原厂 fastboot 仍报告剩余 7 次尝试，不应依赖自动回退。已通过标准 USB 启动模式请求进入 fastboot，选回 B 并恢复 A 槽原厂 boot 和 dtbo，完整读回摘要分别与原备份相同。

早期过渡方案为 standalone 目录中的独立 ARMv7 Linux。A 槽使用本机原厂 Linux 内核和设备树，直接挂载 system_a 的 Alpine 根目录，运行 /init，再交给 /sbin/init。开机不依赖 Android。触屏音响的原厂内核未启用 devtmpfs，启动脚本按照 sysfs 报告的设备号创建设备节点。USB ACM 提供标准登录，不提供免密 shell。设备实际启动配置文件为 /x08/inittab，在运行时挂载到 /etc/inittab。console 用的密码不在代码目录中。

以下仅在 Mac 主机重建显示程序和图像。将 OUT 设为已存在的本地输出目录，在 standalone 下运行。

```sh
zig cc -target arm-linux-musleabihf -Os -static -s -Wall -Werror panel.c -o "$OUT/panel"
python3 -c 'import secrets; print(secrets.token_hex(8))' > "$OUT/id"
python3 make-panel.py "$(cat "$OUT/id")" "$OUT/panel.gz"
```

启动画面按 1280 × 800 横屏排版，转换为面板原生 800 × 1280 的 RGBA 帧。USB 实测登录后读到内核 4.4.146+、armv7l、Alpine 3.25.1 与可读写根分区。A 槽已在重启持久化验证成功后标记启动成功，并再次正常启动。该过渡系统已被后续 ARM64 安装替换，当前状态见文首。
