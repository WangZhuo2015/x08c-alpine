"""Host-only regression test for the X08C RAM console marker. No USB access."""
from pathlib import Path
import secrets
import struct
import subprocess
import tempfile
import time


def check(tmp, offset, cursor, signature, size, expect_write, marker):
    ram = bytearray(0x11000)
    struct.pack_into("<III", ram, offset, signature, cursor, size)
    (tmp / "ring.bin").write_bytes(ram)
    args = [
        "qemu-system-arm", "-M", "virt,virtualization=on", "-cpu", "cortex-a15",
        "-m", "384M", "-display", "none", "-nodefaults", "-no-reboot", "-no-shutdown",
        "-monitor", "stdio", "-kernel", "entry.bin",
        "-device", "loader,file=ring.bin,addr=0x544cf000,force-raw=on",
    ]
    with subprocess.Popen(args, cwd=tmp, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as vm:
        try:
            time.sleep(0.6)
            commands = b"info status\npmemsave 0x544cf000 0x11000 result.bin\nquit\n"
            output, _ = vm.communicate(commands, timeout=10)
        finally:
            if vm.poll() is None:
                vm.kill()
    if vm.returncode or b"paused (shutdown)" not in output:
        raise RuntimeError("Did not observe PSCI reset in QEMU")
    if expect_write:
        for c in marker:
            ram[offset + 12 + cursor] = c
            cursor = (cursor + 1) % 65524
        struct.pack_into("<I", ram, offset + 4, cursor)
    result = tmp / "result.bin"
    if result.read_bytes() != ram:
        raise AssertionError(f"Unexpected console changes at offset {offset}, size {size}")
    result.unlink()


def main():
    src = Path(__file__).resolve().with_name("entry-log.S")
    token = secrets.token_hex(8)
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        subprocess.run(["clang", "--target=arm-none-eabi", f'-DPROBE_ID="{token}"',
                        "-c", src, "-o", "entry.o"], cwd=tmp, check=True)
        subprocess.run(["llvm-objcopy", "--only-section=.text", "-O", "binary",
                        "entry.o", "entry.bin"], cwd=tmp, check=True)
        signature = 0x43474244
        cases = [
            (0, 121, signature, 65524, True),
            (4096, 65519, signature, 65524, True),
            (0, 65524, signature, 65524, False),
            (0, 40, 0, 65524, False),
            (0, 40, signature, 40, False),
        ]
        for case in cases:
            check(tmp, *case, f"\nX08C_ENTRY32_{token}\n".encode())
        print(f"{len(cases)} entry checks passed")


if __name__ == "__main__":
    main()
