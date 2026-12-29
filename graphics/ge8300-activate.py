"""Per-boot GPU acceptance for X08C. Never selects slots or modifies eMMC."""
from pathlib import Path
import contextlib, hashlib, os, pwd, stat, subprocess, sys, tarfile

HERE=Path(__file__).resolve().parent
ROOT=Path('/run/x08-ge8300')
BUNDLE='d53af7aae574cb8bcace977c5d568cffd0733d42aee88f219d22b0efd6917dc9'
ADAPTER='e10e81c1586f7125a0d379fd5e86e2edb762832c72fd64a52b9045f38a22d044'

def require(ok,message):
    if not ok:raise RuntimeError(message)

def trusted(path):
    info=path.lstat()
    require(not path.is_symlink() and info.st_uid==0 and not info.st_mode & 0o022,path)

def checked(path,expected):
    trusted(path)
    data=path.read_bytes()
    require(hashlib.sha256(data).hexdigest()==expected,path)
    return data

def unpack(target):
    import io
    with tarfile.open(fileobj=io.BytesIO(checked(HERE/'muse-runtime.tgz',BUNDLE)),mode='r:gz') as tar:
        tar.extractall(target,filter='data')
    target.chmod(0o755)
    for p in target.rglob('*'):
        require(not p.is_symlink(),p)
        p.chmod(0o755 if p.is_dir() or p.stat().st_mode&0o100 else 0o644)
    # Only the verified tmpfs copies use the private SONAME. This prevents
    # Chrome's Debian GBM and Eagle's incompatible GBM from being mixed.
    for src,dst in [('libEGL.so.1','eagle.so'),('libgbm.so.1','libxgb.so.1')]:
        raw=(target/'pvr'/src).read_bytes()
        old=b'libgbm.so.1\0'
        require(raw.count(old)==1,src)
        path=target/dst
        path.write_bytes(raw.replace(old,b'libxgb.so.1\0'))
        path.chmod(0o644)
    lib=target/'chrome-gbm.so'
    lib.write_bytes(checked(HERE/'chrome-gbm.so',ADAPTER))
    lib.chmod(0o644)

def test(args,markers,timeout=55):
    p=subprocess.run([sys.executable,'-IBu',*args],stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=timeout,cwd=ROOT,
        env={'PATH':'/usr/bin:/bin:/sbin:/usr/sbin','LANG':'C.UTF-8'})
    text=p.stdout.decode(errors='replace')
    print(text[:5200],flush=True)
    require(p.returncode==0 and all(m in text for m in markers),args[0])
    require(Path('/proc/sys/kernel/tainted').read_text().strip()=='0','tainted kernel')

def keep_scanout():
    # LK owns scanout and simplefb has no runtime PM references to its
    # MT8167 memory path. Keep only the display LARB and SMI common awake.
    devices=Path('/sys/bus/platform/devices')
    for name,driver in [('14017000.smi','mtk-smi-common'),('14016000.larb','mtk-smi-larb')]:
        node=devices/name
        if (node/'driver').resolve()!=Path('/sys/bus/platform/drivers')/driver:
            print('Skipped display runtime PM for',name,flush=True)
            continue
        power=node/'power'
        try:
            if (power/'control').read_text().strip()=='auto':
                (power/'control').write_text('on\n')
            print('display',name,(power/'runtime_status').read_text().strip(),flush=True)
        except OSError as error:
            print('display PM unavailable',name,error,flush=True)

def activate():
    require(os.getuid()==0 and __debug__,'root and assertions required')
    trusted(HERE)
    trusted(Path('/run'))
    require(Path('/proc/device-tree/model').read_bytes().rstrip(b'\0')==b'Redmi X08C','board')
    require(any(l.split()[1:3]==['/run','tmpfs'] for l in Path('/proc/mounts').read_text().splitlines()),'tmpfs')
    require(Path('/sys/module/firmware_class/parameters/path').read_text().strip()==str(ROOT/'lib/firmware'),'GPU kernel required')
    require(Path('/sys/dev/char/226:128/device/driver').resolve()==Path('/sys/bus/platform/drivers/pvrsrvkm'),'driver')
    for name in ['chrome-gpu-check.py','muse-gpu-test.py','muse-render-bench.py']:
        trusted(HERE/name)
    keep_scanout()
    ROOT.mkdir(mode=0o755)
    unpack(ROOT)
    test([ROOT/'gpu-local.py','check'],['PASS isolated preflight'])
    test([ROOT/'gpu-local.py','draw'],['PowerVR Rogue GE8300','PASS system XR24'])
    # Independent acceptance: the Muse worker creates its own private device nodes.
    p=subprocess.run([sys.executable,'-Bu',HERE/'muse-gpu-test.py',HERE/'muse-render-bench.py'],
        cwd='/x08/apps',env={'PATH':'/usr/bin:/bin','PYTHONPATH':'/x08/apps'},timeout=70,
        stdout=subprocess.PIPE,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
    print(p.stdout.decode(errors='replace')[-1700:],flush=True)
    if not p.returncode and b'PASS 26 pages' in p.stdout and b'PASS 26 direct frames' in p.stdout:
        (ROOT/'muse.enabled').touch(mode=0o600)
    user=pwd.getpwnam('music')
    require(user.pw_gid and user.pw_uid,'music account')
    with contextlib.ExitStack() as undo:
        for node in [Path('/dev/dri/renderD128'),Path('/dev/pvr_sync'),Path('/dev/dma_heap/system')]:
            if node.name=='pvr_sync' and not node.exists():continue
            st=node.lstat()
            require(stat.S_ISCHR(st.st_mode) and st.st_uid==0,node)
            if node.name=='renderD128':require(st.st_rdev==os.makedev(226,128),node)
            if node.name=='system':
                expected=Path('/sys/class/dma_heap/system/dev').read_text().strip()
                require(st.st_rdev==os.makedev(*map(int,expected.split(':'))),'heap')
            undo.callback(os.chmod,node,stat.S_IMODE(st.st_mode))
            undo.callback(os.chown,node,st.st_uid,st.st_gid)
            os.chown(node,0,user.pw_gid)
            os.chmod(node,0o660)
        test([HERE/'chrome-gpu-check.py'],['GE8300','sandbox True','present True','DMA True clean True exit 0','image samples [144, 144]'])
        (ROOT/'chrome.enabled').touch(mode=0o644)
        undo.pop_all()
    print('PASS Chrome GPU acceptance')

if __name__=='__main__':activate()
