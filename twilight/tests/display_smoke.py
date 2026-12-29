"""Full Tauri + display loop on a private X11 display, never a physical input or panel."""
import contextlib
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest.mock import patch
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'service'),'/x08/apps']
import supervisor
import panel
from types import SimpleNamespace
from window import Runtime,CLIENTS
from Xlib.display import Display as XDisplay
from Xlib import X
from Xlib.ext.xtest import fake_input

ROWS=[{'key':str(i),'role':'assistant' if i%2 else 'user','speak':bool(i%2),
       'text':('晨光\n山谷里的第一缕阳光越过树梢。'*7 if i%2 else '描述一下山里的清晨。')}
      for i in range(12)]


class Isolated(supervisor.Backend):
    def __init__(self,channel):
        super().__init__(channel)
        self.pages=[]
        self.states=[]
        self.video=SimpleNamespace(active=threading.Event(),visible=threading.Event())
        self.leave=threading.Event()
        self.views=[]

    def poll(self):
        return

    def navigate(self,page):
        if page not in supervisor.ROUTES:
            raise ValueError('route')
        self.page=page
        self.wake()

    def dispatch(self,op,args):
        self.states.append(op)
        if op in ('shell.ready','shell.present','shell.page'):
            if op=='shell.present':
                self.pages.append(args.get('page'))
            return super().dispatch(op,args)
        if op=='home.status':
            return dict(now=int(time.time()*1000),night=False,twelve=False,paired=True,camera=False,
                        wifi=True,direct=True,volume=25,music=None)
        if op=='muse.history':
            return dict(paired=True,online=True,rows=ROWS,size=31,revision='test',avatar={'present':True})
        if op=='muse.attach':
            return True
        if op=='music.status':
            return dict(active=False,available=True,status='Stopped')
        if op=='camera.list':
            return dict(bound=True,hardware=True,hardwareAvailable=True,direct=True,pinned=None,
                        cameras=[dict(id=str(k),name=name,online=k!=2) for k,name in enumerate(('花园','走廊','书房'))])
        if op=='camera.play':
            self.video.active.set()
            self.video.visible.set()
            self.emit('camera.preview',dict(id='test',name='花园',index=0,count=2,
                            phase='live',hardware=True,codec='h264'))
            self.wake()
            self.leave.wait(9)
            self.video.visible.clear()
            self.video.active.clear()
            self.emit('camera.preview',dict(phase='closed'))
            self.wake()
            return dict(page='list')
        if op=='camera.action' and args.get('action')=='list':
            self.leave.set()
            return True
        if op=='camera.view':
            self.views.append(args)
            return True
        if op=='wifi.list':
            return dict(connected='',networks=[])
        if op in ('muse.detach','muse.bookmark','ime.close','music.cancel','camera.cancel'):
            return
        raise ValueError('测试环境禁止接入设备服务')


def run(stack, folder, library):
    t=time.monotonic()
    runtime=Runtime(stack,folder,direct='xwd' not in sys.argv)
    host=Isolated(runtime.channel)
    stack.callback(host.close)
    screen=panel.Display(stack,runtime,host,headless=True,library=library)
    host.start()
    errors=[]
    def check():
        def wait(test,label):
            end=time.monotonic()+12
            while not test():
                if time.monotonic()>end or host.failure.is_set():
                    raise RuntimeError(label)
                time.sleep(.01)
        try:
            wait(host.visible.is_set,'first frame')
            print('cold',round(time.monotonic()-t,3),'frames',screen.frames,flush=True)
            with patch.dict(os.environ, XAUTHORITY=str(runtime.auth)):
                client=XDisplay(runtime.display)
            stack.callback(client.close)
            touch=panel.Touch(3)
            def sample(raw):
                op,x,y=raw
                if op!='release':
                    fake_input(client,X.MotionNotify,x=x,y=y)
                if op!='move':
                    fake_input(client,X.ButtonPress if op=='press' else X.ButtonRelease,1)
                client.flush()

            def point(x,y,down):
                touch.event(3,0,y)
                touch.event(3,1,1279-x)
                touch.event(1,330,int(down))
                sample(touch.event(0,0,0))

            def tap(x,y):
                point(x,y,True)
                time.sleep(.07)
                point(x,y,False)

            def shot(name):
                im=Image.frombytes('RGBA',(800,1280),bytes(screen.out.front))
                im=im.transpose(Image.Transpose.ROTATE_270).convert('RGB')
                if len(set(im.tobytes()[::199]))<20:
                    raise RuntimeError('empty panel')
                if 'save' in sys.argv:
                    im.save(Path.cwd()/('window-'+name+'.png'),compress_level=3)
                return im

            def route(page,x,y):
                old=len(host.pages)
                then=time.monotonic()
                tap(x,y)
                wait(lambda:page in host.pages[old:],page)
                print('open',page,round((time.monotonic()-then)*1000),'ms',flush=True)
                time.sleep(.62)

            time.sleep(.64)
            shot('screen-home')
            route('muse',217,673)
            shot('screen-muse')
            for direction in (1,-1,1,-1):
                now=before=time.monotonic()
                count=screen.frames
                measure=[]
                due=0
                pressed=True
                while now-before<1.42:
                    dt=now-before
                    if dt<.48 and dt>=due:
                        point(804,round(395+direction*(dt/.48-.5)*470),True)
                        due+=.017
                    if dt>=.48 and pressed:
                        point(804,395,False)
                        pressed=False
                    if screen.frames!=count:
                        measure.append(round(dt*1000))
                        count=screen.frames
                    time.sleep(.003)
                    now=time.monotonic()
                print('touch',direction,len(measure),measure,flush=True)
            route('home',48,44)
            route('camera',625,688)
            shot('screen-camera')
            tap(503,333)
            wait(host.video.active.is_set,'camera mount')
            time.sleep(.68)
            shot('screen-preview')
            hole=(640*800+400)*4
            if screen.out.front[hole+3] or screen.out.front[3]!=255:
                raise RuntimeError('video aperture')
            tap(360,750)
            wait(lambda:host.views and host.views[-1]['zoom']==2,'double size')
            for x in range(650,891,20):
                point(x,421,True)
                time.sleep(.021)
            point(890,421,False)
            wait(lambda:host.views[-1]['x']<600,'drag')
            tap(1164,42)
            wait(host.leave.is_set,'preview exit')
            wait(lambda:host.states.count('camera.list')>=2,'list reload')
            time.sleep(.46)
            if screen.out.front[hole+3]!=255:
                raise RuntimeError('video not covered')
            print('Tauri lens controls, drag and rear plane masking OK')
            host.emit('shell.open',{'page':'home'})
            wait(lambda:host.page=='home','camera back')
            time.sleep(.65)
            route('music',1035,694)
            shot('screen-music')
            host.emit('shell.open',{'page':'wifi'})
            wait(lambda:host.page=='wifi','wifi')
            time.sleep(.7)
            shot('screen-wifi')
            for op in ('camera.list','music.status','muse.history','wifi.list'):
                if op not in host.states:
                    raise RuntimeError(op)
            print('frames',screen.frames,'states',len(host.states),'OK')
        except Exception as exc:
            print('failed',type(exc).__name__,str(exc)[:64],host.pages[-5:],host.states[-6:],flush=True)
            errors.append(True)
        finally:
            host.leave.set()
            host.exit()

    worker=threading.Thread(target=check,daemon=True)
    worker.start()
    screen.run()
    worker.join(2)
    if errors or worker.is_alive():
        raise RuntimeError('device integration')


if __name__=='__main__':
    with contextlib.ExitStack() as stack:
        folder=ROOT/'bin'
        if not folder.exists():
            folder=Path(stack.enter_context(tempfile.TemporaryDirectory(dir='/x08',prefix='client-')))
            folder.chmod(0o711)
            for name in (*CLIENTS,'twilight','xgles.so','twiglx.so','gpu-policy'):
                os.link(ROOT/name,folder/name)
            (folder/'gpu-policy').chmod(0o755)
        run(stack,folder,ROOT/'scan.so' if (ROOT/'scan.so').exists() else ROOT/'bin/scan.so')
