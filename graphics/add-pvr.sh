#!/bin/sh
# Optional second stage in a prepared X08C Linux 7.3 tree, after add-video.sh.
set -eu
src=$(cd "$(dirname "$0")" && pwd)
archives=$(cd "$1" && pwd)
dts=arch/arm64/boot/dts/mediatek
test -f "$dts/x08c-accel.dtsi"
test ! -e drivers/gpu/x08
python3 -B "$src/coral-source.py" "$archives" --stage gpu
patch -p1 --batch --fuzz=0 < "$src/mt8167-pvr-7.3.patch"
cat >> drivers/gpu/drm/Kconfig <<'END'

config DRM_X08C_CLARK
	bool "X08C MT8167 PowerVR Clark render driver"
	depends on ARM64 && ARCH_MEDIATEK && PM && DRM=y && DRM_POWERVR=n
	select SYNC_FILE
	select FW_LOADER
	help
	  In-tree diagnostics for the MT8167 GE8300. No modesetting.
	  Use only with the matching DDK 1.11.5516664 userspace and firmware.
END
printf '\nobj-$(CONFIG_DRM_X08C_CLARK) += x08/\n' >> drivers/gpu/Makefile
cat >> "$dts/mt8167-xiaomi-x08c-ram.dts" <<'END'

&mfg_async { status = "okay"; };
&mfg_2d { status = "okay"; };
&mfg { status = "okay"; };
END
