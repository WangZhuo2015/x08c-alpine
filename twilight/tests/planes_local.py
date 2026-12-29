"""Check the installed panel loop on anonymous LCD surfaces with isolated touch.

Only for a paired X08C. No real screen or input, recording, network or personal
messages. The camera, Chrome and Muse call entry points are never launched.
"""
import contextlib
import mmap
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
from installed import Local, panel, require, window


def block_device_io(event, args):
    if event=='open' and isinstance(args[0],(str,bytes)):
        path=os.fsdecode(args[0])
        if path.startswith(('/dev/fb','/dev/input/','/dev/snd/','/run/x08-display','/run/x08-twilight.')):
            raise PermissionError('physical I/O forbidden')


def check(stack):
    import key_service, panel_layers, muse
    import muse_avatar as av
    root=Path(stack.enter_context(tempfile.TemporaryDirectory(dir='/tmp')))
    sleep=root/'screen-off'
    status=root/'heartbeat'
    lock=root/'display'
    stack.enter_context(patch.object(key_service,'FAULT',sleep))
    stack.enter_context(patch.object(panel,'STATE',status))
    touch=panel_layers.touch_path()
    require(touch.startswith('/dev/input/event') and panel_layers.available(),'board layout')
    surfaces=[]
    for name in ('front','back'):
        mem=stack.enter_context(os.fdopen(os.memfd_create(name),'w+b',0))
        mem.truncate(panel.SIZE)
        surfaces.append(mem.fileno())
    fd,rear=surfaces
    back=stack.enter_context(mmap.mmap(rear,panel.SIZE,access=mmap.ACCESS_READ))
    reader,writer=os.pipe()
    stack.callback(os.close,reader)
    stack.callback(os.close,writer)

    def private_open(name,mode,**kwargs):
        if name=='/run/x08-display' and mode=='a+b':
            return lock.open(mode,**kwargs)
        if name=='/dev/fb0' and mode=='r+b':
            return os.fdopen(os.dup(fd),mode,**kwargs)
        if name==touch and mode=='rb':
            return os.fdopen(os.dup(reader),mode,**kwargs)
        raise PermissionError('unexpected panel open')

    stack.enter_context(patch.object(panel,'open',private_open,create=True))
    stack.enter_context(patch.object(av.AvatarPlane,'map_back',
                         staticmethod(lambda:mmap.mmap(rear,panel.SIZE,access=mmap.ACCESS_WRITE))))
    original=av.AvatarPlane.write
    written={}
    def validate(plane,raw):
        original(plane,raw)
        x,y=plane.pos
        for a,b in [(0,0),(287,287),(122,170),(231,97),(144,144),(36,244)]:
            i=(b*288+a)*3
            j=((1279-x-a)*800+y+b)*4
            require(back[j:j+4]==raw[i:i+3][::-1]+b'\xff','rear orientation or channel order')
        written[plane.pos]=1+written.get(plane.pos,0)
    stack.enter_context(patch.object(av.AvatarPlane,'write',validate))

    runtime=window.Runtime(stack)
    host=Local(runtime.channel)
    stack.callback(host.close)
    screen=panel.Display(stack,runtime,host)
    require(screen.touch.mode==3 and host.video and not host.video.active.is_set(),'display path')
    host.start()
    failed=[]

    def exercise():
        def wait(condition,reason,seconds=10):
            end=time.monotonic()+seconds
            while not condition():
                require(time.monotonic()<end and not host.failure.is_set(),reason)
                time.sleep(.02)
        def alpha(x,y):
            return screen.out.front[((1279-x)*800+y)*4+3]
        def tap(x,y):
            require(screen.stream and not screen.dim,'touch closed')
            def send(events):
                os.write(writer,b''.join(panel.EVENT.pack(0,0,k,c,v) for k,c,v in events))
            send([(3,0,y),(3,1,1279-x),(1,330,1),(0,0,0)])
            time.sleep(.08)
            send([(1,330,0),(0,0,0)])
        def restored():
            return back[:]==bytes(panel.SIZE)

        side=(40,158)
        middle=(496,156)
        try:
            wait(lambda:host.visible.is_set() and host.reader_ready and status.exists(),'home',18)
            require(status.read_text().split()[1]=='home' and restored(),'invalid first surface')
            tap(217,673)
            wait(lambda:written.get(side,0)>=15 and alpha(184,300)==0,'chat')
            require(alpha(640,300)==255,'unexpected second opening')
            sleep.touch()
            wait(lambda:screen.dim and not screen.stream and not screen.plane and not screen.owned,'dim')
            require(alpha(184,300)==255 and restored(),'dim did not cover and restore portrait')
            before=written[side]
            time.sleep(.4)
            require(written[side]==before,'hidden animation kept running')
            sleep.unlink()
            wait(lambda:not screen.dim and written[side]>=before+12 and alpha(184,300)==0,'wake')
            print('PASS wake after hidden chat, no updates while dim, same local pairing')
            tap(170,606)
            wait(lambda:screen.plane is None and alpha(184,300)==255,'confirm')
            time.sleep(.48)
            require(restored() and not host.test_call.is_set(),'confirmation overlay')
            tap(809,482)
            wait(host.test_call.is_set,'mock connection')
            wait(lambda:written.get(middle,0)>=10 and alpha(640,300)==0,'central portrait')
            require(alpha(184,300)==255,'side window not closed')
            for phase in ('listen','work','reply'):
                before=written[middle]
                host.muse._voice(dict(kind='call',phase=phase))
                wait(lambda:written[middle]>=before+15,'live action')
            host.muse._voice(dict(kind='call',phase='ended'))
            wait(lambda:alpha(640,300)==255 and alpha(184,300)==0,'back to chat')
            time.sleep(.35)
            tap(45,46)
            wait(lambda:host.page=='home' and not screen.plane and alpha(184,300)==255 and
                 status.read_text().split()[1]=='home','back to clock')
            require(restored() and not screen.failed,'residual portrait')
            print('PASS private evdev to WebKit, real NEON tile writes',written[side],written[middle],
                  'front coverage, BGR, orientation, clean exit')
        except Exception as error:
            failed.append(True)
            print('failed',type(error).__name__,str(error) if type(error)==RuntimeError else 'operation',
                  'ops',host.events[-8:])
        finally:
            host.exit()

    driver=threading.Thread(target=exercise,daemon=True)
    driver.start()
    screen.run()
    driver.join(2)
    require(not failed and not driver.is_alive(),'panel loop')


if __name__=='__main__':
    require(sys.argv[1:]==['--local'],'use --local only on a paired device')
    os.umask(0o077)
    os.unshare(os.CLONE_NEWNET)
    sys.addaudithook(block_device_io)
    with contextlib.ExitStack() as stack:
        check(stack)
