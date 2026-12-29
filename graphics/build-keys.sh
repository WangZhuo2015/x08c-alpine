#!/bin/sh
# Build inside a clean native AArch64 Alpine builder, never on the speaker.
# Arguments: directory with trusted archives and prior.config, empty output.
set -eu
export LC_ALL=C
test "$(uname -m)" = aarch64
N=$(cd "$(dirname "$0")/.." && pwd)
IN=$(cd "$1" && pwd)
OUT=$(cd "$2" && pwd)
test -z "$(ls -A "$OUT")"
cd "$IN"
awk '$2~/^(linux.tar.xz|x04g.diff|consys.tgz|prior.config|arc\/.*)$/ {print}' kernel-inputs.log |sha256sum -c -
cd "$OUT"
mkdir consys
tar -xzf "$IN/consys.tgz" -C consys --strip-components=1
xz -dc "$IN/linux.tar.xz" | tar -xf -
python3 -B - "$IN/x04g.diff" <<'PY'
from pathlib import Path
import re,sys
parts=re.split(rb'(?m)(?=^diff --git )',Path(sys.argv[1]).read_bytes())
data=b''.join(p for p in parts if not p.startswith((b'diff --git a/Documentation/',b'diff --git a/MAINTAINERS ')))
Path('x04g-src.diff').write_bytes(data)
PY
awk '$2=="x04g-src.diff" {print}' "$IN/kernel-inputs.log" |sha256sum -c -
cd linux-7.3
patch -p1 --batch --fuzz=0 <../x04g-src.diff
cp -R ../consys/drivers/misc/mediatek drivers/misc/
patch --batch -p1 < "$N/arm64/wireless/mt8167-linux73.patch"
patch --batch -p1 < "$N/arm64/wireless/x08c-conn-power.patch"
patch --batch -p1 < "$N/apps/pcm-mt8167.patch"
echo 'source "drivers/misc/mediatek/Kconfig"' >> drivers/misc/Kconfig
echo 'obj-$(CONFIG_MEDIATEK_SOLUTION) += mediatek/' >> drivers/misc/Makefile
dt=arch/arm64/boot/dts/mediatek
cp "$N/mt8167-xiaomi-x08c-ram.dts" "$N/x08c-emmc.dtsi" "$N/x08c-audio.dtsi" "$N/arm64/wireless/x08c-wlan.dtsi" "$dt/"
echo '#include "x08c-wlan.dtsi"' >> "$dt/mt8167-xiaomi-x08c-ram.dts"
sh "$N/graphics/add-video.sh" "$IN/arc"
sh "$N/graphics/add-pvr.sh" "$IN/arc"
patch -p1 --batch --fuzz=0 < "$N/graphics/mt8167-vcu-timeout.patch"
patch -p1 --batch --fuzz=0 < "$N/graphics/mt8167-keypad-pwm.patch"
python3 -B "$N/graphics/vcu-timeout-test.py" drivers/media/platform/mtk-vpu/mtk_vcu.c
cp "$IN/prior.config" .config
scripts/kconfig/merge_config.sh -m .config "$N/graphics/keys.config"
make olddefconfig
for opt in KEYBOARD_MT6779 KEYBOARD_MTK_PMIC PWM_MTK_DISP HIGH_RES_TIMERS VIDEO_X08C_MT8167 DRM_X08C_CLARK; do
    grep -x "CONFIG_$opt=y" .config
done
export KBUILD_BUILD_TIMESTAMP='Sat, 26 Dec 2026 13:30:00 +0000' KBUILD_BUILD_VERSION=4 KBUILD_BUILD_USER=x08c KBUILD_BUILD_HOST=build
make -j"${JOBS:-7}" mediatek/mt8167-xiaomi-x08c-ram.dtb Image.gz
for sym in mtk_vcu_probe mtk_vcodec_probe vdec_if_decode pvr_probe mtk_pmic_keys_probe mtk_disp_pwm_probe mt6779_keypad_pdrv_probe; do
    grep -E " [Tt] $sym$" System.map
done
cp arch/arm64/boot/Image.gz ../Image.gz
cp "$dt"/mt8167-xiaomi-x08c-ram.dtb ../compiled.dtb
cp .config ../key.config
cd ..
awk '$2~/^(Image.gz|compiled.dtb|key.config)$/ {print}' "$IN/kernel-inputs.log" |sha256sum -c -
