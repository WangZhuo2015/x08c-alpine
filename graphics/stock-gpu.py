"""Read only X08C graphics metadata, without mounting or extracting vendor."""
import argparse
import gzip
import hashlib
from pathlib import Path
import re
import struct
import subprocess


def u32(data, offset):
    return struct.unpack_from('<I', data, offset)[0]


class Vendor:
    """Reader for this board's trusted, unsparsed 4 KiB ext4 partition."""
    def __init__(self, path):
        # Keep only nonempty blocks in RAM. No decompressed 512 MiB disk image.
        self.blocks = {}
        empty = bytes(4096)
        with subprocess.Popen(['zstd', '-dc', str(path)], stdout=subprocess.PIPE) as p:
            for index, data in enumerate(iter(lambda: p.stdout.read(4096), b'')):
                if data != empty:
                    self.blocks[index] = data
            if p.wait():
                raise ValueError('zstd decompression failed')
        sb = self.blocks[0][1024:]
        if sb[56:58] != b'\x53\xef' or u32(sb,24) != 2 or u32(sb,96) & 128:
            raise ValueError('expected X08C 4 KiB ext4, 32-byte group descriptors')
        self.group = u32(sb,40)
        self.size = struct.unpack_from('<H', sb, 88)[0]

    def read(self, ino):
        group, index = divmod(ino-1, self.group)
        table = u32(self.blocks[1], 32*group+8)
        block, off = divmod(index*self.size,4096)
        inode = self.blocks[table+block][off:off+self.size]
        length = u32(inode,4)
        if length > 16777216:
            raise ValueError('unexpected graphics file size')
        out = bytearray(length)

        def walk(node):
            magic, count, _, depth = struct.unpack_from('<4H', node)
            if magic != 0xf30a or depth > 3:
                raise ValueError('expected extents')
            for i in range(count):
                off = 12*(i+1)
                if depth:
                    walk(self.blocks[u32(node,off+4)])
                    continue
                logical, n, high, physical = struct.unpack_from('<IHHI',node,off)
                if high or n > 32768:
                    raise ValueError('unexpected extent')
                for j in range(n):
                    pos = (logical+j)*4096
                    if pos < length and physical+j in self.blocks:
                        out[pos:pos+4096] = self.blocks[physical+j][:length-pos]
        walk(inode[40:])
        return bytes(out)

    def directory(self, ino):
        data = self.read(ino)
        items = {}
        i = 0
        while i < len(data):
            num, size, length, kind = struct.unpack_from('<IHBB',data,i)
            if size < 8:
                raise ValueError('malformed directory')
            if num and kind in (1,2):
                items[data[i+8:i+8+length].decode()] = num
            i += size
        return items

    def graphics(self):
        if '.x08c-volume' in self.directory(2):
            print('Reformatted X08C volume. Ignoring residual directory entries.')
            return
        for directory in ('lib','lib/egl','lib/hw','lib/modules','lib64','lib64/egl',
                          'lib64/hw','lib64/modules','firmware','bin'):
            node = 2
            for part in directory.split('/'):
                node = self.directory(node).get(part)
                if not node:
                    break
            if not node:
                continue
            for name, ino in sorted(self.directory(node).items()):
                if re.match(r'^(rgx\.fw|pvrsrv|vpud$|lib(EGL|IMGegl|GLES|srv_um|PVRScope|vcodec|MtkOmxVdec|MtkOmxCore)|vulkan\.rogue|gralloc\.)', name):
                    blob = self.read(ino)
                    arch = {b'\x7fELF\x01': 'ELF32', b'\x7fELF\x02': 'ELF64'}.get(blob[:5], 'data')
                    if arch != 'data' and blob[5] == 1:
                        machine = struct.unpack_from('<H', blob, 18)[0]
                        arch += ' ' + {8:'MIPS', 40:'ARM', 183:'AArch64'}.get(machine, str(machine))
                    print(f'/vendor/{directory}/{name} {arch} {len(blob)} B sha256={hashlib.sha256(blob).hexdigest()}')
                    if name.startswith('rgx.fw') and len(blob) >= 4096:
                        # First gate in pvr_fw.c of lscorcia/linux@2fb2bc1.
                        version = u32(blob, len(blob)-4096)
                        print(f'    PowerVR info_version={version}, expected=3, '
                              + ('further checks required' if version == 3 else 'incompatible header'))
                    tags = re.findall(rb'\b(?:22\.\d+\.\d+\.\d+|lib(?:hardware|log|utils|cutils|nativewindow|binder|ion|sync|c)\.so|1\.10@\d+)\b',blob)
                    if tags:
                        print('   ', ' '.join(s.decode() for s in sorted(set(tags))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('backup', type=Path)
    root = parser.parse_args().backup
    with gzip.open(root/'stock-kernel.config.gz','rt') as cfg:
        for line in cfg:
            if line.startswith(('# Linux/', 'CONFIG_ARM=', 'CONFIG_ARM64=', 'CONFIG_MTK_GPU_', 'CONFIG_MTK_ION=',
                                'CONFIG_MTK_VIDEOCODEC_DRIVER=', 'CONFIG_MTK_VPU_SUPPORT=', '# CONFIG_MTK_VPU_SUPPORT ')):
                print(line.rstrip())
    dt = subprocess.check_output(['dtc','-qqq','-I','dtb','-O','dts',str(root/'running-board.dtb')], text=True)
    for match in re.finditer(r'(?m)^\s*(?:\w+:\s*)?(?:vdec@16020000|clark@13000000|mfgcfg@13ffe000|mfgsys-(?:2d|async)|mtgpufreq)\s*\{[^{}]+\};', dt):
        print(match[0].strip())
    for volume in ('vendor_a.img.zst', 'vendor_b.img.zst'):
        if (root/volume).is_file():
            print(volume)
            Vendor(root/volume).graphics()


if __name__ == '__main__':
    main()
