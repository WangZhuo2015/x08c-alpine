"""Launch the offline Tauri window in a private X11 session as a non-root user."""
import os
import fcntl
from pathlib import Path
import socket
import stat
import struct
import subprocess as sp
import tempfile
import time

ROOT = Path('/x08/twilight-runtime')
RELEASE = Path(__file__).resolve().parents[1]
BASE = Path('/run/x08-ge8300')
RENDER = Path('/dev/dri/renderD128')
UID = 60938
WIDTH, HEIGHT = 1280, 800
LIBRARIES = ('libGLESv2_PVR_MESA.so','libGLESv1_CM_PVR_MESA.so','libglapi.so.0',
             'libglslcompiler.so','libpvr_dri_support.so','libsrv_um.so','libusc.so','pvr_dri.so')
CLIENTS = ('libGLX_mesa.so.0','libxcb-glx.so.0','libXxf86vm.so.1','libxcb-randr.so.0')


def trusted(file):
    s = file.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_uid or s.st_mode & 0o022:
        raise PermissionError(file.name)
    return str(file)


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(2)
        except sp.TimeoutExpired:
            process.kill()
            process.wait()


def prepare_x11():
    """Create a root-owned socket directory before the first non-root Xvfb."""
    path=Path('/tmp/.X11-unix')
    try:
        path.mkdir(mode=0o1777)
    except FileExistsError:
        pass
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
    try:
        info=os.fstat(fd)
        if info.st_uid!=0:
            raise PermissionError('unexpected X11 owner')
        if stat.S_IMODE(info.st_mode)!=0o1777:
            os.fchmod(fd,0o1777)
    finally:
        os.close(fd)

def authority(host, number, cookie):
    def field(b):
        return struct.pack('>H',len(b))+b
    # Both Xlib and the WebKit child use the same per-run cookie. Neither is
    # given access to the Chrome seat. X listens on a local socket only.
    auth = field(number.encode())+field(b'MIT-MAGIC-COOKIE-1')+field(cookie)
    return b'\xff\xff'+field(b'')+auth+b'\x01\x00'+field(host.encode())+auth


def bind_graphics(folder):
    private = '/usr/lib/x08'
    names = [(BASE/'pvr'/name,name) for name in LIBRARIES]
    names += [(BASE/'eagle.so',name) for name in ('eagle.so','libEGL.so.1')]
    names += [(BASE/'libxgb.so.1','libxgb.so.1'),(BASE/'pvr/libGLESv2.so.2','gles2.so')]
    names += [(folder/name,name) for name in CLIENTS]
    names += [(folder/'twiglx.so','libGLX.so.1'),(folder/'xgles.so','libGLESv2.so.2')]
    names += [(folder/'twilight','x08-twilight'),(ROOT/'usr/bin/bwrap','bwrap')]
    cmd = []
    for path, name in names:
        cmd += ['--ro-bind',trusted(path),private+'/'+name]
    cmd += ['--ro-bind',trusted(folder/'gpu-policy'),'/usr/bin/bwrap']
    for key in ('LD_LIBRARY_PATH','LIBGL_DRIVERS_PATH','GBM_DRIVERS_PATH'):
        cmd += ['--setenv',key,private]
    for path in (RENDER,Path('/dev/pvr_sync'),Path('/dev/dma_heap/system')):
        if not path.is_char_device() or path.is_symlink():
            raise ValueError('missing GPU device')
        cmd += ['--dev-bind',str(path),str(path)]
    for path in ('/sys/dev/char','/sys/devices/platform','/sys/class/drm',
                 '/sys/bus/platform/drivers/pvrsrvkm','/sys/devices/system/cpu'):
        cmd += ['--ro-bind',path,path]
    return cmd


def command(folder, display, auth, sock):
    env = {
        'HOME':'/home/twilight','USER':'twilight','LOGNAME':'twilight','PATH':'/usr/bin:/bin',
        'LANG':'C','GDK_GL':'gles','GDK_BACKEND':'x11','DISPLAY':display,'XAUTHORITY':'/run/ui/auth',
        'GSETTINGS_BACKEND':'memory','NO_AT_BRIDGE':'1','XDG_RUNTIME_DIR':'/run/ui',
        'WEBKIT_FORCE_SANDBOX':'1','WEBKIT_FORCE_DMABUF_RENDERER':'1',
        'WEBKIT_DMABUF_RENDERER_FORCE_SHM':'1','WEBKIT_DMABUF_RENDERER_DISABLE_GBM':'1',
        'WEBKIT_WEBGL_DISABLE_GBM':'1','EGL_PLATFORM':'surfaceless','TMPDIR':'/tmp',
        'WEBKIT_USE_SKIA_FOR_COMPOSITION':'0','LIBGL_ALWAYS_INDIRECT':'1',
        '__GLX_VENDOR_LIBRARY_NAME':'mesa',
    }
    cmd = ['/usr/bin/bwrap','--die-with-parent','--unshare-pid','--unshare-net','--unshare-ipc',
           '--ro-bind',str(ROOT),'/','--proc','/proc','--dev','/dev','--tmpfs','/sys',
           '--dir','/sys/block','--dir','/sys/bus','--dir','/sys/class','--dir','/sys/module',
           '--tmpfs','/tmp','--tmpfs','/usr/lib/x08','--tmpfs','/usr/share/fonts','--tmpfs','/run',
           '--dir','/run/ui','--tmpfs','/home/twilight','--clearenv','--chdir','/home/twilight',
           '--ro-bind',sock,sock,'--ro-bind',str(auth),'/run/ui/auth',
           '--ro-bind','/usr/share/fonts/wqy-zenhei','/usr/share/fonts/wqy-zenhei']
    cmd += bind_graphics(folder)
    for key,value in env.items():
        cmd+=['--setenv',key,value]
    return cmd+['--','/usr/lib/x08/x08-twilight']


class Runtime:
    def __init__(self, stack, folder=None, direct=True):
        folder=folder or RELEASE/'bin'
        prepare_x11()
        self.stack=stack
        self.run=Path(stack.enter_context(tempfile.TemporaryDirectory(prefix='twilight-',dir='/tmp')))
        os.chown(self.run,UID,UID)
        for n in range(86,96):
            sock='/tmp/.X11-unix/X'+str(n)
            if not os.path.lexists(sock) and not os.path.lexists('/tmp/.X%d-lock' % n):
                break
        else:
            raise OSError('display occupied')
        self.display=':'+str(n)
        self.auth=self.run/'auth'
        cookie=authority(socket.gethostname(),str(n),os.urandom(16))
        with self.auth.open('xb') as file:
            os.fchmod(file.fileno(),0o600)
            os.fchown(file.fileno(),UID,UID)
            file.write(cookie)
        self.server=self.child(['/usr/bin/Xvfb',self.display,'-screen','0','1280x800x24',
                                '-auth',str(self.auth),'-nolisten','tcp','-noreset','-nocursor',
                                '-fbdir',str(self.run)],
                               env={'PATH':'/usr/bin:/bin','HOME':str(self.run),'XAUTHORITY':str(self.auth)})
        self.screen=self.run/'Xvfb_screen0'
        for _ in range(180):
            if self.screen.is_file() and Path(sock).is_socket() and self.screen.stat().st_size>=WIDTH*HEIGHT*4+100:
                break
            if self.server.poll() is not None:
                raise RuntimeError('Xvfb exited')
            time.sleep(.02)
        else:
            raise TimeoutError('Xvfb')
        self.channel, end = socket.socketpair()
        stack.callback(self.channel.close)
        self.buffer=None
        cmd=command(folder,self.display,self.auth,sock)
        if direct:
            # Keep the buffer anonymous, fixed-size and private to this run.
            self.buffer=os.memfd_create('twilight',os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING)
            stack.callback(os.close,self.buffer)
            os.ftruncate(self.buffer,4096+3*WIDTH*HEIGHT*4)
            os.pwrite(self.buffer,struct.pack('=I',1),0)
            fcntl.fcntl(self.buffer,fcntl.F_ADD_SEALS,
                        fcntl.F_SEAL_SHRINK|fcntl.F_SEAL_GROW|fcntl.F_SEAL_SEAL)
            cmd[-2:-2]=['--setenv','X08_SCANOUT','1']
        with end:
            self.app=self.child(cmd,stream=end,gpu=True)

    def child(self,cmd,env=None,stream=None,gpu=False):
        output=self.buffer if gpu and self.buffer is not None else sp.DEVNULL
        p=sp.Popen(cmd,stdin=stream or sp.DEVNULL,stdout=output,stderr=sp.DEVNULL,
                   cwd=self.run,user=UID,group=UID,
                   extra_groups=[RENDER.stat().st_gid] if gpu else [],start_new_session=True,env=env or {})
        self.stack.callback(stop,p)
        return p

    def clients(self):
        from Xlib.display import Display
        old=os.environ.get('XAUTHORITY')
        os.environ['XAUTHORITY']=str(self.auth)
        try:
            self.client=Display(self.display)
            self.stack.callback(self.client.close)
            if not self.client.has_extension('XTEST'):
                raise OSError('missing X11 extension')
            self.damage=-1
            if self.buffer is None:
                if not self.client.has_extension('DAMAGE'):
                    raise OSError('missing XDamage')
                from Xlib.ext.damage import DamageReportNonEmpty
                self.client.damage_query_version()
                self.damage=self.client.screen().root.damage_create(DamageReportNonEmpty)
                self.client.sync()
        finally:
            if old is None:
                os.environ.pop('XAUTHORITY',None)
            else:
                os.environ['XAUTHORITY']=old
        return self.client
