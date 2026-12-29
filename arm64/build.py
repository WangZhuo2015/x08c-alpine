"""X08C AArch64 boot image builder. Run from an empty staging directory."""
from pathlib import Path
import gzip, hashlib, os, runpy, struct, subprocess as sp, sys
here = Path(__file__).resolve().parent
common = runpy.run_path(str(here.parent / 'make-ram-image.py'))
stock, image, dt, alpine, tag, *opts = sys.argv[1:]
assert opts in ([], ["--touch"], ["--accel-probe"], ["--accel-linux"])
accel_probe = opts == ["--accel-probe"]
accel_linux = opts == ["--accel-linux"]
if not __debug__:sys.exit("Build requires assertions")
assert len(tag)==16 and all(ch in '0123456789abcdef' for ch in tag)
old = Path(stock).read_bytes()
assert hashlib.sha256(old).hexdigest() == 'bfd2c227b85477f39f47e2acc37d2bf0abf54811f7ec2462f28355355c117469'
length = struct.unpack_from('<I', old, 8)[0]
tree = old[2048+struct.unpack_from('<I', old, 2048+44)[0]:2048+length]
assert struct.unpack_from('>II', tree) == (0xd00dfeed, len(tree))
kernel = gzip.decompress(Path(image).read_bytes())
offset,size,flags = struct.unpack_from('<QQQ', kernel, 8)
assert offset == 0 and size >= len(kernel) and flags == 10 and 0x40200000+size <= 0x41c00000
Path('inner.Image').write_bytes(kernel)
if accel_probe or accel_linux:
    clocks = runpy.run_path(str(here.parent/'graphics'/'accel_clocks.py'))
    clocks['check'](dt)
    assert b'mediatek,mt8167-clark' in kernel and b'pvrsrvkm' in kernel
if accel_probe:
    # This init only reports driver binding over ACM, then restarts.
    rd = common['ramdisk'](alpine, tag, here.parent/'graphics'/'probe-init')
else:
    rd = common['ramdisk'](alpine, tag, here/'init', Path('volume'))
assert len(rd) <= 0x120000
Path('inner.gz').write_bytes(rd)
def run(*a):
    sp.run(a, check=True)
def build(name, dtb, args):
    Path('inner.dtb').write_bytes(Path(dtb).read_bytes())
    for key,val in (('start',0x400e0000), ('end',0x400e0000+len(rd))):
        run('fdtput','-t','x','inner.dtb','/chosen','linux,initrd-'+key,'0',format(val,'x'))
    run('fdtput','-t','s','inner.dtb','/chosen','bootargs',args)
    llvm = os.environ.get('LLVM_BIN','/opt/homebrew/opt/llvm/bin')
    run(Path(llvm)/'clang','--target=aarch64-none-elf',f'-DINNER_SIZE={size}','-c',here/'entry.S','-o','arm64.o')
    run(Path(llvm)/'llvm-objcopy','--only-section=.text','-O','binary','arm64.o',name)
    data = Path(name).read_bytes()
    assert data[0x180000:] == kernel and data[0x60000:0x60000+len(rd)] == rd
    return data
run('qemu-system-aarch64','-M','virt,dumpdtb=virt.dtb','-cpu','cortex-a35','-m','512M','-nodefaults','-display','none')
build('virt.Image','virt.dtb','console=ttyAMA0 rdinit=/init panic=2')
p=sp.run('qemu-system-aarch64 -M virt -cpu cortex-a35 -m 512M -display none -nodefaults -serial stdio -no-reboot -kernel virt.Image'.split(),capture_output=True,timeout=16)
Path('qemu-proof.log').write_bytes(p.stdout+p.stderr)
assert tag.encode()+b' arch=aarch64' in p.stdout+p.stderr,(p.stdout+p.stderr)[-500:]
print('QEMU PID1 OK', tag)
common['check_console_layout'](dt)
# LK programs three adjacent/overlaid OVL planes. The stock atag
# reservation starts 2 MiB into plane zero and crosses into plane one.
# Select the topmost ABGR plane and reserve the complete scanout range.
board=Path(dt).read_bytes()
for oldname,newname in [(b'framebuffer@7e7c0000',b'framebuffer@7f5d8000'),
                        (b'display@7e7c0000',b'display@7e5c0000')]:
    assert len(oldname)==len(newname) and board.count(oldname)==1
    board=board.replace(oldname,newname)
Path('board.dtb').write_bytes(board)
assert 0x7f5d8000+800*1280*4 == 0x7e5c0000+0x1400000 == 0x7f9c0000
run('fdtput','-t','x','board.dtb','/chosen/framebuffer@7f5d8000','reg','0','7f5d8000','0','3e8000')
run('fdtput','-t','x','board.dtb','/reserved-memory/display@7e5c0000','reg','0','7e5c0000','0','1400000')
if opts:
    from touch import configure
    configure('board.dtb')
mmc='/soc/mmc@11120000'
run('fdtput','-t','s','board.dtb',mmc,'status','disabled' if accel_probe else 'okay')
if accel_probe or accel_linux:
    layers=runpy.run_path(str(here.parent/'graphics'/'layers.py'))
    layers['add_plane'](Path('board.dtb'))
run('fdtput','-t','i','board.dtb',mmc,'max-frequency','52000000')
run('fdtput','-d','board.dtb',mmc,'mmc-hs200-1_8v')
for state in ('default','uhs'):
    for node, prop, val in [('cmd-dat','up','101'),('clk','down','102'),('rst','up','101')]:
        run('fdtput','-t','i','board.dtb','/soc/pinctrl@10005000/mmc0-'+state+'-pins/pins-'+node,'bias-pull-'+prop,val)
args='earlycon rdinit=/init clk_ignore_unused pd_ignore_unused regulator_ignore_unused cpuidle.off=1 printk.always_kmsg_dump=Y panic=12 fbcon=rotate:3 consoleblank=0 loglevel=3'
if accel_linux:
    # Private, root-owned tmpfs populated only for the on-device GPU test.
    # The regular firmware locations remain available for Wi-Fi and audio.
    args+=' firmware_class.path=/run/x08-ge8300/lib/firmware'
data=build('board.Image','board.dtb',args)
gz=gzip.compress(data,mtime=0)
assert gz[:4]==bytes.fromhex('1f8b0800')
part=gz+tree
hdr=bytearray(old[:2048])
struct.pack_into('<III',hdr,8,len(part),0x40080000,len(rd))
hdr[64:576]=b'bootopt=64S3,32N2,64N2 buildvariant=userdebug'.ljust(512,b'\0')
digest=hashlib.sha1()
for section in (part,rd,b'',b''):
    digest.update(section)
    digest.update(struct.pack('<I',len(section)))
hdr[576:608]=digest.digest().ljust(32,b'\0')
img=hdr+part+bytes(-len(part)%2048)+rd
assert len(img)<len(old)
img=img.ljust(len(old),b'\0')
target='ram-only.img' if accel_probe else 'linux64-accel.img' if accel_linux else 'linux64.img'
Path(target).write_bytes(img)
print(target,len(gz),hashlib.sha256(img).hexdigest())
