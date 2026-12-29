#!/bin/sh
# Build private WebKitGTK adapters. Never install these in /usr or the Chrome runtime.
set -eu
: "${Z:?set Z to the cross-build directory}"
: "${OUT:?set OUT to the output directory}"
cd "$(dirname "$0")"
crt="$Z/debroot/usr/lib/aarch64-linux-gnu"
lld="$(rustc --print sysroot)/lib/rustlib/aarch64-apple-darwin/bin/gcc-ld/ld.lld"
arm64() {
  /opt/homebrew/opt/llvm/bin/clang --target=aarch64-unknown-linux-gnu --sysroot="$Z/debroot" \
      -isystem "$Z/debroot/usr/include/aarch64-linux-gnu" -O2 -Wall -Werror -fstack-protector-strong \
      -nostdlib --ld-path="$lld" -Wl,-Bsymbolic,-z,now,-z,relro,-z,noexecstack,--strip-all "$@"
}
mkdir -p "$OUT"
arm64 -fPIE -pie -Wl,--dynamic-linker=/lib/ld-linux-aarch64.so.1 "$crt/Scrt1.o" "$crt/crti.o" \
    gpu-policy.c -L"$Z/lib" -lc -l:ld-linux-aarch64.so.1 "$crt/crtn.o" -o "$OUT/gpu-policy"
arm64 -shared -fPIC gdk-egl.c -L"$Z/lib" -lc -o "$OUT/twiglx.so"
# Use the private, read-only mount for unmodified GLES entry points. The
# dependency below records the absolute target path, no vendor bytes at build time.
arm64 -shared -fPIC -Wl,-soname,/usr/lib/x08/gles2.so -x c /dev/null -o "$Z/gles2-link.so"
build_transfer() {
  arm64 -shared -fPIC shm.c -Wl,--no-as-needed,-soname,libGLESv2.so.2 \
      "$Z/gles2-link.so" -L"$Z/lib" -lc "$@"
}
build_transfer -o "$OUT/xgles.so"
# Loaded by the host display owner, outside the glibc WebKit environment.
/opt/homebrew/opt/llvm/bin/clang --target=aarch64-unknown-linux-musl -fPIC -shared \
    -nostdlib -ffreestanding -O3 -Wall -Werror -mcpu=cortex-a35 --ld-path="$lld" \
    -Wl,-z,defs,-z,relro,-z,now,--strip-all -o "$OUT/scan.so" scan.c
if [ "${COMPARE:-0}" = 1 ]; then
  build_transfer -DX08_COMPARE -o "$Z/compare.so"
fi
