#!/bin/sh
# Apply only in a fresh, prepared X08C Linux source tree. No board writes.
set -eu
src=$(cd "$(dirname "$0")" && pwd)
archives=$(cd "$1" && pwd)
dts=arch/arm64/boot/dts/mediatek
d=drivers/media/platform
test -f "$dts/mt8167-xiaomi-x08c-ram.dts"
test ! -e "$d/mtk-vcodec-mt8167"
test ! -e "$d/mtk-vpu"
test ! -e include/uapi/linux/mtk_vcu_controls.h
python3 -B "$src/coral-source.py" "$archives" --stage video
patch -p1 --batch --fuzz=0 < "$src/mt8167-video-7.3.patch"
patch -p1 --batch --fuzz=0 < "$src/mt8167-vdec-fh.patch"
cat >> "$d/Kconfig" <<'END'

config VIDEO_X08C_MT8167
	bool "MT8167 X08C VCU / V4L2 decoder"
	depends on ARCH_MEDIATEK && ARM64 && VIDEO_DEV=y && MTK_IOMMU=y
	depends on !VIDEO_MEDIATEK_VCODEC && !VIDEO_MEDIATEK_VPU
	select V4L2_MEM2MEM_DEV
	select VIDEOBUF2_DMA_CONTIG
	help
	  ARM64 VPUD only, MMAP queues, no encoder. Requires a matching
	  private MT8167 user daemon. Do not enable with the MT8173 driver.
END
printf '\nobj-$(CONFIG_VIDEO_X08C_MT8167) += mtk-vpu/ mtk-vcodec-mt8167/\n' >> "$d/Makefile"
cp "$src/x08c-accel.dtsi" "$dts/"
printf '\n#include "x08c-accel.dtsi"\n' >> "$dts/mt8167-xiaomi-x08c-ram.dts"

