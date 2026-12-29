"""MT8167 OVL1 background and OVL2 application plane. One writer holds the UI lock."""
import os
from functools import lru_cache
from pathlib import Path
from PIL import Image

SYS = Path('/sys/class/graphics')
W,H = 1280,800
MAIN, BACK = 0x7f5d8000,0x7e9a8000


def input_mask(device,capability):
    # evdev prints unpadded native unsigned longs, most significant first.
    bits=0
    for word in (device/'capabilities'/capability).read_text().split():
        bits=(bits<<64)|int(word,16)
    return bits


def touch_path(root=Path('/sys/class/input')):
    """The PMIC and GPIO keypad can register ahead of the FT5x06 on any boot."""
    if not root.exists():
        # Local render tests and the single-input recovery environment.
        return '/dev/input/event0'
    for node in sorted(root.glob('event[0-9]*')):
        if not node.name[5:].isdigit():continue
        try:
            device=node/'device'
            if 'ft5x06' not in (device/'name').read_text().lower():continue
            if (input_mask(device,'abs')>>53)&3==3:return '/dev/input/'+node.name
        except (OSError,ValueError):continue
    raise FileNotFoundError('X08C touch input unavailable')

def verified(index, start, fmt):
    root=SYS/f'fb{index}'
    of=root/'device/of_node'
    return ((root/'name').read_text().strip()=='simple' and
            (root/'virtual_size').read_text().strip()=='800,1280' and
            (root/'stride').read_text().strip()=='3200' and
            (of/'reg').read_bytes()==start.to_bytes(8,'big')+(W*H*4).to_bytes(8,'big') and
            (of/'format').read_bytes()==fmt.encode()+b'\0')

def available():
    try:
        return (not Path('/x08/single-plane').exists() and
                verified(0,MAIN,'a8b8g8r8') and verified(1,BACK,'a8r8g8b8') and
                os.access('/dev/fb1',os.W_OK))
    except OSError:
        return False


@lru_cache(maxsize=1)
def rotate_fn():
    # The same ARM64 tile rotation used for Muse. Load once per application.
    import ctypes as c
    try:
        fn=c.CDLL(str(Path(__file__).resolve().with_name('muse-blit.so'))).muse_rotate_image
    except (OSError,AttributeError):
        return None
    fn.argtypes=(c.c_void_p,c.c_size_t,c.c_char_p,c.c_size_t,c.c_int,c.c_int,c.c_int)
    fn.restype=c.c_int
    def rotate(im):
        src=im.tobytes('raw','RGBA')
        out=bytearray(len(src))
        addr=c.addressof(c.c_char.from_buffer(out))
        if not fn(addr,len(out),src,len(src),im.width,im.height,im.mode=='RGB'):
            return out
        return None
    return rotate


def pixels(im, channel='RGBA'):
    if (channel=='RGBA' and im.mode in ('RGB','RGBA') and
            0<im.width<=W and 0<im.height<=H and im.width*im.height>=16384):
        rotate=rotate_fn()
        if rotate:
            data=rotate(im)
            if data is not None:return data
    return im.transpose(Image.Transpose.ROTATE_90).convert('RGBA').tobytes('raw',channel)


def write(index, data, start=0):
    if start<0 or not data or start+len(data)>W*H*4:
        raise ValueError('invalid frame range')
    with open('/dev/fb'+str(index),'r+b',buffering=0) as fb:
        if os.pwrite(fb.fileno(),data,start)!=len(data):
            raise OSError('short panel write')


def tile(im,x,y):
    if x<0 or y<0 or x+im.width>W or y+im.height>H:raise ValueError('tile outside screen')
    data=memoryview(pixels(im))
    pitch=im.height*4
    with open('/dev/fb0','r+b',buffering=0) as fb:
        for row in range(im.width):
            line=data[row*pitch:(row+1)*pitch]
            offset=((W-x-im.width+row)*H+y)*4
            if os.pwrite(fb.fileno(),line,offset)!=len(line):
                raise OSError('short tile write')


class Panel:
    def __init__(self):
        self.enabled=available()
        self.bg=None
        self.previous=None
        self.wall=None
        self.home=None

    def present(self,desk,ts,force=False):
        # Only the bottom-right tile changes every second during a timed task.
        key=desk.frame_key(ts)
        overlay=(self.enabled and desk.page=='home' and not desk.simple)
        # A previous display owner may have left video in the background.
        if overlay and (force or self.bg!=desk.night):
            import desktop
            try:
                if self.wall is None or self.bg!=desk.night:
                    self.wall=pixels(desktop.wallpaper(desk.night),'BGRA')
                write(1,self.wall)
                self.bg=desk.night
            except OSError:
                self.enabled=overlay=False
            force=True
        old=self.previous
        if (not force and old and key[:10]==old[:10] and key[11:-1]==old[11:-1]
                and bool(key[-1])==bool(old[-1]) and desk.page=='home' and not desk.simple):
            if key[10]!=old[10]:
                tile(desk.timer_tile(ts).crop((98,22,267,118)),1046,630)
            if key[-1]!=old[-1]:
                import desktop
                card,last=key[-1],old[-1]
                if card[-1] and last[-1] and card[:-1]==last[:-1]:
                    x,y=desktop.MUSIC_BODY
                    dx,dy=desktop.MUSIC_METER
                    tile(desktop.music_meter(card[-1]),x+dx,y+dy)
                else:
                    tile(desktop.music_body(card),*desktop.MUSIC_BODY)
        else:
            # Restore both planes after an app, even when the clock is unchanged.
            # Only cache a plain desktop. Never retain music or timer metadata.
            plain=desk.page=='home' and not desk.simple and not key[-1] and not desk.deadline
            if plain and self.home and self.home[:2]==(key,overlay):
                buf=self.home[2]
            else:
                buf=pixels(desk.draw(ts,overlay))
                if plain:self.home=(key,overlay,buf)
            write(0,buf)
        self.previous=key
