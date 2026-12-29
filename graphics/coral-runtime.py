"""Collect a private, temporary ABI check directory from the verified Eagle ext4 image."""
from pathlib import Path
import sys,subprocess,shutil,re,os,hashlib
if not __debug__:raise SystemExit('runtime checks require assertions')
if len(sys.argv)<3 or sys.argv[3:] not in ([],['--gbm'],['--gpu-only']):
    raise SystemExit('usage: coral-runtime.py fs new-directory [--gbm | --gpu-only]')
gpu_only='--gpu-only' in sys.argv
dbg=shutil.which('debugfs') or '/opt/homebrew/opt/e2fsprogs/sbin/debugfs'
readelf=shutil.which('readelf') or '/opt/homebrew/opt/llvm/bin/llvm-readelf'
img=sys.argv[1]
out=Path(sys.argv[2])
out.mkdir(mode=0o755)
def fs(what,path):
    if not re.fullmatch(r'/[-_A-Za-z0-9.+/]+',path):raise ValueError(path)
    return subprocess.check_output([dbg,'-R',what+' '+path,img],stderr=subprocess.DEVNULL)
dirs=['/usr/lib/imgpvr','/usr/lib/imgpvr/dri','/lib/aarch64-linux-gnu','/usr/lib/aarch64-linux-gnu','/usr/bin']
files={}
for folder in dirs:
    for line in fs('ls -p',folder).decode().splitlines():
        if line.count('/')>=6:
            name=line.split('/')[5]
            files.setdefault(name,folder+'/'+name)
def resolve(path):
    for _ in range(6):
        info=fs('stat',path)
        if b'Type: regular' in info:return path
        m=re.search(rb'Fast link dest: "([^"]+)"',info)
        if not m:raise ValueError(path)
        path=os.path.normpath(os.path.join(os.path.dirname(path),m[1].decode()))
    raise ValueError('link loop')
def add(name):
    p=out/name
    if p.exists():return
    src=resolve(files[name])
    data=fs('cat',src)
    if data[:6]!=b'\x7fELF\x02\x01' or data[18:20]!=b'\xb7\x00':
        raise ValueError(src)
    p.write_bytes(data)
    p.chmod(0o755 if name in ('vpud','ld-linux-aarch64.so.1') else 0o644)
    for dep in re.findall(r'Shared library: \[([^\]]+)\]',subprocess.check_output([readelf,'-d',str(p)]).decode()):
        add(dep)
for name in ['libEGL.so.1','libGLESv2.so.2','pvr_dri.so',
             'libpvr_dri_support.so','libGLESv2_PVR_MESA.so','libglslcompiler.so','libusc.so']:
    add(name)
if gpu_only or '--gbm' in sys.argv[3:]:
    add('libgbm.so.1')
if gpu_only:
    add('libGLESv1_CM_PVR_MESA.so')
else:
    add('vpud')
    add('libvcodec_oal.so')
    assert b'gH264_DRV_IF' in (out/'libvpud_vcodec.so').read_bytes()
assert all(s in (out/'libsrv_um.so').read_bytes() for s in (b'1.11@5516664',b'22.40.54.30'))
fw=fs('cat','/lib/firmware/rgx.fw.22.40.54.30')
assert hashlib.sha256(fw).hexdigest()=='c8721abf4a985c2f7978c0fadcc3d0d4f30c5405fb7bb210f9143760dae756cf'
if gpu_only:
    (out/'rgx.fw.22.40.54.30').write_bytes(fw)
print('AArch64 closure',len(list(out.iterdir())),'BVNC 22.40.54.30 DDK 1.11@5516664')
print('PVR firmware',len(fw),'header version',int.from_bytes(fw[-4096:-4092],'little'))
if not gpu_only:print('VPU H264 interface present')

