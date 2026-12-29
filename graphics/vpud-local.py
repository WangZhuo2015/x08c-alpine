"""Start the private X08C video firmware only for the lifetime of a viewer."""
import ctypes as ct
import fcntl,hashlib,os,resource,stat,subprocess,sys,time
from pathlib import Path

ROOT=Path('/run/x08-vpud')
DIGEST='96a8700c2f36a9812bad2643b1e863040c07e8634eb812082d2f3edac6acc5c2'
ARCHIVE='eec02b9e8e57aa396091ec7ba80a2fe508959220292cb39ad721b65479f163b9'
lib=ct.CDLL(None,use_errno=True)
lib.mount.argtypes=[ct.c_char_p,ct.c_char_p,ct.c_char_p,ct.c_ulong,ct.c_char_p]
def require(ok,why):
    if not ok:raise RuntimeError(why)
def check(rc):
    if rc:raise OSError(ct.get_errno(),os.strerror(ct.get_errno()))
def mount(src,dest,fs,flags,opts=None):
    check(lib.mount(src,dest,fs,flags,opts))
def validate(ROOT=ROOT):
    require(os.getuid()==0 and Path.cwd()==ROOT and ROOT.resolve()==ROOT,'location')
    require(Path('/proc/device-tree/model').read_bytes().rstrip(b'\0')==b'Redmi X08C','board')
    require(any(l.split()[1:3]==['/run','tmpfs'] for l in Path('/proc/mounts').read_text().splitlines()),'no tmpfs')
    index=[]
    for p in [ROOT.parent,ROOT,*sorted(ROOT.rglob('*'))]:
        info=p.lstat()
        require(info.st_uid==0 and not info.st_mode&0o022 and not p.is_symlink(),'ownership')
        if p.is_dir():continue
        require(p.is_file() and info.st_nlink==1,'files')
        index.append(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(ROOT)}\n')
    require(hashlib.sha256(''.join(index).encode()).hexdigest()==DIGEST,'wrong Eagle VPU runtime')
    for folder in ['proc','dev','sys','tmp']:require(not list(Path(folder).iterdir()),folder)
def isolate(hardware):
    os.unshare(os.CLONE_NEWNS|os.CLONE_NEWNET)
    mount(None,b'/',None,0x44000)
    mount(b'tmpfs',b'dev',b'tmpfs',10,b'mode=0755,size=64k')
    mount(b'tmpfs',b'tmp',b'tmpfs',14,b'mode=1777,size=2m')
    for n in ['null','zero','urandom']+(['vpu'] if hardware else []):
        st=(Path('/dev')/n).lstat()
        require(stat.S_ISCHR(st.st_mode),n)
        if n=='vpu':
            dev=Path('/sys/dev/char')/f'{os.major(st.st_rdev)}:{os.minor(st.st_rdev)}'
            require('DEVNAME=vpu' in (dev/'uevent').read_text().splitlines(),'unexpected vpu')
            require(Path('/sys/class/video4linux/video0/name').read_text().strip()=='mtk-vcodec-dec','codec')
        os.mknod('dev/'+n,stat.S_IFCHR|0o600,st.st_rdev)
    # The board model alone omits the SoC, which VPUD parses from model.
    # Export only the validated chip identifier and this namespace's /proc/self.
    require(b'mediatek,mt8167' in Path('/proc/device-tree/compatible').read_bytes(),'chip')
    mount(b'tmpfs',b'proc',b'tmpfs',14,b'mode=0755,size=64k')
    Path('proc/device-tree').mkdir()
    Path('proc/device-tree/model').write_bytes(b'Redmi X08C MT8167\0')
    Path('proc/.tasks').mkdir()
    os.symlink('.tasks/self','proc/self')
    mount(None,b'proc',None,47)
    os.unshare(os.CLONE_NEWPID)
def launch(hardware,session=False):
    caps=int(Path('/proc/sys/kernel/cap_last_cap').read_text())
    def enter():
        os.chroot('.')
        os.chdir('/')
        mount(b'proc',b'/proc/.tasks',b'proc',15,b'subset=pid')
        os.setgroups([])
        if session:check(lib.prctl(1,9,0,0,0)) # Terminate with the supervisor.
        resource.setrlimit(resource.RLIMIT_CORE,(0,0))
        if hardware:
            resource.setrlimit(resource.RLIMIT_RTPRIO,(1,1))
            resource.setrlimit(resource.RLIMIT_RTTIME,(500000,1000000))
        check(lib.prctl(38,1,0,0,0))
        # This driver requires CAP_SYS_RAWIO on open. No other capabilities.
        for n in range(caps+1):
            if hardware and n==17:continue
            check(lib.prctl(24,n,0,0,0))
    command=['/usr/bin/vpud','-f'] if hardware else ['/lib64/ld-linux-aarch64.so.1','--list','/usr/bin/vpud']
    return subprocess.Popen(command,stdin=subprocess.DEVNULL,preexec_fn=enter,start_new_session=True,
                            stdout=subprocess.DEVNULL if session else None,
                            env={'LD_LIBRARY_PATH':'/lib','LC_ALL':'C','TMPDIR':'/tmp'})
def status(proc):
    fields=(Path('/proc')/str(proc.pid)/'status').read_text().splitlines()
    return dict(line.split(':',1) for line in fields)

def wait_firmware(child,owner):
    # On the qualified kernel the two IPI readers park here only after VPUD
    # registered its channels. Count both before opening video0. A blind
    # one-second wait could overflow the live queue and lose the first GOP.
    tasks=Path('/proc')/str(child.pid)/'task'
    deadline=time.monotonic()+2
    seen=False
    while not owner.poll(20):
        require(child.poll() is None,'firmware exited during startup')
        require(time.monotonic()<deadline,'firmware readiness timeout')
        fields=status(child)
        ready=False
        if int(fields['Threads'])>=6:
            require(int(fields['CapEff'],16)==1<<17,'capabilities')
            try:
                ready=sum((t/'wchan').read_text().strip()=='vcu_ipi_get' for t in tasks.iterdir())>=2
            except FileNotFoundError:pass  # thread still changing
        if ready and seen:return True
        seen=ready
    return False

def supervise(running,session=False):
    import select,signal
    def stop(signum,frame):raise SystemExit(128+signum)
    signal.signal(signal.SIGTERM,stop)
    owner=select.poll()
    if session:
        require(stat.S_ISFIFO(os.fstat(0).st_mode),'viewer pipe required')
        owner.register(0,select.POLLIN)
        if owner.poll(0):return
    isolate(running)
    child=launch(running,session)
    try:
        if not running:
            require(child.wait(timeout=4)==0,'loader failed')
            print('PASS isolated ARM64 dependencies')
            return
        if session:
            if not wait_firmware(child,owner):return
        else:time.sleep(1)
        require(child.poll() is None,'daemon exited '+str(child.returncode))
        fields=status(child)
        require(int(fields['CapEff'],16)==1<<17,'capabilities')
        if not session:
            print('VPUD pid',child.pid,'threads',fields['Threads'].strip(),'rawio only',flush=True)
            raise SystemExit(child.wait())
        require(int(fields['Threads'])>=6,'initialization')
        print('ready',flush=True)
        while child.poll() is None:
            if owner.poll(500):return
        raise RuntimeError('video service exited')
    finally:
        if child.poll() is None:
            child.terminate()
            try:child.wait(timeout=2)
            except subprocess.TimeoutExpired:child.kill();child.wait(timeout=2)

def qualified():
    # The earlier A/B kernels either lack VCU, have the file-handle bug,
    # or remap LK's display clients into an empty IOMMU domain.
    kernel=os.uname()
    require(kernel.release=='7.3.0-x08c' and
            kernel.version in ('#3 SMP PREEMPT Sat Dec 26 06:51:55 UTC 2026',
                               '#4 SMP PREEMPT Sat, 26 Dec 2026 13:30:00 +0000'),'unqualified kernel')
    require(Path('/proc/sys/kernel/tainted').read_text().strip()=='0','tainted')
    for node in ['ovl0@14007000','rdma0@14009000','rdma1@1400a000','wdma0@1400b000']:
        require((Path('/proc/device-tree/soc')/node/'status').read_bytes()==b'disabled\0','display')
    irq=next(line for line in Path('/proc/interrupts').read_text().splitlines() if line.endswith('10203000.m4u'))
    counts=irq.split()[1:]
    require('MT_CIRQ' in counts and counts.index('MT_CIRQ')>0
            and not any(map(int,counts[:counts.index('MT_CIRQ')])),'M4U')

def preview():
    import io,tarfile,tempfile
    qualified()
    require(any(l.split()[1:3]==['/run','tmpfs'] for l in Path('/proc/mounts').read_text().splitlines()),'no tmpfs')
    space=os.statvfs('/run')
    require(space.f_bavail*space.f_frsize>=6<<20,'tmpfs space')
    bundle=Path(__file__).resolve().with_name('vpud.tgz')
    for p in (bundle,bundle.parent,Path('/run')):
        st=p.lstat()
        require(st.st_uid==0 and not st.st_mode&0o022 and not p.is_symlink(),'ownership')
    require(bundle.is_file() and bundle.stat().st_size<3<<20,'archive')
    raw=bundle.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==ARCHIVE,'archive digest')
    with tempfile.TemporaryDirectory(dir='/run',prefix='x08-vpud-') as folder:
        root=Path(folder)
        with tarfile.open(fileobj=io.BytesIO(raw),mode='r:gz') as archive:
            archive.extractall(root,filter='data')
        del raw
        # Only the child enters the private mount namespace. The parent
        # reclaims the verified tmpfs files even when the viewer disappears.
        child=os.fork()
        if not child:
            code=1
            try:
                os.chdir(root)
                validate(root)
                supervise(True,True)
                code=0
            finally:os._exit(code)
        _,status=os.waitpid(child,0)
        require(os.waitstatus_to_exitcode(status)==0,'preview stopped')

def main():
    require(sys.argv[1:] in (['check'],['serve'],['session']),'use check, serve or session')
    os.umask(0o077)
    with open('/run/x08-vpud.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if sys.argv[1]=='session':return preview()
        validate()
        supervise(sys.argv[1]=='serve')
if __name__=='__main__':main()

