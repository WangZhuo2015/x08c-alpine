"""Offline-only X08C VDEC B variant. No device access or flashing."""
import argparse
import hashlib
from pathlib import Path
import struct
import zlib

import accel_clocks
from layers import L1, L2, checked, repack

SOURCE = '5039f06df5b9aadc780932356d65a5c66a0b99dfc3ed117cadbe6e762a15247a'
MM = '/soc/syscon@14000000'
COMMON = '/soc/smi@14017000'
LARB = '/soc/larb@14016000'
M4U = '/soc/m4u@10203000'
FIRMWARE = {'/soc/ovl0@14007000': 0, '/soc/rdma0@14009000': 1, '/soc/wdma0@1400b000': 2}


def edit(dt, firmware=True):
    def cells(node, prop):
        return list(map(int, checked('fdtget', '-t', 'u', dt, node, prop).split()))

    accel_clocks.check(dt)
    provider, = cells(MM, 'phandle')
    assert cells(MM, '#clock-cells') == [1]
    pd = cells(MM, 'power-domains')
    assert pd == cells('/soc/syscon@10006000/power-controller', 'phandle') + [0]
    clocks = []
    for node, index in [(COMMON, 0), (LARB, 1)]:
        assert cells(node, 'power-domains') == pd
        assert cells(node, 'clocks') == [provider, index] * 2
        clocks.extend([provider, index])

    for node in (L1, L2):
        assert checked('fdtget', dt, node, 'compatible').strip() == b'simple-framebuffer'
        assert cells(node, 'stride') == [3200]
        props = checked('fdtget', '-p', dt, node).split()
        for key, values in [('clocks', clocks), ('power-domains', pd)]:
            assert key.encode() not in props
            checked('fdtput', '-t', 'u', dt, node, key, *map(str, values))
            assert cells(node, key) == values
    if firmware:
        # LK programs physical OVL addresses. No native display driver will
        # map these addresses into a Linux DMA domain. Leave the firmware's
        # clients alone but keep SMI clocks and the decoder's M4U and LARB2.
        iommu, = cells(M4U, 'phandle')
        larbs = cells(M4U, 'mediatek,larbs')
        assert larbs[0] == cells(LARB, 'phandle')[0]
        assert larbs[2] == cells('/soc/larb@16010000', 'phandle')[0]
        for node, port in FIRMWARE.items():
            assert cells(node, 'iommus') == [iommu, port]
            assert b'status' not in checked('fdtget', '-p', dt, node).split()
            checked('fdtput', '-t', 's', dt, node, 'status', 'disabled')
        for node in (*FIRMWARE, '/soc/rdma1@1400a000'):
            assert checked('fdtget', dt, node, 'status').strip() == b'disabled'
        assert cells('/soc/vcu@16000000', 'iommus') == [iommu, 64]
        assert cells('/soc/codec@16000000', 'iommus') == [
            v for idx in range(64, 71) for v in (iommu, idx)]
        print('firmware owns display clients, VCU and VDEC keep LARB2')
    accel_clocks.check(dt)
    print('both planes: clocks', clocks, 'power-domains', pd)
    print('inner dtb', hashlib.sha256(dt.read_bytes()).hexdigest())


def undo(dt, firmware=True):
    if firmware:
        for node in FIRMWARE:
            checked('fdtput', '-d', dt, node, 'status')
    for node in (L1, L2):
        for key in ('clocks', 'power-domains'):
            checked('fdtput', '-d', dt, node, key)


def inspect(raw):
    size, _, rdlen = struct.unpack_from('<III', raw, 8)
    rdpos = 2048 + ((size + 2047) // 2048) * 2048
    part = raw[2048:2048 + size]
    rd = raw[rdpos:rdpos + rdlen]
    data = zlib.decompressobj(31)
    payload = data.decompress(part)
    assert data.eof and payload[0x60000:0x60000 + rdlen] == rd
    assert not any(raw[rdpos + rdlen:])
    digest = hashlib.sha1(b''.join(p + struct.pack('<I', len(p)) for p in (part, rd, b'', b'')))
    assert raw[576:608] == digest.digest().ljust(32, b'\0')
    return raw[:8], raw[12:576], raw[608:2048], payload[:4096], payload[0x60000:], data.unused_data, rd


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    options = parser.add_mutually_exclusive_group()
    options.add_argument('--out', type=Path, help='optional new file for the verified 16 MiB image')
    options.add_argument('--verify-clock-only', action='store_true',
                         help='reproduce the failed first variant in memory only')
    args = parser.parse_args()
    old = checked('zstd', '-dc', args.source)
    firmware = not args.verify_clock_only
    new = repack(old, SOURCE, lambda dt: edit(dt, firmware), lambda dt: undo(dt, firmware))
    assert len(new) == len(old) and inspect(new) == inspect(old)
    print('verified reversible DT edit, GPU/codec clocks, header, loader, kernel, initrd and outer DT')
    print('candidate', hashlib.sha256(new).hexdigest(), len(new))
    if args.out:
        with args.out.open('xb') as dst:
            dst.write(new)
