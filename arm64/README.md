# X08C 原生 ARM64 启动

2026-12-25 真机已从 A 槽运行 Linux 7.3.0-x08c 和 Alpine 3.25.1 aarch64。CPU 0–3 在线，PID 1 为 BusyBox init，USB ACM 可登录。启用 regulator_ignore_unused 后已验证 USB 可持续工作并跨重启重新登录。A、B 均为 Linux，ext4 已扩到整个线性卷。

原厂标签给出的地址落在硬件图层中间，打包时将 simplefb 改到 L2 的 0x7f5d8000，并保留 0x7e5c0000 起的完整 20 MiB 显示区。实屏网格角标与颜色已核对。横屏逻辑坐标 (x, y) 对应物理 (y, 1279 - x)。应用见 [apps](../apps/README.md)。

## 交接方式

原厂引导程序使用原始 boot 头、外层设备树和对应的 dtbo。入口地址为 0x40080000。entry.S 将内层板级 DTB 传入 x0，在 0x40200000 进入 text_offset 为 0 的内核。压缩的 initramfs 从 0x400e0000 起放在入口和内核之间。build.py 在打包前以 QEMU Cortex-A35 测试相同布局，机型和 FDT 换成 virt。QEMU 只能验证内核入口和 initramfs，无法确认实际 PMIC、USB、显示和 eMMC。

## 构建

复用上级目录所指的 lscorcia/linux 提交 2fb2bc1fd01cec9dce5431e88c7a78cc5dc335f5。另用 [MT8167 CONNSYS](https://github.com/lscorcia/linux-mt8167-consys/tree/9e75325) 的提交 9e75325。下面在 ARM64 Linux 下从本目录运行。LINUX 与 OUT 均为绝对路径。

```sh
set -eu
# CONSYS 指向解压的 linux-mt8167-consys 源码，用未经修改的两份源码运行一次
cp -R "$CONSYS/drivers/misc/mediatek" "$LINUX/drivers/misc/"
patch -d "$LINUX" -p1 < wireless/mt8167-linux73.patch
patch -d "$LINUX" -p1 < wireless/x08c-conn-power.patch
patch -d "$LINUX" -p1 < ../apps/pcm-mt8167.patch
echo 'source "drivers/misc/mediatek/Kconfig"' >> "$LINUX/drivers/misc/Kconfig"
echo 'obj-$(CONFIG_MEDIATEK_SOLUTION) += mediatek/' >> "$LINUX/drivers/misc/Makefile"
dts="$LINUX/arch/arm64/boot/dts/mediatek"
cp ../mt8167-xiaomi-x08c-ram.dts ../x08c-emmc.dtsi ../x08c-audio.dtsi wireless/x08c-wlan.dtsi "$dts/"
echo '#include "x08c-wlan.dtsi"' >> "$dts/mt8167-xiaomi-x08c-ram.dts"
mkdir -p "$OUT"
sed '/^CONFIG_LOCALVERSION=/d' ../ram-kernel.config > "$OUT/x08c.config"
cat ../installed64.config wireless/wifi.config >> "$OUT/x08c.config"
make -C "$LINUX" ARCH=arm64 O="$OUT" KCONFIG_ALLCONFIG="$OUT/x08c.config" allnoconfig
make -C "$LINUX" ARCH=arm64 O="$OUT" -j6 Image.gz mediatek/mt8167-xiaomi-x08c-ram.dtb
```

回到 Mac 本目录。WORK 是独立的打包临时目录，STOCK 是本机原始 boot 的未压缩副本，IMAGE 指向 Image.gz，DTB 指向上述编译产物，ALPINE 指向本机验证过的 Alpine AArch64 cpio.gz。TAG 为 16 位小写十六进制 USB 设备标识。脚本需要 bsdtar、dtc、LLVM、QEMU 和 Python 3，构建过程不连接音响。

```sh
src="$PWD"
zig cc -target aarch64-linux-musl -Os -static -s volume.c -o "$WORK/volume"
cd "$WORK"
python3 -B "$src/build.py" "$STOCK" "$IMAGE" "$DTB" "$ALPINE" "$TAG" --touch
```

## 磁盘与登录

volume.c 校验 p20–p24 每一段的分区名、起点和长度，再映射至 /dev/dm-0。整个卷为 14,908,416 个 512 字节扇区。这里的映射不修改 GPT，也不会自动扩容文件系统。init 优先选择已有的 /x08c64 目录，启动时切换至该目录，再由 /x08/start 安装虚拟文件系统并启动 /sbin/init。登录依赖设备上已有的 /etc/shadow。单独写入启动镜像不会创建根文件系统或密码。

扩容前必须验证当前运行的内核、分区身份、卷映射、文件系统几何参数、重启可靠性及备份。grow.c 是对 ext4 在线扩容接口的独立测试，扩容会覆盖后续分区的数据。扩容后只能通过完整的线性卷挂载或修复根文件系统，不能直接挂载或修复单个成员，不能再使用旧 ARMv7 的原始根挂载流程。设备树、引导、校准及其他保留分区不在映射范围内。


## 板载 Wi-Fi

使用同一份用户空间包里的 /etc/inittab、/x08/wlan/launch、wmt.py 和 firmware.sha256。BusyBox init 以 once 启动无线服务。需要 Python 3、wpa_supplicant、wpa_cli、udhcpc、regulatory.db 及签名。原厂固件放在 /lib/firmware，按 firmware.sha256 验证。另外仅从对应音响的原厂 userdata 备份读取 /vendor/nvram/APCFG/APRDEB/WIFI，安装为 /lib/firmware/mediatek/x08c-wifi.bin，属主 root，权限 0600。本台为 514 字节。勿分发校准数据或 /x08/wlan/network.conf。

启动后检查 /run/x08-radio/boot.log 和 /run/x08-radio/wmt.log。运行 wpa_cli -i wlan0 ping 应返回 PONG。配网使用音响上的 Muse → Wi-Fi 设置。重启后不需要在 USB 控制台手动再次初始化 WMT。
