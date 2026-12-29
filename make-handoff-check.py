"""Build the X08C ARM32 timing control. Host only, no transport or flash commands."""
import argparse
import gzip
import hashlib
from pathlib import Path
import struct
import subprocess


def stock_tree(backup):
    """Keep the original pre-overlay DTB for this particular X08C."""
    data = subprocess.check_output(["zstd", "-dc", backup])
    if hashlib.sha256(data).hexdigest() != "bfd2c227b85477f39f47e2acc37d2bf0abf54811f7ec2462f28355355c117469":
        raise ValueError("Unknown stock X08C boot image")
    size, page = struct.unpack_from("<I", data, 8)[0], struct.unpack_from("<I", data, 36)[0]
    end = struct.unpack_from("<I", data, page + 44)[0]
    return data[page + end:page + size]


def page_aligned(data):
    return data + bytes(-len(data) % 2048)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("dtb", type=Path, help="Diagnostic DTB, or original boot_b.img.zst with --stock")
    parser.add_argument("--stock", action="store_true")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    code = args.binary.read_bytes()
    tree = stock_tree(args.dtb) if args.stock else args.dtb.read_bytes()
    if struct.unpack_from("<III", code, 36) != (0x016F2818, 0, len(code)):
        raise ValueError("Expected ARM32 Linux image header with exact size")
    model = b"MT8167\0" if args.stock else b"Redmi X08C\0"
    if struct.unpack_from(">II", tree) != (0xD00DFEED, len(tree)) or model not in tree:
        raise ValueError("Unexpected X08C device tree")
    kernel = code + tree
    if len(kernel) > 512 * 1024:
        raise ValueError("Unexpected timing control size")
    # Empty newc archive. The control does not use the ramdisk.
    fields = (0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 11, 0)
    archive = b"070701" + b"".join(b"%08x" % value for value in fields) + b"TRAILER!!!\0"
    ramdisk = gzip.compress(archive.ljust(512, b"\0"), mtime=0)
    header = bytearray(2048)
    header[:8] = b"ANDROID!"
    struct.pack_into("<10I", header, 8, len(kernel), 0x40008000, len(ramdisk),
                     0x55000000, 0, 0x40F00000, 0x54000000, 2048, 1, 0)
    cmdline = b"bootopt=64S3,32N2,32N2"
    header[64:64 + len(cmdline)] = cmdline
    digest = hashlib.sha1()
    for section in (kernel, ramdisk, b"", b""):
        digest.update(section)
        digest.update(struct.pack("<I", len(section)))
    header[576:596] = digest.digest()
    struct.pack_into("<I", header, 1644, 1648)
    with args.output.open("xb") as output:
        output.write(header + page_aligned(kernel) + page_aligned(ramdisk))


if __name__ == "__main__":
    main()
