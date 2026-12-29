"""Transient level indicator on X08C OVL2. Restore only pixels we still own."""
import mmap
import os
from functools import lru_cache
from PIL import Image,ImageChops,ImageDraw,ImageFont
import panel_layers as panel

W,H=344,90
X,Y=(1280-W)//2,5
STRIDE=800*4
LINES=tuple((1280-X-W+i)*STRIDE+Y*4 for i in range(W))
DIM=H*4
INK='#101934f7'
TINT='#8ee6d7'


@lru_cache(maxsize=1)
def face():
    try:return ImageFont.truetype('/usr/share/fonts/opensans/OpenSans-SemiBold.ttf',46,layout_engine=ImageFont.Layout.BASIC)
    except OSError:return ImageFont.load_default(size=46)


@lru_cache(maxsize=1)
def _frame():
    im=Image.new('RGBA',(2*W,144))
    d=ImageDraw.Draw(im)
    d.rounded_rectangle((2,1,2*W-3,142),70,fill=INK,outline='#7184a3bc',width=2)
    return im.resize((W,72),Image.Resampling.LANCZOS)


@lru_cache(maxsize=4)
def _speaker(waves):
    # All three inset tiles include enough flat ink for the Lanczos kernel.
    im=Image.new('RGBA',(96,92),INK)
    d=ImageDraw.Draw(im)
    d.polygon([(11,34),(24,34),(45,16),(45,76),(24,58),(11,58)],'#fffaf4')
    if waves:
        for r in (25,39,53)[:waves]:
            d.arc((33-r,46-r,33+r,46+r),320,40,TINT,width=5)
    else:
        d.line((59,34,83,58),'#ffbd93',5)
        d.line((59,58,83,34),'#ffbd93',5)
    return im.resize((48,46),Image.Resampling.LANCZOS)


@lru_cache(maxsize=4)
def _track(width):
    bar=Image.new('RGBA',(392,32),INK)
    d=ImageDraw.Draw(bar)
    d.rounded_rectangle((8,8,384,24),8,fill='#445675')
    if width:d.rounded_rectangle((8,8,8+width,24),8,fill=TINT)
    return bar.resize((196,16),Image.Resampling.LANCZOS)


def _progress(level):
    width=round(376*level/100)
    if width<32 or width>344:return _track(width)
    # Only the moving cap varies. Keep both half-pixel phases and use an
    # exact tile near either end where the rounded caps can overlap.
    bar=_track(0).copy()
    end=4+width//2
    bar.paste(_track(376).crop((0,0,end-8,16)))
    bar.paste(_track(188+(width&1)).crop((90,0,106,16)),(end-8,0))
    return bar


@lru_cache(maxsize=10)
def _digit(ch):
    font=face()
    mask=Image.new('L',(round(font.getlength(ch)),80))
    ImageDraw.Draw(mask).text((0,40),ch,anchor='lm',fill=255,font=font)
    return mask


@lru_cache(maxsize=8)
def _number(level):
    digits=[_digit(ch) for ch in str(level)]
    mask=Image.new('L',(122,80))
    x=60-(sum(d.width for d in digits)+1)//2
    for digit in digits:
        mask.paste(digit,(x,0))
        x+=digit.width
    return mask.resize((61,40),Image.Resampling.LANCZOS)


@lru_cache(maxsize=2)
def pill(level):
    im=_frame().copy()
    im.paste(_speaker((level>0)+(level>35)+(level>70)),(19,13))
    im.paste(_progress(level),(72,28))
    im.paste('#fffaf4',(268,15,329,55),_number(level))
    return im


@lru_cache(maxsize=1)
def _opaque(level):
    im=Image.new('RGBA',(W,H))
    im.paste(pill(level),(0,15))
    rotated=im.transpose(Image.Transpose.ROTATE_90)
    rotated.info['volume_level']=level
    return rotated


def badge(level,opacity):
    level=max(0,min(100,round(level)))
    if opacity>=1:return _opaque(level)
    im=Image.new('RGBA',(W,H))
    im.paste(pill(level),(0,round(15*opacity)))
    im.putalpha(Image.blend(Image.new('L',im.size),im.getchannel('A'),opacity))
    return im.transpose(Image.Transpose.ROTATE_90)


def recover(now,painted,under):
    # Live video, the clock and music metadata may advance under the badge.
    # Old screen data is never written back over changed foreground pixels.
    if painted is None or now==painted:return now if painted is None else under
    diff=ImageChops.difference(now,painted).split()
    mask=ImageChops.lighter(ImageChops.lighter(*diff[:2]),ImageChops.lighter(*diff[2:]))
    return Image.composite(now,under,mask.point([0]+[255]*255))


def _changes(a,b):
    """Dirty tiles in panel coordinates between two fully visible levels."""
    yield (30,W-329,70,W-268)
    low,high=sorted((a,b))
    # Allow for the rounded fill cap and filter footprint.
    start=max(72,76+188*low//100-14)
    end=min(268,76+188*high//100+8)
    yield (43,W-end,59,W-start)
    if any(low<=v<high for v in (0,35,70)):
        yield (28,W-67,74,W-19)


class Surface:
    def __init__(self,screen=None):
        self.live=screen is None
        if self.live:
            if not panel.verified(0,panel.MAIN,'a8b8g8r8'):
                raise OSError('not X08C application plane')
            with open('/dev/fb0','r+b',buffering=0) as out:
                screen=mmap.mmap(out.fileno(),1280*800*4,access=mmap.ACCESS_WRITE)
        self.mem=screen
        self.layer=self.under=self.prev=self.overlay=None

    def _restore_row(self,i,old,base):
        # A partial repaint raced with close(). Keep the new pixels, but
        # still restore unchanged badge pixels on this same scan line.
        for k in range(0,DIM,4):
            pixel=old[k:k+4]
            prior=base[k:k+4]
            if prior!=pixel and self.mem[i+k:i+k+4]==pixel:
                self.mem[i+k:i+k+4]=prior

    def draw(self,overlay):
        raw=b''.join(self.mem[i:i+DIM] for i in LINES)
        rows=range(W)
        if raw==self.prev:
            if overlay is not None and overlay is self.overlay:return
            under=self.under
        else:
            now=Image.frombytes('RGBA',(H,W),raw)
            under=recover(now,self.layer,self.under)
        if (under is self.under and overlay is not None and self.overlay is not None
                and 'volume_level' in overlay.info and 'volume_level' in self.overlay.info):
            layer=self.layer.copy()
            rows=[]
            for box in _changes(self.overlay.info['volume_level'],overlay.info['volume_level']):
                layer.paste(Image.alpha_composite(under.crop(box),overlay.crop(box)),box)
                rows.extend(range(box[1],box[3]))
        else:
            layer=Image.alpha_composite(under,overlay) if overlay is not None else under
        target=layer.tobytes()
        lost=[]
        for n in rows:
            i=LINES[n]
            k=n*DIM
            old=raw[k:k+DIM]
            new=target[k:k+DIM]
            if old==new:continue
            if self.mem[i:i+DIM]==old:self.mem[i:i+DIM]=new
            elif overlay is None:self._restore_row(i,old,new)
            else:lost.append(n)
        if lost:
            # A writer replaced a scan line between observation and commit.
            # Keep our prior ownership history for untouched parts of that line.
            old_layer=self.prev or raw
            old_base=self.under.tobytes() if self.under else raw
            b=bytearray(under.tobytes())
            p=bytearray(target)
            for n in lost:
                k=n*DIM
                p[k:k+DIM]=old_layer[k:k+DIM]
                b[k:k+DIM]=old_base[k:k+DIM]
            target=bytes(p)
            layer=Image.frombytes('RGBA',(H,W),target)
            under=Image.frombytes('RGBA',(H,W),bytes(b))
        self.prev,self.layer,self.under=target,layer,under
        self.overlay=None if lost else overlay

    def close(self):
        try:
            if self.layer is not None:self.draw(None)
        finally:
            if self.live:self.mem.close()
            self.layer=self.under=self.mem=self.prev=self.overlay=None


class Indicator:
    def __init__(self,make=Surface):
        self.make=make
        self.surface=None
        self.deadline=None

    def show(self,level,t):
        if self.surface is None:
            self.surface=self.make()
            self.begin=t
            self.current=level
        self.old=self.current
        self.level=level
        self.changed=self.deadline=t
        self.until=t+1.25

    def tick(self,t):
        if self.surface is None or t<self.deadline:return
        if t>=self.until:
            self.hide()
            return
        v=min(1,max(0,(t-self.changed)/.095))
        self.current=self.level+(self.old-self.level)*(1-v)**3
        enter=min(1,max(0,(t-self.begin+.025)/.16))
        leave=min(1,(self.until-t)/.18)
        alpha=(1-(1-enter)**3)*(leave*leave*(3-2*leave))
        self.surface.draw(badge(self.current,alpha))
        active=v<1 or enter<1 or leave<1
        self.deadline=t+1/30 if active else min(t+.11,self.until-.17)

    def hide(self):
        surface,self.surface=self.surface,None
        self.deadline=None
        if surface:surface.close()
