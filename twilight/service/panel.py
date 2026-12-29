"""The display owner alone projects touch, scans X11 and updates both LCD planes."""
import contextlib
import ctypes as ct
import fcntl
import mmap
import os
from pathlib import Path
import select
import stat
import struct
import time

from window import WIDTH as W, HEIGHT as H, UID, RELEASE

# A 60 Hz panel needs one fresh surface per tick. Allow a little scheduling
# jitter, coalesce overlapping damage and sleep completely on static screens.
FRAME_INTERVAL=1/60
MIN_PRESENT=FRAME_INTERVAL*.80
SIZE=W*H*4
ALL=(1<<(H//32))-1
EVENT=struct.Struct('llHHi')
STATE=Path('/run/x08-twilight.state')


class Touch:
    def __init__(self, mode):
        if type(mode) is not int or mode not in range(8):
            raise ValueError('calibration')
        self.mode=mode
        self.x=self.y=None
        self.down=self.pressed=self.dropped=self.awaiting_sync=False

    def event(self, kind, code, value):
        if (kind,code)==(0,3):
            self.dropped=True
            self.awaiting_sync=False
            return self.reset(cancel=True)
        if self.dropped:
            if (kind,code)==(1,330) and value==0:
                self.awaiting_sync=True
            elif (kind,code)==(0,0) and self.awaiting_sync:
                self.dropped=self.awaiting_sync=False
            return None
        if (kind,code)==(1,330):
            self.down=bool(value)
        elif (kind,code)==(3,0):
            self.x=value
        elif (kind,code)==(3,1):
            self.y=value
        elif (kind,code)==(0,0):
            if not self.down:
                return self.reset()
            if self.x is None or self.y is None:
                return
            x,y=(self.y,self.x) if self.mode&1 else (self.x,self.y)
            if self.mode&2:
                x=W-1-x
            if self.mode&4:
                y=H-1-y
            if not (0<=x<W and 0<=y<H):
                return
            name='move' if self.pressed else 'press'
            self.pressed=True
            return (name,x,y)

    def reset(self,cancel=False):
        down=self.pressed
        self.down=self.pressed=False
        if cancel:
            self.x=self.y=None
            # Move off any control before releasing XTest. A dropped evdev
            # packet or another application taking over is not a valid tap.
            return ('cancel',W-1,H-1) if down else None
        return ('release',0,0) if down else None


def layout(header):
    h=struct.unpack('>25I',header)
    if h[1:8]!=(7,2,24,W,H,0,0) or h[11:13]!=(32,W*4):
        raise ValueError('XWD dimensions')
    fmt={(0xff0000,0xff00,0xff):1,(0xff,0xff00,0xff0000):0}
    return h[0]+12*h[19],fmt[h[14:17]]


def scan_function(library):
    fn=ct.CDLL(str(library)).twilight_scan
    ptr,n,i=ct.c_void_p,ct.c_size_t,ct.c_int
    fn.argtypes=(ptr,n,ptr,n,ptr,n,ct.c_uint,i,i,ct.c_char_p,n,i,i)
    fn.restype=i
    return fn


def address(buffer,offset=0):
    return ct.addressof(ct.c_uint8.from_buffer(buffer,offset))


class Scan:
    def __init__(self, front, source, offset, bgr, library):
        if len(source)!=offset+SIZE or offset<0 or len(front)!=SIZE:
            raise ValueError('buffer size')
        self.scan=scan_function(library)
        self.restore=ct.CDLL(str(library)).twilight_cover
        self.restore.argtypes=(ct.c_void_p,ct.c_size_t,ct.c_void_p,ct.c_size_t,ct.c_int,ct.c_int,ct.c_int)
        self.restore.restype=ct.c_int
        self.source,self.front=source,front
        self.last=bytearray(SIZE)
        self.input=address(source,offset)
        self.output=address(front)
        self.snapshot=address(self.last)
        self.bgr=bgr
        self.buffer=None
        self.video=False

    def cover(self,decoded):
        if self.restore(self.output,SIZE,self.snapshot,SIZE,self.bgr,*decoded.window.pos):
            raise ValueError('invalid portrait position')

    def bind(self,buf,library):
        if len(buf)!=4096+3*SIZE:
            raise ValueError('shared buffer size')
        self.buffer=buf
        self.acquire=ct.CDLL(str(library)).twilight_acquire
        self.acquire.argtypes=(ct.c_void_p,ct.c_int)
        self.acquire.restype=ct.c_int
        self.current=2
        self.bgr=1

    def draw(self, force, decoded=None, bands=ALL):
        if self.buffer is not None:
            self.current=self.acquire(address(self.buffer),self.current)
            if self.current not in range(3):
                raise ValueError('invalid shared slot')
            self.input=address(self.buffer,4096+self.current*SIZE)
        mask=decoded.mask if decoded else None
        x,y=decoded.window.pos if decoded else (0,0)
        n=self.scan(self.output,SIZE,self.input,SIZE,self.snapshot,SIZE,bands,self.bgr|2*int(self.video),
                    int(force),mask,len(mask) if mask else 0,x,y)
        if n<0:
            raise ValueError('invalid panel update')
        return n


class Display:
    def __init__(self, stack, runtime, backend, *, headless=False, library=None):
        import panel_layers
        self.backend=backend
        self.headless=headless
        self.runtime=runtime
        self.client=runtime.clients()
        self.touch=self.stream=self.lock=None
        self.decoded=self.plane=self.failed=None
        self.ready=self.owned=self.changed=False
        self.full=True
        self.dim=False
        self.frame_check=self.last_light=self.last_present=0
        self.armed=0
        self.frames=self.tiles=0
        self.next_report=0
        fd=os.open(runtime.screen,os.O_RDONLY|os.O_CLOEXEC|os.O_NOFOLLOW)
        with os.fdopen(fd,'rb') as src:
            st=os.fstat(fd)
            if (not stat.S_ISREG(st.st_mode) or st.st_uid!=UID or
                    not SIZE+100<=st.st_size<=SIZE+262144):
                raise ValueError('unexpected XWD file')
            offset,bgr=layout(src.read(100))
            mapped=stack.enter_context(mmap.mmap(fd,0,access=mmap.ACCESS_COPY))
        if headless:
            front=bytearray(SIZE)
        else:
            if not panel_layers.verified(0,panel_layers.MAIN,'a8b8g8r8'):
                raise ValueError('unsupported panel')
            self.lock=stack.enter_context(open('/run/x08-display','a+b'))
            if (RELEASE/'service/camera.py').is_file() and (RELEASE/'service/preview.py').is_file():
                import preview
                if panel_layers.available() and os.access(preview.PRESENTER,os.X_OK):
                    backend.video=preview.Live(self.lock,backend.emit,backend.wake)
            with open('/dev/fb0','r+b',buffering=0) as fb:
                front=stack.enter_context(mmap.mmap(fb.fileno(),SIZE,access=mmap.ACCESS_WRITE))
            self.touch=Touch(int(Path('/x08/touch-map').read_text()))
        self.out=Scan(front,mapped,offset,bgr,library or RELEASE/'bin/scan.so')
        self.received=False
        if runtime.buffer is not None:
            self.out.bind(stack.enter_context(mmap.mmap(runtime.buffer,0)),library or RELEASE/'bin/scan.so')
        stack.callback(self.close)

    def pointer(self, action):
        if not action:
            return
        from Xlib.ext.xtest import fake_input
        from Xlib import X
        op,x,y=action
        if op!='release':
            fake_input(self.client,X.MotionNotify,x=x,y=y)
        if op!='move':
            fake_input(self.client,X.ButtonPress if op=='press' else X.ButtonRelease,1)
        self.client.flush()

    def input(self):
        move=None
        while self.stream:
            events=self.stream.read(EVENT.size*64)
            if not events:
                break
            for _,_,kind,code,value in EVENT.iter_unpack(events):
                action=self.touch.event(kind,code,value)
                if action and action[0]=='move':
                    move=action
                elif action:
                    self.pointer(move)
                    move=None
                    self.pointer(action)
            if len(events)<EVENT.size*64:
                break
        self.pointer(move)

    def acquire(self):
        import panel_layers
        if self.owned and (not self.lock or self.stream):
            return True
        if self.lock:
            try:
                fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                self.suspend()
                return False
            if not self.stream:
                self.stream=open(panel_layers.touch_path(),'rb',buffering=0)
                os.set_blocking(self.stream.fileno(),False)
        self.owned=True
        return True

    def unlock(self):
        if self.lock and self.owned:
            fcntl.flock(self.lock,fcntl.LOCK_UN)
        self.owned=False

    def suspend(self):
        if self.stream:
            self.stream.close()
            self.stream=None
            with contextlib.suppress(Exception):
                self.pointer(self.touch.reset(cancel=True))
        self.hide()
        self.full=True
        if not self.backend.video or not self.backend.video.active.is_set():
            self.unlock()

    def hide(self):
        if self.decoded:
            if self.owned and self.ready:
                self.out.cover(self.decoded)
            self.decoded.close()
            self.decoded=None
        if self.plane:
            self.plane.close()
            self.plane=None

    def avatar(self, now):
        if self.backend.portrait is None:
            return
        window,motion=self.backend.portrait.state()
        if window!=self.failed:
            self.failed=None
        if self.decoded and self.decoded.window!=window:
            self.hide()
        if not window or window==self.failed:
            return
        try:
            if not self.decoded:
                import muse_avatar as av, portrait
                warm=self.backend.portrait.claim()
                try:
                    self.decoded=portrait.Decoder(window,warm)
                finally:
                    if warm:
                        warm.clear()
                if not self.headless:
                    self.plane=av.AvatarPlane(self.decoded.stage.mask,window.pos)
                    self.plane.write(self.decoded.raw)
                self.full=True
            if self.decoded.next_frame(now,motion):
                if self.plane:
                    self.plane.write(self.decoded.raw)
                self.tiles+=1
        except (OSError,AttributeError,ValueError,BufferError):
            self.failed=window
            self.hide()
            self.backend.emit('muse.overlay',{'available':False,'ticket':window.ticket})

    def damage(self):
        changed=False
        while self.client.pending_events():
            event=self.client.next_event()
            if getattr(event,'damage',None)==self.runtime.damage:
                changed=True
        if changed:
            self.client.damage_subtract(self.runtime.damage)
            self.client.flush()
            if self.out.buffer is None:
                self.client.sync()
                self.changed=True
        if self.out.buffer is not None and self.backend.frame.is_set():
            self.backend.frame.clear()
            self.received=self.changed=True

    def close(self):
        if not self.headless:
            STATE.unlink(missing_ok=True)
        self.suspend()
        if self.backend.video and self.backend.video.active.is_set():
            if self.backend.camera:
                self.backend.camera.close()
            deadline=time.monotonic()+5
            while self.backend.video.active.is_set() and time.monotonic()<deadline:
                time.sleep(.025)
            self.unlock()
        self.backend.released.set()

    def report(self,now):
        # A health check needs only process identity and counters. No titles,
        # input, camera identifiers, contact details or messages are written.
        if self.headless or now<self.next_report or not self.backend.visible.is_set():
            return
        self.next_report=now+2
        mode=('sleep' if self.dim else 'external' if self.backend.handoff.is_set()
              else self.backend.page or 'loading')
        path=STATE.with_suffix('.new')
        path.write_text(f'{os.getpid()} {mode} {self.frames} {self.tiles} {int(now)}\n')
        path.replace(STATE)

    def run(self):
        from key_service import FAULT
        start=time.monotonic()
        while not self.backend.exiting.is_set():
            now=time.monotonic()
            if (self.runtime.server.poll() is not None or self.runtime.app.poll() is not None or
                    self.backend.failure.is_set()):
                raise RuntimeError('window ended')
            if not self.ready and now-start>17:
                raise TimeoutError('window not ready')
            if not self.headless and now-self.last_light>.22:
                self.last_light=now
                dim=FAULT.exists()
                if dim!=self.dim:
                    self.dim=dim
                    self.backend.emit('shell.backlight',{'on':not dim})
                    self.full=True
            self.damage()
            if not self.ready and self.backend.presented.is_set() and (self.out.buffer is None or self.received):
                if not self.armed:
                    self.armed=now
                # The X server may still own the first pending surface when
                # WebKit issues its second animation frame callback.
                if now-self.armed>.12:
                    self.ready=True
            paused=self.backend.handoff.is_set()
            due=now+.115
            if paused:
                self.suspend()
                self.backend.released.set()
            elif self.ready and not self.dim and self.acquire():
                if self.stream:
                    self.input()
                show=bool(self.backend.video and self.backend.video.visible.is_set() and self.backend.page=='camera')
                if show!=self.out.video:
                    self.out.video=show
                    self.full=True
                self.avatar(now)
                if self.full or (self.changed and now-self.last_present>=MIN_PRESENT) or now>=self.frame_check:
                    if self.out.draw(self.full,self.decoded):
                        self.frames+=1
                    self.frame_check=now+1.75
                    self.last_present=now
                    self.changed=self.full=False
                    if not self.backend.visible.is_set():
                        self.backend.visible.set()
                if self.changed:
                    due=min(due,self.last_present+MIN_PRESENT)
                if self.decoded and self.decoded.stage.clip:
                    due=min(due,self.decoded.next)
                if self.backend.page=='home' and not self.decoded and not (self.touch and self.touch.down):
                    self.unlock()
            elif self.dim and not paused:
                self.suspend()
            if not self.ready:
                due=min(due,now+.025)
            self.report(now)
            fds=[self.backend.wake_read,self.client.fileno()]
            if self.stream:
                fds.append(self.stream)
            ready=select.select(fds,[],[],max(0,due-time.monotonic()))[0]
            if self.backend.wake_read in ready:
                self.backend.wake_read.recv(1024)
