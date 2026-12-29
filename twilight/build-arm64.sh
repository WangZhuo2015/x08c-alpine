#!/bin/sh
# Apple Silicon host. The output is an opt-in user-space overlay for the R8 X08C.
set -eu
src=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
test "$(uname -sm)" = 'Darwin arm64'
: "${X08C_OUTPUT:?set X08C_OUTPUT to a new absolute directory}"
case "$X08C_OUTPUT" in /*) ;; *) exit 2;; esac
test ! -e "$X08C_OUTPUT"
if [ -z "${X08C_BUILD_ROOT:-}" ]; then
  Z=$(mktemp -d /private/tmp/xbld.XXXXXXXX)
  trap 'rm -rf "$Z"' EXIT
else
  Z=$X08C_BUILD_ROOT
  case "$Z" in /*) ;; *) exit 2;; esac
  mkdir -p "$Z"
fi
target=aarch64-unknown-linux-gnu
prefix="$X08C_OUTPUT/x08"
OUT="$prefix/twilight/bin"
export Z OUT TMPDIR="$Z" CARGO_TARGET_DIR="$Z/target"
export ZIG_GLOBAL_CACHE_DIR=${ZIG_GLOBAL_CACHE_DIR:-$Z/zig-global}
export ZIG_LOCAL_CACHE_DIR=${ZIG_LOCAL_CACHE_DIR:-$Z/zig-local}
test -x /opt/homebrew/opt/llvm/bin/clang
cd "$src"
if [ ! -f service/music.py ] || [ ! -f service/conversation.py ] || [ ! -f service/camera.py ]; then
  echo 'The R8 overlay requires a full assembly. Run workspace.py assemble --apps all.' >&2
  exit 2
fi
if [ -z "${FFMPEG:-}" ]; then
  FFMPEG="$Z/ffmpeg-7.1.3"
  if [ ! -f "$FFMPEG/libavcodec/libavcodec.a" ]; then
    a="${X08C_INPUT_CACHE:-$Z}/ffmpeg-7.1.3.tar.xz"
    if [ ! -f "$a" ]; then
      a="$Z/ffmpeg-7.1.3.tar.xz"
      curl -fsSL --proto '=https' --retry 2 https://ffmpeg.org/releases/ffmpeg-7.1.3.tar.xz -o "$a"
    fi
    echo "f0bf043299db9e3caacb435a712fc541fbb07df613c4b893e8b77e67baf3adbe  $a" | shasum -a 256 -c -
    tar -C "$Z" -xf "$a"
    (cd "$FFMPEG" && sh "$src/../apps/ffmpeg.sh")
  fi
fi
test -f "$FFMPEG/libavutil/libavutil.a"
mkdir "$X08C_OUTPUT"
mkdir -p "$prefix/apps" "$prefix/twilight/service" "$OUT" "$Z/lib"
python3 -B dependencies.py
sh graphics/build.sh
python3 -IB graphics/build_live.py "$FFMPEG" "$OUT/live-view"
host=$(rustc --print sysroot)
manifest="$host/lib/rustlib/multirust-channel-manifest.toml"
if [ -d "$(rustc --print target-libdir --target "$target")" ]; then
  sysroot=$host
else
  url=$(grep -F -A5 "[pkg.rust-std.target.$target]" "$manifest" | awk -F'"' '/^xz_url/ {print $2}')
  sha=$(grep -F -A5 "[pkg.rust-std.target.$target]" "$manifest" | awk -F'"' '/^xz_hash/ {print $2}')
  test -n "$url" && test -n "$sha"
  archive="${X08C_INPUT_CACHE:-$Z}/ruststd.txz"
  if [ ! -f "$archive" ]; then
    archive="$Z/ruststd.txz"
    curl -fsSL --proto '=https' --retry 2 "$url" -o "$archive"
  fi
  echo "$sha  $archive" | shasum -a 256 -c -
  tar -C "$Z" -xf "$archive"
  file=${url##*/}
  sysroot="$Z/${file%.tar.xz}/rust-std-$target/"
  test -d "$sysroot/lib/rustlib/$target/lib"
fi
cat >"$Z/linker.sh" <<'LINK'
#!/bin/sh
set -eu
crt="$Z/debroot/usr/lib/aarch64-linux-gnu"
lld="$(rustc --print sysroot)/lib/rustlib/aarch64-apple-darwin/bin/gcc-ld/ld.lld"
exec /opt/homebrew/opt/llvm/bin/clang --target=aarch64-unknown-linux-gnu -nostdlib --ld-path="$lld" -Wl,--allow-shlib-undefined -Wl,--dynamic-linker=/lib/ld-linux-aarch64.so.1 "$crt/Scrt1.o" "$crt/crti.o" "$@" "$crt/crtn.o"
LINK
chmod +x "$Z/linker.sh"
export CARGO_TARGET_AARCH64_UNKNOWN_LINUX_GNU_LINKER="$Z/linker.sh"
export CARGO_TARGET_AARCH64_UNKNOWN_LINUX_GNU_RUSTFLAGS="--sysroot=$sysroot -Lnative=$Z/lib --remap-path-prefix=$HOME=/home/build --remap-path-prefix=$Z=/tmp/build --remap-path-prefix=$src=/src"
export CC_aarch64_unknown_linux_gnu=/opt/homebrew/opt/llvm/bin/clang
export AR_aarch64_unknown_linux_gnu=/opt/homebrew/opt/llvm/bin/llvm-ar
export CFLAGS_aarch64_unknown_linux_gnu="--sysroot=$Z/debroot/ --target=$target"
dep() { export "SYSTEM_DEPS_${1}_NO_PKG_CONFIG=1" "SYSTEM_DEPS_${1}_LIB=$2"; }
dep GLIB_2_0 glib-2.0
dep GOBJECT_2_0 gobject-2.0
dep GIO_2_0 gio-2.0
dep GDK_3_0 gdk-3
dep GDK_PIXBUF_2_0 gdk_pixbuf-2.0
dep GTK_3_0 gtk-3
dep CAIRO cairo
dep CAIRO_GOBJECT cairo-gobject
dep LIBSOUP_3_0 soup-3.0
dep ATK atk-1.0
dep PANGO pango-1.0
dep JAVASCRIPTCOREGTK_4_1 javascriptcoregtk-4.1
dep WEBKIT2GTK_4_1 webkit2gtk-4.1
(cd src-tauri && cargo build --target "$target" --release --locked -j6)
install -m 755 "$CARGO_TARGET_DIR/$target/release/x08-twilight" "$OUT/twilight"
install -m 755 ../apps/desktop-entry "$prefix/apps/x08"
install -m 755 ../apps/apple-music "$OUT/apple-music"
install -m 644 ../apps/apple_player.py "$OUT/apple_player.py"
install -m 644 ../apps/apple_catalog.py ../apps/apple_catalog.js "$OUT/"
install -m 644 service/*.py "$prefix/twilight/service/"
chmod 644 "$OUT"/*.so "$OUT"/lib*.so.*
chmod 755 "$OUT"/gpu-policy "$OUT"/live-view
(cd "$X08C_OUTPUT" && find x08 -type f | LC_ALL=C sort | xargs shasum -a 256 > files.sha256)
shasum -a 256 "$X08C_OUTPUT/files.sha256"
