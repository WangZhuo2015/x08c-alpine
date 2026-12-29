#!/bin/sh
# Run in an unpacked FFmpeg 7.1.3 source tree. H.264 and HEVC software decoding.
set -eu
LLVM_BIN=${LLVM_BIN:-/opt/homebrew/opt/llvm/bin}
cat > x08-cc <<'CC'
#!/bin/sh
exec zig cc -target aarch64-linux-musl -mcpu=cortex_a35 -O3 -fno-sanitize=all "$@"
CC
chmod +x x08-cc
./configure --enable-cross-compile --arch=aarch64 --target-os=linux --cc="$PWD/x08-cc" \
 --ar="$LLVM_BIN/llvm-ar" --ranlib="$LLVM_BIN/llvm-ranlib" --nm="$LLVM_BIN/llvm-nm" \
 --strip="$LLVM_BIN/llvm-strip" --disable-autodetect --disable-debug --disable-programs \
 --disable-doc --disable-everything --disable-avdevice --disable-avformat --disable-avfilter \
 --disable-swresample --disable-swscale --disable-network --disable-shared --enable-static \
 --enable-pthreads --enable-decoder=h264,hevc --enable-parser=h264 --disable-runtime-cpudetect
make -j6 libavcodec/libavcodec.a libavutil/libavutil.a
