"""Optional X08C check. Use the paired, cached clips in anonymous memory only."""
import mmap
from pathlib import Path
import sys
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'service'),'/x08/apps']


def run():
    import muse
    from musegadget import config
    import muse_avatar as av
    import portrait
    from panel import SIZE, Scan
    owner=config.pairing_owner(config.load_json(config.PAIRING_FILE))
    display=portrait.Portrait(lambda:None)
    if not portrait.status(config,owner)['moving']:
        raise RuntimeError('no active animation')
    src=bytearray(b'\xff'*SIZE)
    front=bytearray(SIZE)
    lib=ROOT/'bin/scan.so'
    screen=Scan(front,src,0,1,lib if lib.exists() else ROOT/'scan.so')
    if '--warm' in sys.argv:
        display.prepare(config)
        time.sleep(1.4)
    for view,states in [('chat',['idle']),('voice',['connect','listen','thinking','reply'])]:
        if not display.attach(config,owner,view):
            raise RuntimeError('not attached')
        warm=display.claim()
        try:
            decoded=portrait.Decoder(display.state()[0],warm)
            if warm:
                print('prefetched',bool(decoded.stage.clip))
        finally:
            if warm:
                warm.clear()
        x,y=decoded.window.pos
        center=((1279-x-144)*800+y+144)*4
        try:
            with patch.object(av.AvatarPlane,'map_back',staticmethod(lambda:mmap.mmap(-1,SIZE))):
                plane=av.AvatarPlane(decoded.stage.mask,decoded.window.pos)
            try:
                plane.write(decoded.raw)
                screen.draw(True,decoded)
                assert front[center+3]==0 and front[3]==255
                for state in states:
                    display.phase(state)
                    motion=display.state()[1]
                    start=time.monotonic()
                    first=previous=None
                    changed=frames=0
                    while time.monotonic()-start<1.6:
                        now=time.monotonic()
                        if decoded.next_frame(now,motion):
                            plane.write(decoded.raw)
                            first=first or now
                            frames+=1
                            if previous and previous!=decoded.raw:
                                changed+=1
                            previous=decoded.raw
                        time.sleep(.003)
                    if not first or frames<9 or not changed or not any(plane.back[center:center+4]):
                        raise RuntimeError('no moving frames')
                    print(view,motion,'first_ms',round(1000*(first-start)),'frames',frames,'changes',changed)
            finally:
                plane.close()
        finally:
            decoded.close()
            display.detach()
        screen.draw(True)
        assert front[center+3]==255


if __name__=='__main__':
    if sys.argv[1:] not in (['--local'],['--local','--warm']):
        raise SystemExit('Pass --local on the paired X08C to test cached motions')
    try:
        run()
    except Exception as exc:
        raise SystemExit('Motion test failed: '+type(exc).__name__)
