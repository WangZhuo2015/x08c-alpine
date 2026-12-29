"""Board regression. Isolated Chrome and null audio plus native H.264 on covered OVL1."""
import asyncio,contextlib,os,runpy,select,socket,struct,subprocess,sys,tempfile,time
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
clock=time.monotonic


def browser(sock):
    synthetic=runpy.run_path(str(HERE/'apple-control-test.py'))
    runtime=synthetic['test']
    runtime['isolate']()
    def exercise(app,display,run,children,bus):
        from Xlib import X
        from Xlib.ext.xtest import fake_input
        with contextlib.closing(app['player_module']().Player(bus)) as player:
            for i in range(32):
                if i%5==0:
                    fake_input(display,X.MotionNotify,x=400,y=210)
                    fake_input(display,X.ButtonPress,1)
                    fake_input(display,X.ButtonRelease,1)
                    display.flush()
                time.sleep(.25)
                state=player.read()
                if state and state['status']=='Playing' and state['artist']=='Local':break
            else:raise RuntimeError('offline start')
            observations=[]
            original=player.read
            def observe():
                value=original()
                if value:observations.append((clock(),value['pos'],value['status']))
                return value
            player.read=observe
            assert not app['background'](player,sock,None,children)
            active=[v for t,v,s in observations if s=='Playing']
            assert len(active)>=5 and max(active)-min(active)>=4
            if '--baseline' not in sys.argv:assert any(s=='Paused' for _,_,s in observations)
            print('chrome samples',len(observations),'position_s',min(active),max(active),
                  'paused',sum(s=='Paused' for _,_,s in observations),flush=True)
    with tempfile.TemporaryDirectory(prefix='x08-overlap-',dir='/tmp') as run:
        runtime['test'](Path('/x08/apple-runtime'),Path(run),exercise,synthetic['PAGE'],
                        gpu='--gpu' in sys.argv)


def counters():
    lines=Path('/proc/interrupts').read_text().splitlines()
    def count(device):
        fields=next(row.split() for row in lines if row.endswith(device))
        return sum(map(int,fields[1:fields.index('MT_CIRQ')]))
    assert not count('10203000.m4u')
    assert Path('/proc/sys/kernel/tainted').read_text().strip()=='0'
    return count('pvrsrvkm'),count('16000000.codec')


def available():
    for row in Path('/proc/meminfo').read_text().splitlines():
        if row.startswith('MemAvailable:'):return int(row.split()[1])


def packets(filename):
    frames=[]
    with open(HERE/filename,'rb') as f:
        for _ in range(30):
            length,=struct.unpack('<I',f.read(4))
            assert 0<length<1048576
            frame=f.read(length)
            assert len(frame)==length
            frames.append(frame)
        assert f.read()==b''
    return frames


class Source:
    def __init__(self,frames):
        self.frames=frames
        self.i=0

    async def __aenter__(self):
        self.start=None
        return self

    async def __aexit__(self,*args):
        # The decoder is already stopped. Simulate waiting on the gateway close.
        await asyncio.sleep(.70)

    async def recv(self):
        if self.start is None:self.start=clock()
        i=self.i
        self.i+=1
        await asyncio.sleep(max(0,self.start+i/15-clock()))
        return bytes((1 if i%30==0 else 2,))+bytes(7)+round(i*1000/15).to_bytes(8,'big')+self.frames[i%30]


async def playback(lock,seat,baseline):
    import desktop as d,miloco_local as m,miloco_overlay as ov
    frames=[packets('recovery.au'),packets('small.au')]
    items=[('local1',0,'一'),('local2',1,'二')]
    stats=[]
    opens=[]
    contacts=[]
    sent=[]
    free=[]
    front=bytearray(ov.SIZE)
    write=ov.panel.write
    read=ov.read
    def safe_write(n,data):
        if n==0:front[:]=data
        else:write(n,data)
    def draw(tile,x,y):
        assert 0<=x<x+tile.width<=1280 and 656<=y<y+tile.height<=800
        ov.place(front,x,y,tile.width,tile.height,ov.panel.pixels(tile))
    def screen(im):front[:]=ov.panel.pixels(im)
    class Gateway:
        def stream(self,camera):return Source(frames[camera[1]])
    async def listing(*args):return items
    follow=m.follow
    async def observe(gateway,cam,fd,state,notice):
        assert state.layer and not state.layer.failed
        stats.append(state)
        assert len(stats)<=3
        await follow(gateway,cam,fd,state,notice,True)
    show=ov.Overlay.present
    def present(self,visible):
        show(self,visible)
        if self.live and len(opens)<len(stats):
            opens.append(clock())
            print('first frame after tap ms',round(1000*(opens[-1]-contacts[-1]),1),flush=True)

    class Input:
        step=0
        start=0
        def reopen(self):pass
        def wait(self,channel=None):
            if not contacts:
                if '--dwell' in sys.argv:time.sleep(.85)
                contacts.append(clock())
                return 140,261
            if channel:select.select([channel],[],[],.055)
            else:time.sleep(.055)
            free.append(available())
            assert clock()-contacts[0]<32
            if len(opens)!=len(contacts):return
            elapsed=clock()-opens[-1]
            if len(opens)==1 and not baseline:
                actions=[(.45,105,None),(.90,1075,'Playing'),(1.5,859,'Playing'),
                         (2.1,967,'Playing'),(2.9,967,'Paused'),(3.65,105,'Playing')]
                if self.step<len(actions):
                    at,x,want=actions[self.step]
                    if elapsed<at:return
                    if want:
                        assert seat.state[2]==want
                        if self.step==2:assert seat.state[0]=='Test 1'
                        if self.step==3:assert seat.state[0]=='Test 0'
                    self.step+=1
                    sent.append(x)
                    return x,715
            if len(opens)==2 and not baseline:
                steps=[(.4,105),(.85,759),(1.55,1175),(2.35,105)]
                if self.step-6<len(steps):
                    at,x=steps[self.step-6]
                    if elapsed<at:return
                    if self.step in (8,9):
                        assert seat.state[4]==('音量 95%' if self.step==8 else '音量 100%'),seat.state[4]
                    self.step+=1
                    sent.append(x)
                    return x,715
            if len(opens)==1 and elapsed>=4.1:
                contacts.append(clock())
                return 911,715
            if len(opens)==2 and elapsed>=3.4:
                contacts.append(clock())
                return 300,715
            if len(opens)==3 and elapsed>=3.25:return 101,74
    with tempfile.TemporaryDirectory(dir='/tmp') as temp:
        pair=Path(temp)/'pair.json'
        pair.write_text('{}')
        with patch.multiple(m,PAIR=pair,LAST=Path(temp)/'last',listing=listing,follow=observe,
                            Gateway=lambda _:Gateway()),patch.object(d,'display',screen), \
             patch.object(ov.Overlay,'present',present),patch.object(ov,'read',lambda n:bytes(front) if n==0 else read(n)), \
             patch.object(ov.panel,'write',safe_write),patch.object(ov.panel,'tile',draw):
            await m.viewer(lock,Input(),*(() if baseline else (seat,)))
    assert len(stats)==len(opens)==3
    assert all(s.connections==1 and s.pictures>39 and not s.decode_errors and not s.layer.failed
               and not s.layer.pauses and s.layer.starts==1 for s in stats)
    if '--vdec' in sys.argv:
        assert all(s.vdec_frames>=s.pictures and not s.vdec_failed and not s.retries
                   and s.service is stats[0].service for s in stats)
        assert not stats[0].service.alive()
    if not baseline:assert len(sent)==10
    print('camera frames',sum(s.pictures for s in stats),'decode errors',sum(s.decode_errors for s in stats),
          'retries',sum(s.retries for s in stats),'max_queue',max(s.max_queue for s in stats),
          'min_free_kib',min(free),'controls',len(sent),flush=True)
    for s in stats:print(s.summary(),flush=True)
    return sum(s.vdec_frames for s in stats)


def main():
    import desktop as d
    verify='--vdec' in sys.argv
    if verify:
        assert '--gpu' in sys.argv
        import miloco_local as m
        assert m.video_service().enabled
        gpu,codec=counters()
    seat=d.MusicSeat()
    covered=runpy.run_path(str(HERE/'camera-ovl-test.py'))['covered']
    before=available()
    seat.channel,peer=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
    with peer:
        seat.proc=subprocess.Popen([sys.executable,'-Bu',__file__,'--browser',str(peer.fileno()),*sys.argv[1:]],
                                   pass_fds=(peer.fileno(),),stdin=subprocess.DEVNULL)
    try:
        assert seat.receive(32)=='home' and seat.state[2]=='Playing'
        print('free_kib idle',before,'background',available(),flush=True)
        status=d.wifi()
        with patch.object(d,'wifi',return_value=status),covered() as lock:
            os.unshare(os.CLONE_NEWNET)
            decoded=asyncio.run(playback(lock,seat,'--baseline' in sys.argv))
        assert seat.command(b'x')
        if verify:
            new_gpu,new_codec=counters()
            print('PVR IRQ delta',new_gpu-gpu,'VDEC IRQ delta',new_codec-codec,'decoded',decoded)
            assert new_gpu>gpu and new_codec-codec==decoded>0
        print('free_kib after',available(),flush=True)
        print('PASS Chrome background, two H.264 sizes, two lens changes, desktop restored',flush=True)
    finally:seat.finish()


if __name__=='__main__':
    if sys.argv[1:2]==['--browser']:
        with socket.socket(fileno=int(sys.argv[2])) as sock:browser(sock)
    else:main()
