"""One-shot X08C GE8300 test in root-owned tmpfs. Run with python3 -IB."""
from pathlib import Path
import ctypes as ct
import hashlib,os,stat,subprocess,sys

ROOT=Path('/run/x08-ge8300')
FW='rgx.fw.22.40.54.30'
STACK='a3e05ffcc826e56997de07da7ff8095effa9521dd3bcd425d29ff0fdfd83eb08'
def require(ok,msg):
    if not ok:raise SystemExit(msg)

def verify():
    require(os.getuid()==0 and ROOT==Path.cwd() and ROOT.resolve()==ROOT,'invalid location')
    require(any(x.split()[1:3]==['/run','tmpfs'] for x in Path('/proc/mounts').read_text().splitlines()),'not tmpfs')
    def trusted(p):
        info=p.lstat()
        require(info.st_uid==0 and not info.st_mode&0o022 and not p.is_symlink(),'untrusted '+str(p))
    for p in (ROOT.parent,ROOT,*ROOT.rglob('*')):trusted(p)
    files={p.name:p for p in Path('pvr').iterdir() if p.name!='render'}
    files[FW]=Path('lib/firmware')/FW
    index=''.join(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {n}\n' for n,p in sorted(files.items()))
    require(hashlib.sha256(index.encode()).hexdigest()==STACK,'incorrect Eagle graphics stack')
    require(set(Path('lib/firmware').iterdir())=={files[FW]},'unexpected firmware')
    require(not list(Path('dev').iterdir()) and not list(Path('sys').iterdir()),'unexpected nodes')

def isolate():
    os.unshare(os.CLONE_NEWNS|os.CLONE_NEWNET)
    mount=ct.CDLL(None,use_errno=True).mount
    mount.argtypes=[ct.c_char_p,ct.c_char_p,ct.c_char_p,ct.c_ulong,ct.c_char_p]
    def attach(src,dst,fs,flags,opts=None):
        if mount(src,dst,fs,flags,opts)!=0:raise OSError(ct.get_errno(),os.strerror(ct.get_errno()))
    attach(None,b'/',None,0x44000)
    attach(b'/sys',b'sys',None,4096)
    attach(None,b'sys',None,4096|32|15)
    attach(b'tmpfs',b'dev',b'tmpfs',10,b'size=1m,mode=0755')
    attach(b'tmpfs',b'tmp',b'tmpfs',14,b'size=12m,mode=1777')
    os.umask(0)
    for name in ('null','zero','urandom','random'):
        os.mknod('dev/'+name,stat.S_IFCHR|0o666,os.stat('/dev/'+name).st_rdev)

def run(action,private_proc=False):
    # Only the last child can be PID 1 in this disposable PID namespace.
    # The host-side watchdog still enforces the timeout.
    if private_proc:os.unshare(os.CLONE_NEWPID)
    def enter():
        os.chroot('.')
        os.chdir('/')
        if private_proc:
            mount=ct.CDLL(None,use_errno=True).mount
            if mount(b'proc',b'/proc',b'proc',15,b'subset=pid')!=0:
                raise OSError(ct.get_errno(),os.strerror(ct.get_errno()))
    return subprocess.run(['/bin/gpu-launch',action],env={},preexec_fn=enter,
                          stdin=None if action=='muse' else subprocess.DEVNULL,
                          timeout=None if action=='muse' else 32).returncode

def hardware(action):
    require(Path('/sys/module/firmware_class/parameters/path').read_text().strip()==str(ROOT/'lib/firmware'),
            'not the X08C graphics kernel')
    driver=Path('/sys/dev/char/226:128/device/driver')
    require(driver.is_symlink() and driver.resolve()==Path('/sys/bus/platform/drivers/pvrsrvkm'),
            'Clark not bound')
    Path('dev/dri').mkdir()
    nodes=['dri/renderD128','pvr_sync']
    heap=Path('/sys/class/dma_heap/system/dev')
    if heap.is_file():
        Path('dev/dma_heap').mkdir()
        nodes.append('dma_heap/system')
    for name in nodes:
        p=Path('/dev')/name
        if name=='pvr_sync' and not p.exists():continue
        st=p.lstat()
        require(stat.S_ISCHR(st.st_mode),'expected '+name)
        if name.startswith('dri'):require(st.st_rdev==os.makedev(226,128),'wrong DRM device')
        if name=='dma_heap/system':
            require(st.st_rdev==os.makedev(*map(int,heap.read_text().split(':'))),'wrong DMA heap')
        target=Path('dev')/name
        os.mknod(target,stat.S_IFCHR|0o600,st.st_rdev)
        os.chown(target,65534,65534)
    def irq():
        for line in Path('/proc/interrupts').read_text().splitlines():
            if any(k in line.lower() for k in ('rgx','pvr',' 217 ','clark')):print(line,flush=True)
    irq()
    result=run(action,private_proc=True)
    irq()
    return result

if __name__=='__main__':
    require(sys.argv[1:] in (['check'],['draw'],['muse']),'choose check, draw or muse')
    verify()
    isolate()
    require(run('check')==0,'GPU preflight failed')
    if sys.argv[1]=='check':
        require(run('draw')==77,'render node isolation failed')
        print('PASS isolated preflight only')
    else:
        sys.exit(hardware(sys.argv[1]))
