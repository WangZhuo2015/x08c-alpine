"""X08C top keys, screen power and volume. Idle wait uses evdev, no key logging."""
import contextlib
import fcntl
import os
from pathlib import Path
import resource
import select
import signal
import struct
import sys
import time

APP=Path(__file__).resolve().parent
if __name__=='__main__':sys.path.insert(0,str(APP))
import panel_layers
import volume_control
from volume_hud import Indicator

EVENT=struct.Struct('llHHi')
DOWN,UP,POWER,TOUCH=114,115,116,330
SOURCES={'mtk-pmic-keys':{DOWN,POWER},'mt6779-keypad':{UP}}
GRAB=0x40044590
KEYS=0x80404518
FAULT=Path('/run/x08-screen-restore')


def key_inputs(root=Path('/sys/class/input')):
    seen={}
    for node in sorted(root.glob('event[0-9]*')):
        if not node.name[5:].isdigit():continue
        try:
            device=node/'device'
            name=(device/'name').read_text().strip()
            if name not in SOURCES:continue
            mask=panel_layers.input_mask(device,'key')
            available={code for code in SOURCES[name] if mask&(1<<code)}
            if available:seen['/dev/input/'+node.name]=available
        except (OSError,ValueError):continue
    return seen


def held(fd,code):
    state=bytearray(64)
    fcntl.ioctl(fd,KEYS,state)
    return bool(state[code>>3]&(1<<(code&7)))


def pwm_device(root=Path('/sys/class/pwm')):
    for node in sorted(root.glob('pwmchip[0-9]*')):
        if not node.name[7:].isdigit():continue
        try:
            if (node/'device').resolve(strict=True).name!='1100f000.pwm':continue
            if (node/'npwm').read_text().strip()!='1':continue
            if b'mediatek,mt8167-disp-pwm' not in (node/'device/of_node/compatible').read_bytes().split(b'\0'):continue
            return node
        except OSError:pass
    raise OSError('X08C display PWM unavailable')


class Light:
    def __init__(self,chip,record=FAULT):
        self.node=chip/'pwm0'
        self.record=record
        if not self.node.exists():
            try:(chip/'export').write_text('0')
            except OSError:
                if not self.node.exists():raise
        self.period=int((self.node/'period').read_text())
        self.duty=self.node/'duty_cycle'
        self.original=int(self.duty.read_text())
        if ((self.node/'enable').read_text().strip()!='1' or
                (self.node/'polarity').read_text().strip()!='normal' or
                not 100<=self.period<=100000000):
            raise OSError('uninitialized backlight')
        if record.exists():
            period,saved=map(int,record.read_text().split())
            if period!=self.period:raise OSError('backlight period changed')
            self.original=saved
        if not 0<self.original<=self.period:raise OSError('unusable backlight')
        if record.exists():self.restore()

    def checkpoint(self):
        # The recovery value lives in /run for this boot only.
        tmp=self.record.with_suffix('.new')
        tmp.write_text(f'{self.period} {self.original}\n')
        os.replace(tmp,self.record)

    def apply(self,value):
        self.duty.write_text(str(min(self.original,max(0,round(self.original*value)))))

    def restore(self):
        self.apply(1)
        if int(self.duty.read_text())!=self.original:raise OSError('backlight restore failed')
        self.record.unlink(missing_ok=True)


class Screen:
    def __init__(self,light=None):
        self.light=light
        self.fd=None
        self.contact=False
        self.value=self.target=1
        self.deadline=None
        if light is None and FAULT.exists():self.light=Light(pwm_device())

    def claim(self):
        touch=os.open(panel_layers.touch_path(),os.O_RDONLY|os.O_NONBLOCK|os.O_CLOEXEC)
        try:
            if held(touch,TOUCH):raise OSError('touch busy')
            fcntl.ioctl(touch,GRAB,1)
            if held(touch,TOUCH):raise OSError('touch busy')
        except BaseException:
            os.close(touch)
            raise
        self.fd=touch

    def release(self):
        if self.fd is not None:os.close(self.fd)
        self.fd=None
        self.contact=False

    def toggle(self,t):
        if self.target:
            if not self.light:self.light=Light(pwm_device())
            if self.fd is None:self.claim()
            self.light.checkpoint()
        self.before=self.value
        self.target=1-self.target
        self.begin=self.deadline=t

    def event(self,kind,code,value,t):
        if (kind,code)==(0,3):
            self.contact=held(self.fd,TOUCH)
            if not self.target:self.toggle(t)
        elif (kind,code)==(1,TOUCH):
            self.contact=bool(value)
            if self.contact and not self.target:self.toggle(t)
        elif (kind,code)==(0,0) and not self.contact and self.target and self.deadline is None:
            self.release()

    def tick(self,t):
        if self.deadline is None or t<self.deadline:return
        f=min(1,(t-self.begin)/(.19 if self.target else .155))
        self.value=self.before+(self.target-self.before)*f*f*(3-2*f)
        if f<1:
            self.light.apply(self.value)
            self.deadline=t+1/60
        else:
            self.deadline=None
            if self.target:
                self.light.restore()
                if not self.contact:self.release()
            else:self.light.apply(0)

    def close(self):
        try:
            if self.light and (self.value!=1 or self.light.record.exists()):
                self.light.restore()
        finally:self.release()
        self.target=self.value=1
        self.deadline=None


class Controller:
    def __init__(self,screen,hud,volume=volume_control,is_held=held):
        self.screen=screen
        self.hud=hud
        self.volume=volume
        self.is_held=is_held
        self.pending={}
        self.repeat=self.save=None
        self.last=-1
        self.dropped=set()

    def adjust(self,code,t):
        level=self.volume.increase() if code==UP else self.volume.decrease()
        self.save=t+1
        if self.screen.target:
            try:self.hud.show(level,t)
            except (OSError,ValueError):self.hud.hide()
        return level

    def key(self,fd,kind,code,value,t):
        if kind==0 and code==3:
            self.pending.clear()
            self.repeat=None
            self.dropped.add(fd)
        if fd in self.dropped:
            if kind==0 and code==0:self.dropped.remove(fd)
            return
        if kind!=1 or code not in (POWER,UP,DOWN):return
        if value==1 and code not in self.pending:
            self.pending[code]=t
            if code!=POWER:
                self.repeat=(t+.42,fd,code)
                self.adjust(code,t)
        elif value==0 and code in self.pending:
            start=self.pending.pop(code)
            if self.repeat and self.repeat[2]==code:self.repeat=None
            if code==POWER and 0<=t-start<1.6 and t-self.last>.15:
                self.hud.hide()
                self.screen.toggle(t)
                self.last=t

    def tick(self,t):
        if self.repeat and self.repeat[0]<=t:
            _,fd,code=self.repeat
            self.repeat=None
            if t-self.pending[code]<5 and self.is_held(fd,code):
                level=self.adjust(code,t)
                if 0<level<100:self.repeat=(t+.115,fd,code)
        if self.save and t>=self.save:
            self.save=None
            self.volume.save()
        self.screen.tick(t)
        self.hud.tick(t)

    def timeout(self,t):
        times=[i for i in (self.repeat[0] if self.repeat else None,self.save,
                            self.hud.deadline,self.screen.deadline) if i is not None]
        return max(0,min(times)-t) if times else None

    def close(self):
        try:self.screen.close()
        finally:
            self.hud.hide()
            if self.save:self.volume.save()


def dispatch(keys):
    with contextlib.ExitStack() as files:
        sources={files.enter_context(open(p,'rb',buffering=0)).fileno():codes for p,codes in keys.items()}
        screen=Screen()
        controller=Controller(screen,Indicator())
        files.callback(controller.close)
        print('listening',*sorted(set.union(*sources.values())),flush=True)
        while True:
            watch=[*sources]
            if screen.fd is not None:watch.append(screen.fd)
            ready=select.select(watch,[],[],controller.timeout(time.monotonic()))[0]
            for fd in ready:
                data=os.read(fd,EVENT.size*32)
                if not data or len(data)%EVENT.size:raise OSError('evdev read')
                for _,_,kind,code,value in EVENT.iter_unpack(data):
                    t=time.monotonic()
                    if fd in sources:
                        if not kind or code in sources[fd]:controller.key(fd,kind,code,value,t)
                    elif fd==screen.fd:screen.event(kind,code,value,t)
            controller.tick(time.monotonic())


def main():
    if os.getuid()!=0:return 2
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    os.umask(0o077)
    guard=os.open('/run/x08-keys.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:return 0
    def stop(*_):raise SystemExit(0)
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    keys=key_inputs()
    if not keys:
        print('top keys unavailable on this kernel')
        return 0
    retry=0
    while True:
        try:dispatch(keys)
        except (OSError,ValueError) as exc:
            if retry<5:print('input error',type(exc).__name__,getattr(exc,'errno',None),flush=True)
            retry+=1
            time.sleep(min(.25*retry,2))
            keys=key_inputs()
            if not keys:return 1


if __name__=='__main__':sys.exit(main())
