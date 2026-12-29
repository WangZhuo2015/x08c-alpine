"""Build an Android v1 RAM-test image for an unlocked X08C. No device I/O."""

import argparse
import gzip
import hashlib
from pathlib import Path
import secrets
import stat
import struct
import subprocess
import sys
import tempfile


def aligned(data, alignment):
    return data + bytes(-len(data) % alignment)


def check_console_layout(dtb):
    # Match the stock kernel's /sys/module/ramoops/parameters. A different
    # ftrace reservation moves the console even if its own size is unchanged.
    node = "/reserved-memory/ramoops@54410000"
    for key, expected in {
        "reg": [0, 0x54410000, 0, 0xe0000],
        "record-size": [4096],
        "console-size": [65536],
        "pmsg-size": [65536],
        "ftrace-size": [4096],
    }.items():
        result = subprocess.run(["fdtget", "-t", "x", dtb, node, key],
                                capture_output=True, text=True)
        if result.returncode or [int(n, 16) for n in result.stdout.split()] != expected:
            raise ValueError(f"Incorrect X08C ramoops {key}. Rebuild the board DTB.")


def ramdisk(alpine, test_id, init=None, volume=None):
    archive = bytearray()

    def entry(name, mode, data=b"", major=0, minor=0):
        fields = (len(archive) + 1, mode, 0, 0, 1, 0, len(data), 0, 0,
                  major, minor, len(name) + 1, 0)
        header = "070701" + "".join(f"{v:08x}" for v in fields)
        archive.extend(aligned(header.encode() + name.encode() + b"\0", 4))
        archive.extend(aligned(data, 4))

    for directory in ("bin", "dev", "etc", "lib", "proc", "sys"):
        entry(directory, stat.S_IFDIR | 0o755)
    entry("dev/console", stat.S_IFCHR | 0o600, major=5, minor=1)
    for name in ("bin/busybox", "lib/ld-musl-aarch64.so.1", "etc/alpine-release"):
        data = subprocess.check_output(["bsdtar", "-xOf", alpine, "./" + name])
        executable = name != "etc/alpine-release"
        if executable and (data[:4] != b"\x7fELF" or data[4] != 2 or
                           struct.unpack_from("<H", data, 18)[0] != 183):
            raise ValueError(f"Expected AArch64 ELF for {name}")
        entry(name, stat.S_IFREG | (0o755 if executable else 0o644), data)
    entry("bin/sh", stat.S_IFLNK | 0o777, b"busybox")
    entry("etc/x08-probe-id", stat.S_IFREG | 0o444, test_id.encode() + b"\n")
    entry("init", stat.S_IFREG | 0o755, (init or Path(__file__).with_name("ram-init")).read_bytes())
    if volume:
        entry("bin/volume", stat.S_IFREG | 0o755, volume.read_bytes())
    entry("TRAILER!!!", 0)
    return gzip.compress(bytes(archive), mtime=0)


def prepare_builtin():
    parser = argparse.ArgumentParser(description="Prepare the cpio compiled into the diagnostic kernel")
    parser.add_argument("alpine", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(sys.argv[2:])
    token = secrets.token_hex(8)
    archive = gzip.decompress(ramdisk(args.alpine, token))
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    (args.output / "initramfs.cpio").write_bytes(archive)
    (args.output / "probe-id").write_text(token + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, help="ARM64 Image.gz")
    parser.add_argument("dtb", type=Path, help="Compiled X08C RAM-test device tree")
    parser.add_argument("alpine", type=Path, help="Alpine AArch64 base archive")
    parser.add_argument("output", type=Path, help="New output directory")
    parser.add_argument("--builtin", action="store_true",
                        help="Use a prepared cpio directory in place of the Alpine archive")
    args = parser.parse_args()

    compressed = args.kernel.read_bytes()
    image = gzip.decompress(compressed)
    if image[56:60] != b"ARM\x64":
        raise ValueError("Expected an ARM64 Linux Image")
    text_offset, size, flags = struct.unpack_from("<QQQ", image, 8)
    if not size or not flags & 8:
        raise ValueError("Kernel must declare its runtime size and allow placement away from DRAM base")
    address = 0x40200000 + text_offset
    if address + max(size, len(image)) > 0x41C00000:
        raise ValueError("Kernel exceeds the early RAM-test load window")

    tree = args.dtb.read_bytes()
    if struct.unpack_from(">II", tree) != (0xD00DFEED, len(tree)):
        raise ValueError("Invalid DTB")
    model = subprocess.check_output(["fdtget", args.dtb, "/", "model"], text=True).strip()
    if model != "Redmi X08C":
        raise ValueError("Expected the X08C diagnostic model")
    check_console_layout(args.dtb)
    for node in subprocess.check_output(["fdtget", "-l", args.dtb, "/soc"], text=True).splitlines():
        if node.startswith("mmc@"):
            status = subprocess.check_output(["fdtget", args.dtb, "/soc/" + node, "status"], text=True)
            if status.strip() != "disabled":
                raise ValueError("The RAM test requires the MMC controllers to be disabled")

    if args.builtin:
        token = (args.alpine / "probe-id").read_text().strip()
        archive = (args.alpine / "initramfs.cpio").read_bytes()
        if len(token) != 16 or not all(c in "0123456789abcdef" for c in token):
            raise ValueError("Invalid embedded probe identifier")
        if not archive.startswith(b"070701") or (token + "\n").encode() not in archive or archive not in image:
            raise ValueError("The supplied cpio and probe ID must already be compiled into the kernel")
        initrd = gzip.compress(archive, mtime=0)
    else:
        token = secrets.token_hex(8)
        initrd = ramdisk(args.alpine, token)
    with tempfile.TemporaryDirectory() as temp:
        handoff = Path(temp) / "handoff.dtb"
        handoff.write_bytes(tree)
        for name, value in (("start", 0x55000000), ("end", 0x55000000 + len(initrd))):
            subprocess.run(["fdtput", "-t", "x", handoff, "/chosen",
                            "linux,initrd-" + name, "0", format(value, "x")], check=True)
        tree = handoff.read_bytes()
    kernel = compressed + tree
    page = 2048
    header = bytearray(page)
    header[:8] = b"ANDROID!"
    struct.pack_into("<10I", header, 8, len(kernel), address, len(initrd), 0x55000000,
                     0, 0, 0x54000000, page, 1, 0)
    cmdline = (b"bootopt=64S3,32N2,64N2 earlycon=uart8250,mmio32,0x11005000 "
               b"console=ttyS0,921600n8 maxcpus=1 cpuidle.off=1 "
               b"rdinit=/init printk.always_kmsg_dump=Y panic=12")
    header[64:64 + len(cmdline)] = cmdline
    digest = hashlib.sha1()
    for section in (kernel, initrd, b"", b""):
        digest.update(section)
        digest.update(struct.pack("<I", len(section)))
    header[576:596] = digest.digest()
    struct.pack_into("<I", header, 1644, 1648)
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    (args.output / "boot-ram.img").write_bytes(header + aligned(kernel, page) + aligned(initrd, page))
    (args.output / "initramfs.gz").write_bytes(initrd)
    (args.output / "probe-id").write_text(token + "\n")


if __name__ == "__main__":
    if sys.argv[1:2] == ["prepare-builtin"]:
        prepare_builtin()
    else:
        main()
