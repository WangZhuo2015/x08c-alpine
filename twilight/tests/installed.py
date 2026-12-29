"""Exercise the installed client, local portrait and service routing without using the LCD.

Runs only when explicitly asked to test an already paired device. No real calls, history,
camera, music, sound, network, persistent writes or real input events. No screenshots.
"""
import contextlib
import os
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

sys.path[:0]=['/x08/twilight/service','/x08/apps']
import panel
import supervisor
import window
from Xlib import X
from Xlib.display import Display
from Xlib.ext.xtest import fake_input


def require(ok,why):
    if not ok:
        raise RuntimeError(why)


def irq():
    for line in Path('/proc/interrupts').read_text().splitlines():
        if line.split() and line.split()[-1]=='pvrsrvkm':
            return sum(map(int,line.split()[1:5]))
    raise RuntimeError('missing PVR interrupt')


def graphics():
    found=[]
    for path in Path('/proc').glob('[0-9]*'):
        try:
            if path.stat().st_uid!=window.UID:
                continue
            name=(path/'comm').read_text().strip()
            maps=(path/'maps').read_text()
            if 'libsrv_um' not in maps:
                continue
            if any(os.readlink(f)=='/dev/dri/renderD128' for f in (path/'fd').iterdir()):
                found.append(name)
        except OSError:
            continue
    return sorted(found)


class Local(supervisor.Backend):
    def __init__(self, channel):
        super().__init__(channel)
        self.events=[]
        self.test_call=threading.Event()
        self.music=SimpleNamespace(poll=lambda:None,call=lambda *a:None,close=lambda:None)

    def dispatch(self,op,args):
        self.events.append(op)
        if op=='shell.page':
            require(args.get('page') in ('home','muse'),'page restricted')
        if op in ('shell.ready','shell.page','shell.present','home.status','ime.close','muse.attach','muse.detach'):
            return super().dispatch(op,args)
        if op=='muse.history':
            import muse
            rows=[('assistant' if i%2 else 'user','你好，**山谷**里的第一缕阳光越过树梢。'*(6 if i%2 else 1),str(i))
                  for i in range(12)]
            record=muse.public_record(self.muse.owner,rows)
            with (patch.object(muse,'history_snapshot',return_value=(record,1)),
                  patch.object(muse,'reader_settings',return_value={}),
                  patch.object(muse,'read_page',return_value={}),
                  patch.object(muse,'connected',return_value=True)):
                result=super().dispatch(op,args)
            require(result['avatar']['moving'] and len(result['rows'])==12,'moving local portrait and rows')
            return result
        if op=='muse.call':
            self.test_call.set()
            return None
        if op=='muse.bookmark':
            return None
        raise ValueError('disabled')


def check(stack,soak=False):
    start=time.monotonic()
    runtime=window.Runtime(stack)
    host=Local(runtime.channel)
    stack.callback(host.close)
    screen=panel.Display(stack,runtime,host,headless=True)
    host.start()
    failures=[]

    def exercise():
        def wait(pred,reason,timeout=9):
            end=time.monotonic()+timeout
            while not pred():
                require(time.monotonic()<end and not host.failure.is_set(),reason)
                time.sleep(.01)

        def alpha(x,y):
            return screen.out.front[((1279-x)*800+y)*4+3]

        def tap(x,y):
            fake_input(client,X.MotionNotify,x=x,y=y)
            fake_input(client,X.ButtonPress,1)
            client.flush()
            time.sleep(.075)
            fake_input(client,X.ButtonRelease,1)
            client.flush()

        def scroll(direction):
            # Events stay on the isolated X server. Record completed scanouts,
            # not the number of events generated or submitted to WebKit.
            started=time.monotonic()
            last=screen.frames
            tiles=screen.tiles
            samples=[]
            pressed=False
            due=0
            while True:
                elapsed=time.monotonic()-started
                if elapsed>=1.45:
                    break
                if elapsed<.48 and elapsed>=due:
                    y=round(392+direction*(elapsed/.48-.5)*466)
                    fake_input(client,X.MotionNotify,x=840,y=y)
                    if not pressed:
                        fake_input(client,X.ButtonPress,1)
                        pressed=True
                    client.flush()
                    due=elapsed+.016
                if elapsed>=.48 and pressed:
                    fake_input(client,X.ButtonRelease,1)
                    client.flush()
                    pressed=False
                if last!=screen.frames:
                    samples.append(elapsed)
                    last=screen.frames
                time.sleep(.003)
            require(not pressed and len(samples)>=5 and screen.tiles-tiles>=12,'drag animation')
            spans=sorted((b-a)*1000 for a,b in zip(samples,samples[1:]))
            print('drag',direction,'frames',len(samples),'portrait',screen.tiles-tiles,
                  'first_ms',round(1000*samples[0]),'median_ms',round(spans[len(spans)//2],1),
                  'p95_ms',round(spans[int(.95*(len(spans)-1))],1))

        def endurance():
            # Stay on each side of the 50s frontend watchdog long enough to
            # make several real heartbeats necessary. Exit on memory pressure.
            def memory():
                return int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])//1024
            def hold(page,seconds):
                stamp=time.monotonic()
                prior=host.events.count('shell.present')
                first=screen.frames
                minimum=memory()
                while time.monotonic()-stamp<seconds:
                    minimum=min(minimum,memory())
                    require(host.page==page and not host.failure.is_set() and minimum>100,'watchdog')
                    time.sleep(.25)
                beats=host.events.count('shell.present')-prior
                require(beats>=4,'WebView heartbeat')
                print('sustained',page,seconds,'heartbeats',beats,'updates',screen.frames-first,
                      'available_min_MiB',minimum)

            hold('home',63)
            counts=[]
            for cycle in range(5):
                baseline=screen.tiles
                begin=time.monotonic()
                tap(217,673)
                wait(lambda:host.page=='muse' and screen.tiles>baseline and screen.decoded,'reopen')
                print('reopen',cycle+1,'ms',round(1000*(time.monotonic()-begin)))
                time.sleep(.42)
                if not cycle:
                    before=screen.tiles
                    hold('muse',63)
                    print('sustained tiles',screen.tiles-before)
                    require(screen.tiles-before>=63*12,'portrait stopped')
                scroll(1)
                scroll(-1)
                tap(45,46)
                wait(lambda:host.page=='home' and not screen.decoded and alpha(184,300)==255,'exit')
                time.sleep(2.8)
                require(host.muse is None and not screen.failed and memory()>100,'service shutdown')
                count=len(list(Path('/proc/self/fd').iterdir()))
                counts.append(count)
                print('restored',cycle+1,'fds',count,'available_MiB',memory())
            require(counts[-1]<=counts[0]+3,'descriptor growth')
            require(len(graphics())>=2,'missing GPU process')
            print('PASS 5 reopens, 10 drags, two watchdog intervals')

        def animate(view,phase,expected):
            before=screen.tiles
            then=time.monotonic()
            if phase:
                host.muse._voice(dict(kind='call',phase=phase))
            wait(lambda:screen.decoded and screen.decoded.stage.motion==expected and screen.tiles>before,expected)
            t1=time.monotonic()
            time.sleep(1.2)
            x=184 if view=='chat' else 640
            require(alpha(x,300)==0 and alpha(824-x,300)==255 and alpha(0,0)==255,'aperture')
            count=screen.tiles-before
            require(count>=13,'insufficient frames')
            print(view,expected,'first_ms',round(1000*(t1-then)),'frames',count)

        try:
            wait(host.visible.is_set,'home',17)
            print('cold_ms',round((time.monotonic()-start)*1000))
            with patch.dict(os.environ,XAUTHORITY=str(runtime.auth)):
                client=Display(runtime.display)
            stack.callback(client.close)
            wait(lambda:host.reader_ready,'local warmup')
            print('prefetched',bool(host.portrait.loop and host.portrait.loop.clip))
            time.sleep(.7)
            baseline=irq()
            since=time.monotonic()
            tap(217,673)
            wait(lambda:host.page=='muse' and screen.tiles>0,'open Muse')
            print('open_to_local_animation_ms',round(1000*(time.monotonic()-since)))
            animate('chat',None,'idle')
            tap(170,606)
            wait(lambda:not screen.decoded,'confirmation')
            time.sleep(.36)
            require(not host.test_call.is_set() and alpha(184,300)==255,'unexpected call')
            tap(809,482)
            wait(host.test_call.is_set,'offline call')
            wait(lambda:screen.decoded and screen.decoded.window.pos==(496,156),'voice mode')
            for phase,key in [('connect','connecting'),('listen','waking'),('work','working'),('reply','making_something')]:
                animate('voice',phase,key)
            processes=graphics()
            delta=irq()-baseline
            print('gpu_clients',processes,'interrupt_delta',delta)
            require(processes and delta>0,'no hardware composition')
            host.muse._voice(dict(phase='ended',kind='call'))
            wait(lambda:screen.decoded and screen.decoded.window.pos==(40,158),'restore chat')
            time.sleep(.25)
            tap(45,46)
            wait(lambda:host.page=='home' and not screen.decoded and alpha(184,300)==255,'restore home')
            time.sleep(.4)
            require(host.muse is None and not screen.failed and not host.failure.is_set(),'lifetime')
            print('home restored','frames',screen.frames,'tiles',screen.tiles)
            if soak:
                endurance()
        except Exception as error:
            print('check',type(error).__name__,str(error) if type(error)==RuntimeError else 'error',
                  'ops',host.events[-8:])
            failures.append(True)
        finally:
            host.exit()

    worker=threading.Thread(target=exercise,daemon=True)
    worker.start()
    screen.run()
    worker.join(2)
    require(not failures and not worker.is_alive(),'installed overlay integration')


if __name__=='__main__':
    require(sys.argv[1:] in (['--local'],['--local','--soak']),'use --local to test the paired portrait')
    require(Path('/x08/twilight/bin/twilight').is_file(),'no staged release')
    os.umask(0o077)
    os.unshare(os.CLONE_NEWNET)
    with contextlib.ExitStack() as stack:
        check(stack,soak='--soak' in sys.argv)
