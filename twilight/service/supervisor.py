"""Supervisor for one local WebView. No HTTP listener, D-Bus bridge or public RPC."""
import concurrent.futures
import contextlib
import json
import os
from pathlib import Path
import signal
import socket
import sys
import threading
import time

HERE=Path(__file__).resolve().parent
APPS=Path('/x08/apps')
if __name__=='__main__':
    sys.path[:0]=[str(HERE),str(APPS)]

from home import Home
import volume_control
from keyboard import Keyboard
from panel import Display
from window import Runtime, prepare_x11

# Only apps included in this release can open a page. Presence of an old
# SDK, account or fallback app in /x08/apps must never enable a route.
MODULES = {
    'camera': ('camera','preview'),
    'music': ('music',),
    'muse': ('conversation','requests_muse','portrait','transcript','voice'),
}
ENABLED = tuple(route for route, files in MODULES.items()
                if all((HERE/(name+'.py')).is_file() for name in files))
ROUTES = frozenset(('home', 'wifi', *ENABLED))
TAKEOVER=('camera.play','camera.bind')


class Backend:
    def __init__(self,channel, page='home'):
        self.channel=channel
        self.initial=page
        self.page=''
        self.exiting=threading.Event()
        self.failure=threading.Event()
        self.presented=threading.Event()
        self.frame=threading.Event()
        self.visible=threading.Event()
        self.handoff=threading.Event()
        self.released=threading.Event()
        self.wake_read,self.wake_write=socket.socketpair()
        self.wake_write.setblocking(False)
        self.write=threading.Lock()
        self.navigation=threading.Lock()
        self.capacity=threading.BoundedSemaphore(24)
        self.workers=concurrent.futures.ThreadPoolExecutor(max_workers=7,thread_name_prefix='twilight')
        self.inbox=threading.Thread(target=self.receive,daemon=True,name='twilight-input')
        self.updates=threading.Thread(target=self.poll,daemon=True,name='twilight-events')
        self.timestamps={}
        self.portrait = None
        if 'muse' in ENABLED:
            from portrait import Portrait
            self.portrait = Portrait(self.wake)
        self.reader_ready=False
        self.camera_ready=False
        self.home_ticket=0
        self.music = None
        if 'music' in ENABLED:
            from music import Music
            self.music = Music(lambda:self.external('music'),levels=volume_control,
                               handoff=Path('/run/x08-music-page') if __name__=='__main__' else None)
        self.home=Home(lambda:self.music.call('music.status',{}) if self.music else None,
                       enabled=ENABLED)
        self.keyboard=Keyboard()
        self.camera=self.muse=None
        self.recent_cameras=None
        self.video=None
        self.last_contact=time.monotonic()

    def start(self):
        self.inbox.start()
        self.updates.start()

    def wake(self):
        with contextlib.suppress(OSError):
            self.wake_write.send(b'x')

    def exit(self,*_):
        self.exiting.set()
        self.wake()

    def close(self):
        self.exit()
        with contextlib.suppress(OSError):
            self.channel.shutdown(socket.SHUT_RDWR)
        for service in (self.muse,self.camera,self.keyboard,self.music,self.home):
            if service:
                with contextlib.suppress(Exception):
                    service.close()
        self.workers.shutdown(wait=False,cancel_futures=True)
        for thread in (self.inbox,self.updates):
            if thread.is_alive():
                thread.join(.45)
        if self.portrait:
            self.portrait.discard()
        self.wake_read.close()
        self.wake_write.close()

    def packet(self, **packet):
        if self.exiting.is_set():
            return
        try:
            raw=json.dumps(packet,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()+b'\n'
            if len(raw)>5*1024*1024:
                if 'id' not in packet:
                    return
                raw=json.dumps(dict(id=packet['id'],error='记录过大，请重新读取')).encode()+b'\n'
            with self.write:
                self.channel.sendall(raw)
        except (OSError,ValueError,TypeError):
            if not self.exiting.is_set():
                self.failure.set()
                self.wake()

    def emit(self, event, value):
        self.packet(event=event,value=value)

    def receive(self):
        try:
            with self.channel.makefile('rb') as source:
                while not self.exiting.is_set():
                    line=source.readline(16386)
                    if not line.endswith(b'\n') or len(line)>16385:
                        break
                    msg=json.loads(line)
                    if msg=={'swap':True}:
                        self.frame.set()
                        self.wake()
                        continue
                    if (not isinstance(msg,dict) or type(msg.get('id')) is not int or msg['id']<1
                            or not isinstance(msg.get('op'),str) or not isinstance(msg.get('args'),dict)):
                        break
                    if not self.capacity.acquire(blocking=False):
                        self.packet(id=msg['id'],error='本机服务繁忙')
                        continue
                    self.workers.submit(self.answer,msg)
        except (OSError,ValueError,RuntimeError,RecursionError):
            pass
        finally:
            if not self.exiting.is_set():
                self.failure.set()
                self.wake()

    def answer(self, msg):
        try:
            op,args=msg['op'],msg['args']
            result=self.dispatch(op,args)
            if op.startswith('muse.') and result and self.page!='muse':
                raise ValueError('已退出会话')
            self.packet(id=msg['id'],value=result)
        except ValueError as exc:
            text=str(exc)
            # Do not forward library exceptions containing input data or paths.
            known=0<len(text)<96 and all(' '<=c<='~' or '\u3000'<=c<='\uffff' or c in '·‑“”' for c in text)
            self.packet(id=msg['id'],error=text if known and '\u4e00'<=text[0]<='\u9fff' else '当前操作未完成')
        except Exception:
            self.packet(id=msg['id'],error='本机服务暂不可用，请稍后重试')
        finally:
            self.capacity.release()

    def navigate(self, page):
        if not isinstance(page,str) or page not in ROUTES:
            raise ValueError('页面不存在')
        with self.navigation:
            if self.handoff.is_set() or self.exiting.is_set() or (self.video and self.video.active.is_set()):
                raise ValueError('请先退出当前应用')
            if self.page=='home' and self.portrait:
                self.portrait.detach()
            self.page=''
            if self.muse and not self.muse.background and not self.muse.leave():
                self.muse=None
            if self.camera:
                self.recent_cameras=self.camera.close()
                self.camera=None
            self.keyboard.call('ime.close',{})
            if page=='muse':
                from conversation import Conversation
                if self.muse and not self.muse.valid():
                    self.muse.close()
                    self.muse=None
                if self.muse:
                    with self.muse.lock:
                        self.muse.background=False
                        self.muse.overlay_ticket=0
                        self.muse.voice=None
                else:
                    self.muse=Conversation(self.emit,self.portrait)
            elif page!='home' and self.portrait:
                self.portrait.discard()
            if page=='camera':
                from camera import Camera
                self.camera=Camera(self.video,self.recent_cameras)
                self.recent_cameras=None
            self.page=page
            self.last_contact=time.monotonic()
            self.wake()

    @contextlib.contextmanager
    def external(self, page):
        with self.navigation:
            if self.handoff.is_set() or self.page!=page or self.exiting.is_set():
                raise ValueError('屏幕正在使用')
            self.released.clear()
            self.handoff.set()
            self.emit('shell.cover',{'covered':True})
            self.wake()
        try:
            if not self.released.wait(2) or self.exiting.is_set():
                raise ValueError('屏幕正在使用')
            yield
        finally:
            self.last_contact=time.monotonic()
            self.handoff.clear()
            self.emit('shell.cover',{'covered':False})
            self.wake()

    def dispatch(self, op, args):
        if op=='shell.ready':
            return dict(page=self.initial if self.initial in ROUTES else 'home', apps=ENABLED)
        if op=='shell.page':
            return self.navigate(args.get('page'))
        if op=='shell.present':
            if args.get('page')=='error':
                self.failure.set()
            elif self.page and args.get('page')==self.page:
                self.last_contact=time.monotonic()
                self.presented.set()
            self.wake()
            return
        if op=='home.portrait':
            if not self.portrait:
                return False
            if (args.keys()!={'show','ticket'} or type(args['show']) is not bool or
                    type(args['ticket']) is not int or not 0<args['ticket']<2**53):
                raise ValueError('桌面形象参数无效')
            with self.navigation:
                if self.page!='home' or args['ticket']<=self.home_ticket:
                    return False
                self.home_ticket=args['ticket']
                self.portrait.detach()
                if not args['show']:
                    return False
                from home import _preferences
                if _preferences().get('desktop')!='muse':
                    return False
                import muse, muse_avatar as av
                from musegadget import config
                owner=config.pairing_owner(config.load_json(config.PAIRING_FILE))
                if not owner or not av.still(config,owner):
                    return False
                self.portrait.phase('idle')
                return self.portrait.attach(config,owner,'voice',self.home_ticket)
        prefix=op.partition('.')[0]
        if (prefix=='ime' and self.page in ('wifi',*ENABLED)) or op=='ime.close':
            return self.keyboard.call(op,args)
        global_control=(self.page=='home' and op=='music.control' and
                        args.get('action') in ('previous','toggle','next'))
        if not self.page or (prefix!=self.page and not global_control):
            raise ValueError('当前页面不能执行此操作')
        service={'muse':self.muse,'music':self.music,'camera':self.camera,
                 'home':self.home,'wifi':self.keyboard}.get(prefix)
        if service is None:
            raise ValueError('应用还未准备好')
        if op in TAKEOVER and not (op=='camera.play' and self.video):
            with self.external(prefix):
                return service.call(op,args)
        if self.music and op in ('muse.record','muse.speak','muse.wake','muse.call'):
            music=self.music.call('music.status',{})
            if music.get('status')=='Playing':
                state=self.music.call('music.control',dict(action='toggle'))
                if state.get('status')=='Playing':
                    raise ValueError('请先暂停音乐')
        return service.call(op,args)

    def warm_local(self, paired):
        # Import local parsers only. Don't open history or enumerate cameras.
        if paired and not self.reader_ready:
            self.reader_ready=True
            with contextlib.suppress(Exception):
                import muse
                from conversation import prepare_reader
                prepare_reader()
        if 'camera' in ENABLED and not self.camera_ready and self.page=='home' and not self.exiting.is_set():
            self.camera_ready=True
            with contextlib.suppress(Exception):
                import camera, miot_local

    def poll(self):
        prior=None
        next_home=next_media=next_timer=notified=0
        last_level=None
        while not self.exiting.wait(.16):
            try:
                page=self.page
                if not page or self.handoff.is_set():
                    continue
                current=time.monotonic()
                if current>=next_timer:
                    from home import timer_value
                    next_timer=current+1
                    deadline=timer_value()
                    if 0<deadline<=time.time() and deadline!=notified:
                        notified=deadline
                        self.emit('home.elapsed',{})
                session=self.muse
                if page=='muse' and session:
                    session.poll()
                # The keys share the master gain with the desktop and the
                # native player. Do not wait for a new media clock, track
                # change or two-second home refresh to notice a key press.
                level=volume_control.status() if page in ('home','music') else None
                changed=level is not None and level!=last_level
                last_level=level
                media=None
                if changed or current>=next_media:
                    media=self.music.poll() if self.music else None
                    next_media=current+(.44 if page in ('home','music') else 2.1)
                    if media and self.page=='music':
                        self.emit('music.status',media)
                if page=='home' and (changed or media or current>=next_home):
                    data=self.home.call('home.status',{})
                    signature={k:v for k,v in data.items() if k!='now'}
                    if self.page=='home' and (signature!=prior or current>=self.timestamps.get('clock',0)):
                        self.emit('home.status',data)
                        self.timestamps['clock']=current+60
                        prior=signature
                    next_home=current+(2 if self.visible.is_set() else .35)
                    if self.visible.is_set() and self.page=='home' and data['paired'] and not data['music'] and data.get('desktop')!='muse':
                        import muse  # Select the device-local SDK state before importing config.
                        from musegadget import config
                        self.portrait.prepare(config)
                        if self.page not in ('home','muse') or self.exiting.is_set():
                            self.portrait.discard()
                    elif self.page=='home' and self.portrait:
                        self.portrait.discard()
                    if self.visible.is_set() and self.page=='home' and not self.exiting.is_set():
                        self.warm_local(data['paired'])
                if self.visible.is_set() and current-self.last_contact>50:
                    self.failure.set()
                    self.wake()
                    return
            except Exception:
                continue


def run():
    os.umask(0o077)
    prepare_x11()
    # The files appear before the boot test grants the unprivileged GPU
    # group access. Starting here too early would silently lose acceleration.
    ready=Path('/run/x08-ge8300/chrome.enabled')
    deadline=time.monotonic()+60
    while not ready.is_file():
        if (Path('/run/x08-gpu-once/status').exists() or time.monotonic()>=deadline or
                Path('/x08/graphics/disabled').exists() or not Path('/dev/dri/renderD128').exists()):
            raise RuntimeError('GPU not ready')
        time.sleep(.12)
    with contextlib.ExitStack() as stack:
        window=Runtime(stack,direct=not (HERE.parent/'use-xwd').exists())
        host=Backend(window.channel)
        stack.callback(host.close)
        signal.signal(signal.SIGTERM,host.exit)
        signal.signal(signal.SIGINT,host.exit)
        display=Display(stack,window,host)
        host.start()
        display.run()
        return 0 if host.exiting.is_set() else 1


if __name__=='__main__':
    try:
        sys.exit(run())
    except Exception as error:
        # Never write RPC arguments, credentials or stack locals to a log.
        print('Twilight stopped',type(error).__name__,file=sys.stderr)
        sys.exit(1)
