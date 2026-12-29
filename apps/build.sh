#!/bin/sh
# FFMPEG is a configured source tree built with ffmpeg.sh, OUT is the output directory.
set -eu
cd "$(dirname "$0")"
: "${FFMPEG:?Set the absolute path to the FFmpeg tree}"
: "${OUT:?Set an absolute output directory}"
mkdir -p "$OUT"
zig cc -target aarch64-linux-musl -mcpu=cortex_a35 -O3 -s -static -Wall -I"$FFMPEG" x08.c \
 "$FFMPEG/libavcodec/libavcodec.a" "$FFMPEG/libavutil/libavutil.a" -lpthread -lm -o "$OUT/x08"
python3 -B screens.py "$OUT"
zig cc -target aarch64-linux-musl -mcpu=cortex_a35 -O3 -fPIC -shared -nostdlib -s -Wall apple-scan.c -o "$OUT/apple-scan.so"
zig cc -target aarch64-linux-musl -mcpu=cortex_a35 -O3 -fPIC -shared -nostdlib -s -Wall muse-blit.c -o "$OUT/muse-blit.so"
zig cc -target aarch64-linux-musl -mcpu=cortex_a35 -O3 -fPIC -shared -lc -s -Wall muse-pcm.c -o "$OUT/muse-pcm.so"
zig cc -target aarch64-linux-musl -Os -s -static pcm-route.c -o "$OUT/pcm-route"
