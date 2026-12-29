"""Twilight. Local framebuffer desktop for the 1280 × 800 X08C."""
import fcntl
import functools
import json
import math
import os
from pathlib import Path
import select
import socket
import struct
import subprocess
import sys
import time
import volume_control as volume
import twilight_ui as theme
from PIL import Image, ImageDraw, ImageFont, ImageColor

ROOT=Path('/x08')
BASE=Path(__file__).parent
DISPLAY=Path('/run/x08-display')
WATCH=Path('/run/x08-watch')
SW,SH=1280,800
PEACH,MINT,PALE=theme.PEACH,theme.MINT,theme.MUTED
WHITE,INK,DARK=theme.FG,theme.INK,theme.SURFACE
BG,RAISED,DIVIDER=theme.BG,theme.RAISED,theme.DIVIDER
ICE,ROSE=theme.ICE,theme.ROSE

IS_MAC=sys.platform=='darwin'
SEAT=struct.Struct('llHHi')
os.environ['TZ']='CST-8'
time.tzset()

@functools.lru_cache(maxsize=28)
def face(size,weight='cn'):
    if IS_MAC:
        path='/System/Library/Fonts/'+{'cn':'STHeiti Light.ttc','b':'STHeiti Medium.ttc',
              'clock':'Avenir Next.ttc','num':'Supplemental/Arial.ttf'}[weight]
    elif weight in ('clock','num'):
        path='/usr/share/fonts/opensans/OpenSans-'+('Light' if weight=='clock' else 'SemiBold')+'.ttf'
    else:path='/usr/share/fonts/wqy-zenhei/wqy-zenhei.ttc'
    # The default Avenir Next face is bold. Match the much lighter device dial.
    return ImageFont.truetype(path,size,index=7 if IS_MAC and weight=='clock' else 0,
                              layout_engine=ImageFont.Layout.BASIC)

def label(d,x,y,text,size,color=WHITE,weight='cn',anchor='lm'):
    d.text((x,y),str(text),fill=color,font=face(size,weight),anchor=anchor,
           stroke_width=1 if weight=='b' and size>=32 and not IS_MAC else 0,stroke_fill=color)


@functools.lru_cache(maxsize=72)
def _caption(text,size,weight,anchor):
    # Cache only small monochrome controls, never music, messages or captures.
    stroke=1 if weight=='b' and size>=32 and not IS_MAC else 0
    # All controls use centered-height anchors and fixed, short captions.
    # Allow one em of padding, then trim pixels. Asking FreeType to measure
    # first would lay out every label twice on the initial settings press.
    width=size*(len(text)+2)
    x={'l':size,'r':width-size,'m':width//2}[anchor[0]]
    mask=Image.new('L',(width,size*2))
    ImageDraw.Draw(mask).text((x,size),text,fill=255,font=face(size,weight),anchor=anchor,
                              stroke_width=stroke,stroke_fill=255)
    box=mask.getbbox()
    if box is None:return mask,-x,-size
    return mask.crop(box),box[0]-x,box[1]-size


def control_label(d,x,y,text,size,color=WHITE,weight='cn',anchor='lm'):
    mask,dx,dy=_caption(text,size,weight,anchor)
    d.bitmap((x+dx,y+dy),mask,color)


def panel(d,rect,fill=DARK,r=24,edge='#394460'):
    x,y,X,Y=rect
    if edge or not r or X-x<r*2 or Y-y<r*2 or fill is None:
        d.rounded_rectangle(rect,radius=r,fill=fill,outline=edge,width=1)
        return
    # Blend only cached corner masks. No full-card supersampling.
    d.rectangle((x+r,y,X-r,Y),fill)
    d.rectangle((x,y+r,x+r-1,Y-r),fill)
    d.rectangle((X-r+1,y+r,X,Y-r),fill)
    for mask,(left,top) in zip(_corners(r),((x,y),(X-r+1,y),(x,Y-r+1),(X-r+1,Y-r+1))):
        d.bitmap((left,top),mask,fill)


@functools.lru_cache(maxsize=16)
def _corners(radius):
    circle=_disc(radius)
    return tuple(circle.crop((x,y,x+radius,y+radius))
                 for y in (0,radius) for x in (0,radius))


def mid(d,rect,caption,size=27,accent=False,color=None):
    x,y,X,Y=rect
    panel(d,rect,MINT if accent else RAISED,24,None)
    control_label(d,(x+X)//2,(y+Y)//2,caption,size,color or (INK if accent else WHITE),'b' if accent else 'cn','mm')

@functools.lru_cache(maxsize=64)
def pict(k,tint,size):
    im=Image.new('RGBA',(192,192));d=ImageDraw.Draw(im)
    def line(*pts,n=3):
        p=[v*3 for v in pts]
        d.line(p,fill=tint,width=n*3,joint='curve')
        for i in (0,len(p)-2):
            a,b=p[i:i+2];q=n*1.4;d.ellipse((a-q,b-q,a+q,b+q),fill=tint)
    def ring(x,y,r,n=3):
        d.ellipse(((x-r)*3,(y-r)*3,(x+r)*3,(y+r)*3),outline=tint,width=n*3)
    if k=='horizon':
        d.arc((41,37,151,147),180,360,fill=tint,width=11)
        line(5,34,59,34,n=4)
        line(14,44,50,44,n=4)
        line(25,54,39,54,n=4)
    if k=='clock':
        ring(32,32,26,4);line(32,17,32,33,43,39,n=4)
    if k=='expand':
        for a in (-1,1):
            for b in (-1,1):
                line(32+a*10,32+b*23,32+a*23,32+b*23,32+a*23,32+b*10,n=4)
    if k=='speaker':
        line(8,24,18,24,31,13,31,51,18,40,8,40,8,24,n=4)
        for r in (14,24):
            d.arc(((31-r)*3,(32-r)*3,(31+r)*3,(32+r)*3),317,403,fill=tint,width=12)
    if k=='notice':
        ring(32,32,26,4);line(32,18,32,34,n=5);ring(32,45,3,4)
    if k=='done':
        ring(32,32,26,4);line(19,32,28,41,45,23,n=4)
    if k=='next':line(24,12,45,32,24,52,n=5)
    if k=='wave':
        for i,h in enumerate((8,25,42,21,10)):line(8+12*i,32-h/2,8+12*i,32+h/2,n=6)
    if k=='chat':
        d.rounded_rectangle((18,23,174,147),radius=52,outline=tint,width=11)
        d.rectangle((41,132,86,148),fill=(0,0,0,0))
        line(15,45,12,56,29,47,n=4)
        for i,h in enumerate((7,22,15,6)):line(18+9*i,28-h/2,18+9*i,28+h/2,n=4)

    if k=='camera':
        d.rounded_rectangle((20,46,125,150),radius=24,outline=tint,width=11)
        line(42,26,56,18,56,46,42,38,n=4);ring(24,32,7)
    if k=='music':
        line(25,46,25,18,49,12,49,42,n=4);line(25,25,49,19,n=4)
        for x,y in [(17,47),(41,43)]:d.ellipse(((x-9)*3,(y-6)*3,(x+9)*3,(y+7)*3),fill=tint)
    if k=='timer':
        ring(32,36,21,4);line(26,6,38,6,n=4);line(32,6,32,13,n=3)
        line(47,20,52,15,n=4);line(32,36,41,26,n=4);ring(32,36,2,3)
    if k=='wifi':
        for r in (13,24,35):d.arc(((32-r)*3,(48-r)*3,(32+r)*3,(48+r)*3),218,322,fill=tint,width=13)
        ring(32,48,4,5)
    if k=='night':
        d.ellipse((26,22,168,168),fill=tint)
        d.ellipse((71,-10,195,120),fill=(0,0,0,0))
        line(47,10,47,24,n=3);line(40,17,54,17)
    if k=='sun':
        ring(32,32,13,4)
        for i in range(8):
            a=i*math.pi/4;x,y=math.sin(a),math.cos(a);line(32+x*20,32+y*20,32+x*27,32+y*27,n=4)
    if k=='gear':
        ring(32,32,10,4)
        pts=[]
        for i in range(8):
            for shift,r in ((-.5,22),(-.28,22),(-.16,27),(.16,27),(.28,22)):
                a=math.pi*(i+shift)/4
                pts.extend((32+r*math.cos(a),32+r*math.sin(a)))
        line(*pts,*pts[:2],n=4)

    if k=='focus':
        for z in range(3):
            for sign in (-1,1):
                x=32+math.sin(math.pi*z/3)*sign*13;y=32+math.cos(math.pi*z/3)*sign*13
                ring(x,y,11,2)
    if k=='back':line(40,12,19,32,40,52,n=5)
    return im.resize((size,size),Image.Resampling.LANCZOS)

def icon(im,k,tint,x,y,size):
    asset=pict(k,tint,size)
    at=x-size//2,y-size//2
    if im.mode=='RGBA':im.alpha_composite(asset,at)
    else:im.paste(asset,at,asset)


def _sky(night):
    """Small static light field. The mask lets the original lake show through."""
    w,h=80,50
    colors=[]
    opacity=[]
    # Evaluate the smooth parts once per row or column. Only the arc
    # depends on both coordinates, at 1/16 of the panel resolution.
    rows=[]
    for j in range(h):
        y=(j+.5)*80/h-.5
        rows.append((y,math.exp(-((y-19)/20)**2),math.exp(-((y-49)/8)**2),
                     1-.78*math.exp(-((y-15)/25)**2),.49*math.exp(-((y-31)/12)**2),
                     .64*math.exp(-((y-34)/17)**2),min(1,max(0,(61-y)/9))))
    scale=.53 if night else 1
    for i in range(w):
        x=i/w
        left=math.exp(-((x-.13)/.32)**2)
        right=math.exp(-((x-.92)/.32)**2)
        sun=math.exp(-((x-.88)/.135)**2)
        dial=math.exp(-((x-.43)/.32)**2)
        arc=10+26*x+6*math.sin(5*x)-5*math.cos(7*x)
        for y,glow,light,sky,halo,shade,fade in rows:
            ribbon=math.exp(-((y-arc)/(4 if y>arc else 11))**2)*left
            warmth=light*right
            r=8+glow*8+warmth*157
            g=15+glow*21+ribbon*45+warmth*81
            b=29+glow*43+ribbon*31+warmth*44
            colors.append((int(r*scale),int(g*scale),int(b*scale)))
            scene=(sky+halo*sun)*(1-shade*dial)*fade
            opacity.append(round(min(1,scene)*(82 if night else 250)))

    def expand(mode,values):
        src=Image.new(mode,(h,w))
        src.putdata(values)
        return src.transpose(Image.Transpose.TRANSPOSE).resize((SW,SH),Image.Resampling.BICUBIC)
    return expand('RGB',colors),expand('L',opacity)


@functools.lru_cache(maxsize=2)
def wallpaper(night=False):
    p=BASE/'dusk.jpg'
    if not p.exists():p=BASE.parent/'tauri-probe/dist/dusk.jpg'
    sky,opacity=_sky(night)
    try:
        with Image.open(p) as lake:
            # Place the sun and its reflection to the right of a centred dial.
            scene=lake.resize((SW,SH),Image.Resampling.BILINEAR,box=(0,0,1104,690))
        sky.paste(scene,(0,0),opacity)
    except (OSError,ValueError):
        pass  # A damaged optional illustration must not take down the launcher.
    return sky


@functools.lru_cache(maxsize=36)
def _digit(size,ch):
    # Cache individual glyphs only. Centre the ink vertically using a common
    # baseline so the time stays still as minutes change.
    f=face(size,'clock')
    x,y,r,b=f.getbbox(ch,anchor='mm')
    mask=Image.new('L',(r-x,b-y))
    ImageDraw.Draw(mask).text((-x,-y),ch,255,font=f,anchor='mm')
    _,top,_,bottom=f.getbbox('0',anchor='mm')
    return mask,x,y-(top+bottom)//2


def _digit_x(i,size):
    return (i-2)*round(size*.58)+(1 if i<2 else -1)*round(size*.13)


def _dial(d,cx,cy,text,size,shade=WHITE):
    # An RTC correction can temporarily put a saved deadline over 99 min away.
    if len(text)!=5:
        short=_fit(text,face(92,'clock'),670)
        label(d,cx,cy,short,92,shade,'clock','mm')
        return
    for i,ch in enumerate(text):
        if ch==':':
            for side in (-1,1):
                r=round(size*.038)
                y=cy+side*round(size*.14)
                d.bitmap((cx-r,y-r),_disc(r),shade)
        else:
            glyph,x,y=_digit(size,ch)
            d.bitmap((cx+_digit_x(i,size)+x,cy+y),glyph,shade)


def atomic(file,data):
    tmp=file.with_suffix('.pending')
    with tmp.open('w') as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    tmp.replace(file)

def integer(path):
    try:return int(path.read_text())
    except (ValueError,OSError):return 0

def wifi():
    try:
        if Path('/sys/class/net/wlan0/carrier').read_text().strip()!='1':return '未连接'
        if any(r.split()[0:2]==['wlan0','00000000'] for r in Path('/proc/net/route').read_text().splitlines()):return '已连接'
        return '获取地址'
    except OSError:return '未连接'

def busy(path):
    try:
        with path.open('rb') as handle:
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            return False
    except BlockingIOError:return True
    except OSError:return False

# Keep the second card within the C camera watcher's touch bounds.
CARDS=((56,606,318,748),(340,626,588,736),(610,606,926,748),(948,606,1224,748))
CARDS_DRAW=((56,608,318,748),(340,608,588,748),(610,608,926,748),(948,608,1224,748))
CHOICES=(1,5,10,15,25,45,60,90)
DOCK=(('chat',MINT),('camera',ICE),('music',ROSE),('timer',PEACH))
COMPOSE=(60,450,344,550)
WIFI=(835,18,1022,139)
NIGHT=(1022,18,1123,139)
SETTINGS=(1123,18,1255,139)
DIAL=(45,139,646,420)
DIAL_CENTER=(45,139,1008,430)
NIGHT_BG='#050A13'
NIGHT_FG='#B1C3DB'


def hit(p,rect):
    return rect[0]<=p[0]<rect[2] and rect[1]<=p[1]<rect[3]

def duration(n):
    return f'{n//60:02d}:{n%60:02d}'


TRACK=(540,490,1080,598)
VOLUME_Y=544
VOLUME_LEFT=570
VOLUME_WIDTH=480


def level_at(x):
    steps=100//volume.STEP
    step=((x-VOLUME_LEFT)*steps+VOLUME_WIDTH//2)//VOLUME_WIDTH
    return max(0,min(100,step*volume.STEP))


def level_x(value):
    return VOLUME_LEFT+round(VOLUME_WIDTH*value/100)


@functools.lru_cache(maxsize=2)
def _thumb(muted):
    im=Image.new('RGBA',(180,180))
    d=ImageDraw.Draw(im)
    d.ellipse((0,0,179,179),'#543B3B' if muted else '#244C50')
    d.ellipse((22,22,157,157),PEACH if muted else MINT)
    return im.resize((45,45),Image.Resampling.LANCZOS)


def volume_track(value):
    x=TRACK[0]
    im=Image.new('RGB',(TRACK[2]-x,60),DARK)
    d=ImageDraw.Draw(im)
    start=VOLUME_LEFT-x
    end=level_x(value)-x
    d.rounded_rectangle((start-6,24,start+VOLUME_WIDTH+6,36),6,'#3C506C')
    if value:d.rounded_rectangle((start-6,24,end+6,36),6,MINT)
    knob=_thumb(not value)
    im.paste(knob,(end-22,8),knob)
    return im


def volume_label(value,error):
    im=Image.new('RGB',(256,96),DARK)
    d=ImageDraw.Draw(im)
    control_label(d,10,28,'全局音量',29,WHITE,'b')
    control_label(d,10,70,error or ('所有应用' if value else '已静音'),22,PEACH if error or not value else PALE)
    control_label(d,239,48,f'{value}%',34,MINT if value else PEACH,'num','rm')
    return im

def device_facts():
    try:
        storage=os.statvfs('/')
        free=f'{storage.f_bavail*storage.f_frsize/(1<<30):.1f} GiB 可用'
    except OSError:free='暂不可用'
    try:rel=Path('/etc/alpine-release').read_text().strip()
    except (OSError,UnicodeError):rel='版本未知'
    return rel,free


class MusicSeat:
    """An inherited socket pair controls one local browser, never a network service."""
    def __init__(self):
        self.proc=self.channel=self.state=self.timing=None

    def card(self):
        return self.state+(self.timing,) if self.state else None

    def finish(self):
        if self.channel:self.channel.close()
        self.channel=self.state=self.timing=None
        if not self.proc:return 0
        proc,self.proc=self.proc,None
        return proc.wait()

    def receive(self,timeout=None):
        if not select.select([self.channel],[],[],timeout)[0]:return 'wait'
        data=self.channel.recv(2048)
        if not data:return 'closed'
        if data in (b'quiet',b'busy',b'front'):return data.decode('ascii')
        record=json.loads(data)
        if not isinstance(record,list) or len(record) not in (5,7):
            raise ValueError('invalid now playing record')
        title,artist,status,caps,hint=record[:5]
        pos,length=record[5:] or (0,0)
        if type(pos) is not int or type(length) is not int or not 0<=pos<=length<=604800:
            raise ValueError('invalid now playing position')
        if (not all(isinstance(v,str) and len(v)<=96 for v in (title,artist,hint))
                or status not in ('Playing','Paused','Stopped')
                or not isinstance(caps,list) or not all(isinstance(v,str) for v in caps)):
            raise ValueError('invalid now playing data')
        self.state=(title,artist,status,tuple(caps),hint)
        self.timing=(pos,length) if length and status!='Stopped' else None
        return 'home'

    def foreground(self,path):
        try:
            ready=self.channel is None
            if ready:
                self.channel,peer=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
                with peer:
                    self.proc=subprocess.Popen([str(path),'--desktop',str(peer.fileno())],
                        pass_fds=(peer.fileno(),),stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            else:self.channel.sendall(b'f')
            while True:
                event=self.receive()
                if event=='front':ready=True
                if event=='home' and ready:return 0
                if event=='closed':return self.finish()
        except (OSError,ValueError,TypeError):
            self.finish()
            return 15

    def poll(self):
        if not self.channel:return 0
        try:
            for _ in range(16):
                event=self.receive(0)
                if event=='wait':break
                if event=='closed':return self.finish()
            return 0
        except (OSError,ValueError,TypeError):
            self.finish()
            return 15

    def command(self,code):
        if not self.channel:return False
        try:
            self.channel.sendall(code)
            if code==b'x':
                # Wait for the child to leave the background loop before closing
                # the socket. It might already be reporting a track change.
                while self.receive()!='closed':pass
                return self.finish()==0
            if code!=b'q':return True
            deadline=time.monotonic()+5
            while time.monotonic()<deadline:
                event=self.receive(max(0,deadline-time.monotonic()))
                if event=='quiet':return True
                if event=='closed':return self.finish()==0
                if event!='home':break
            return False
        except (OSError,ValueError,TypeError):
            self.finish()
            return False


TRANSPORT=((b'-',740),(b'b',840),(b'p',948),(b'n',1056),(b'+',1156))
def mini_action(point):
    x,y=point
    if hit(point,(1080,179,1224,266)):return b'x'
    if 400<=y<526:
        for action,center in TRANSPORT:
            if abs(x-center)<49:return action
    if hit(point,(674,173,1224,398)):return 'music'


MUSIC_BODY=(692,266)
MUSIC_METER=(17,104)


def draw_music(im,d,state):
    panel(d,(674,173,1224,544),DARK,38,None)
    icon(im,'music',ROSE,728,223,46)
    control_label(d,763,223,'Apple Music',26,ROSE,'num')
    panel(d,(1090,191,1200,255),RAISED,32,None)
    control_label(d,1145,223,'退出',24,WHITE,'cn','mm')
    im.paste(music_body(state),MUSIC_BODY)


def music_meter(timing):
    from apple_player import stamp
    pos,length=timing
    im=Image.new('RGB',(480,32),DARK)
    d=ImageDraw.Draw(im)
    left,right=stamp(pos),stamp(length)
    label(d,0,16,left,20,WHITE,'num')
    label(d,480,16,right,20,PALE,'num','rm')
    edge=round(face(20,'num').getlength(right))+15
    end=edge+round((480-2*edge)*pos/length)
    d.rounded_rectangle((edge,13,480-edge,19),3,'#3C506C')
    if end>edge:d.rounded_rectangle((edge,13,end,19),3,ROSE)
    d.ellipse((end-5,11,end+5,21),ROSE)
    return im


def music_body(state):
    from apple_player import shorten,STATUS
    title,artist,status,caps,hint=state[:5]
    timing=state[5] if len(state)>5 else None
    im=Image.new('RGB',(514,254),DARK)
    d=ImageDraw.Draw(im)
    title=' '.join(title.split())
    detail=hint or ('  ·  '.join(filter(None,(STATUS[status],artist))) if title else
                    artist or '轻点此处返回播放器')
    label(d,17,29 if timing else 39,shorten(title or STATUS[status],face(36,'b'),476),36,WHITE,'b')
    label(d,18,78 if timing else 95,shorten(' '.join(detail.split()),face(24),476),24,ROSE if hint else PALE)
    if timing:im.paste(music_meter(timing),MUSIC_METER)
    draw_transport(d,256,195,caps,status)
    return im


@functools.lru_cache(maxsize=6)
def _transport_mask(action):
    # Monochrome, supersampled once for both the camera and home transports.
    mask=Image.new('L',(192,192))
    d=ImageDraw.Draw(mask)
    if action==b'p':
        d.polygon(((62,23),(174,96),(62,169)),255)
    elif action==b'pause':
        for x in (36,114):d.rounded_rectangle((x,24,x+42,168),10,255)
    elif action in (b'b',b'n'):
        d.polygon(((36,28),(136,96),(36,164)),255)
        d.rounded_rectangle((132,29,153,163),8,255)
        if action==b'b':mask=mask.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    else:
        d.rounded_rectangle((37,88,155,104),8,255)
        if action==b'+':d.rounded_rectangle((88,37,104,155),8,255)
    return mask.resize((48,48),Image.Resampling.LANCZOS)


@functools.lru_cache(maxsize=8)
def _disc(r):
    mask=Image.new('L',(r*6,r*6))
    ImageDraw.Draw(mask).ellipse((0,0,r*6-1,r*6-1),255)
    return mask.resize((r*2,r*2),Image.Resampling.LANCZOS)


def _transport_key(d,x,y,action,caps,status,pressed=False):
    cap={b'p':'PlayPause',b'b':'Previous',b'n':'Next'}.get(action)
    enabled=not cap or cap in caps
    ink=WHITE if enabled else '#677C96'
    if action==b'p':
        r=39 if pressed else 44
        d.bitmap((x-r,y-r),_disc(r),ROSE if enabled else '#53627C')
        if status=='Playing':action=b'pause'
        ink=INK
    elif pressed or action in (b'+',b'-'):
        d.bitmap((x-32,y-32),_disc(32),'#49405A' if pressed else RAISED)
    d.bitmap((x-24,y-24),_transport_mask(action),ink)


def draw_transport(d,midpoint,y,caps,status):
    for action,center in TRANSPORT:
        _transport_key(d,center-948+midpoint,y,action,caps,status)


def _music_press(action,state,wait):
    """Brief local acknowledgement while awaiting the player's real status."""
    from panel_layers import tile
    if action==b'x':
        # This command closes the seat synchronously and forces a full restore.
        im=Image.new('RGB',(111,65),DARK)
        d=ImageDraw.Draw(im)
        panel(d,(0,0,110,64),RAISED,32,None)
        control_label(d,55,32,'退出中',23,ROSE,'cn','mm')
        tile(im,1090,191)
        return
    center=dict(TRANSPORT)[action]
    def button(pressed):
        im=Image.new('RGB',(88,88),DARK)
        _transport_key(ImageDraw.Draw(im),44,44,action,state[3],state[2],pressed)
        return im
    down,up=button(True),button(False)
    tile(down,center-44,417)
    tween(wait,4,lambda t:tile(Image.blend(down,up,t),center-44,417))
    tile(up,center-44,417)


def tween(wait,steps,paint):
    """Short, event-driven 60 Hz motion. The caller owns the final frame."""
    if wait is None:return
    start=time.monotonic_ns()
    interval=1_000_000_000//60
    step=1
    while step<=steps:
        ready=start+(step-1)*interval
        if wait(max(0,ready-time.monotonic_ns())/1e9):return
        now=time.monotonic_ns()
        if now<ready:continue
        step=max(step,1+(now-start)//interval)
        if step>=steps:return
        t=step/steps
        paint(t*t*(3-2*t))
        step+=1


@functools.lru_cache(maxsize=2)
def _edge(back):
    # Portrait scanout rows are landscape columns. The moving edge is
    # deliberately narrow so revisiting its trailing pixels is inexpensive.
    im=Image.new('RGBA',(1,20))
    for i in range(im.height):
        strength=(1-i/im.height)**2
        im.putpixel((0,i if back else im.height-1-i),(145,230,210,round(68*strength)))
    return im.resize((SH,im.height),Image.Resampling.NEAREST)


def reveal(data,back,wait):
    """Sweep toward the destination. Committed rows never move again."""
    from panel_layers import write
    view=memoryview(data)
    edge=_edge(back)
    pitch=SH*4
    committed=0
    def step(fraction):
        nonlocal committed
        extent=round(SW*fraction)
        final=extent==SW
        solid=extent if final else extent-edge.height
        if solid<=committed:return
        start,end=(SW-solid,SW-committed) if back else (committed,solid)
        write(0,view[start*pitch:end*pitch],start*pitch)
        committed=solid
        if final:return
        offset=(SW-extent if back else solid)*pitch
        stripe=Image.frombytes('RGBA',edge.size,view[offset:offset+edge.height*pitch])
        write(0,Image.alpha_composite(stripe,edge).tobytes(),offset)
    tween(wait,7,step)
    # On interrupt, finish only the unseen area before handling the new tap.
    step(1)


def _fit(text,font,width):
    """Bound externally supplied labels even if a player module failed to import."""
    if font.getlength(text)<=width:return text
    low,high=0,len(text)
    while high-low>1:
        k=(low+high)//2
        if font.getlength(text[:k]+'…')<=width:low=k
        else:high=k
    return text[:low]+'…'


def _switch(level):
    im=Image.new('RGB',(84,48),BG)
    d=ImageDraw.Draw(im)
    on=level>=.5
    panel(d,(2,2,82,46),MINT if on else '#394D66',22,None)
    d.bitmap((7+round(36*level),7),_disc(17),INK if on else WHITE)
    return im


def _setting_detail(index,on):
    if index==2:return '已开启' if on else '已关闭'
    return '显示上午和下午' if on else '当前使用 24 小时制'


def _preset(minutes,selected):
    im=Image.new('RGB',(261,104),DARK)
    d=ImageDraw.Draw(im)
    active=minutes==selected
    if active:panel(d,(0,0,260,103),'#24464C',24,None)
    control_label(d,130,52,f'{minutes} 分钟',31,MINT if active else WHITE,'b','mm')
    if active:icon(im,'done',MINT,220,52,32)
    return im


def _minutes(value):
    im=Image.new('RGB',(400,102),BG)
    d=ImageDraw.Draw(im)
    width=round(face(74,'num').getlength(str(value)))
    x=(400-width-95)//2
    label(d,x,50,str(value),74,WHITE,'num')
    control_label(d,x+width+18,59,'分钟',35,PALE,'b')
    return im


def _timer_title(paused,remain):
    im=Image.new('RGB',(314,58),BG)
    msg='已暂停' if paused else '计时中' if remain else '时间到'
    tone=PEACH if paused or not remain else MINT
    icon(im,'timer' if remain else 'done',tone,92,29,44)
    control_label(ImageDraw.Draw(im),180,29,msg,34,tone,'b','mm')
    return im


def _timer_button(paused,remain,minutes):
    im=Image.new('RGB',(373,116),BG)
    prompt='继续' if paused else '暂停' if remain else f'再来 {minutes} 分钟'
    mid(ImageDraw.Draw(im),(0,0,372,115),prompt,32,True)
    return im


class Desk:
    def __init__(self,folder=ROOT):
        self.root=folder
        self.music=MusicSeat()
        self.prefs=folder/'desktop.json'
        self.timer=folder/'timer'
        try: prefs=json.loads(self.prefs.read_text())
        except (ValueError,OSError):prefs={}
        if not isinstance(prefs,dict):prefs={}
        self.night=prefs.get('night') is True
        self.twelve=prefs.get('twelve') is True
        self.simple=False
        self.page='home'
        self.message=''
        self.status='未连接'
        self.paired=False
        self.camera=False
        self.direct=False
        self.last=0
        self.minutes=5
        self.volume=volume.status()
        self.volume_due=None
        self.volume_error=''
        self.dragging=False
        self.sheets={}
        self.preparing=None
        self.sheet_room=True
        self.refresh()

    def refresh(self):
        self.status=wifi()
        if self.page in ('home','settings'):
            self.volume=volume.status()
            self.facts=device_facts()
        if not IS_MAC:
            try:
                available=int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])
                self.sheet_room=available>=320*1024
            except (OSError,IndexError,ValueError):self.sheet_room=False
        if self.music.channel or not self.sheet_room:self.drop_sheets()
        self.paired=(self.root/'muse/state/pairing.json').is_file()
        self.camera=busy(WATCH)
        self.direct=((self.root/'camera/pair.json').is_file() or
                     (self.root/'apps/miot-bind.py').is_file())
        self.deadline=integer(self.timer)
        self.last=time.monotonic()

    def save(self):
        atomic(self.prefs,json.dumps(dict(night=self.night,twelve=self.twelve)))

    def set_timer(self,value):
        atomic(self.timer,str(value)+'\n')
        self.deadline=value

    def left(self,ts):
        return -self.deadline if self.deadline<0 else max(0,self.deadline-int(ts))

    def adjust_volume(self,p):
        try:
            if hit(p,TRACK):self.volume=volume.set_level(level_at(p[0]))
            elif hit(p,(438,490,540,598)):self.volume=volume.decrease()
            elif hit(p,(1080,490,1182,598)):self.volume=volume.increase()
            else:return
        except OSError:
            self.volume=volume.status()
            self.volume_error='调节失败'
            return
        self.volume_error=''
        self.volume_due=time.monotonic()+1

    def save_volume(self,now=None):
        if self.volume_due is None or now is not None and now<self.volume_due:return
        self.volume_due=None
        try:self.volume=volume.save()
        except OSError:self.volume_error='未能保存'

    def action(self,p,ts,dragging=False):
        self.dragging=dragging
        old=self.night,self.twelve
        try:return self._action(p,ts)
        except OSError:
            self.night,self.twelve=old
            self.notice('计时器未能保存，请重试' if self.page=='timer' else '桌面设置未能保存，请重试')

    def _action(self,p,ts):
        if self.page=='message':
            self.page='home';return
        if self.page=='settings':
            if p[1]<145:
                pending=self.volume_due is not None
                self.save_volume()
                self.page='home'
                if pending and self.volume_error=='未能保存':self.notice('本次音量未能保存，重启后可能恢复原音量')
            elif hit(p,(75,190,605,312)):self.save_volume();return 'wifi'
            elif hit(p,(650,190,1205,312)):self.night=not self.night;self.save()
            elif hit(p,(75,337,605,460)):self.twelve=not self.twelve;self.save()
            elif hit(p,(650,337,1205,460)):self.save_volume();self.page='home';self.simple=True
            else:self.adjust_volume(p)
            return
        if self.page=='timer':
            if p[1]<136:self.page='home';return
            if self.deadline:
                if hit(p,(250,505,622,620)):
                    remain=self.left(ts)
                    if not remain:self.set_timer(int(ts)+self.minutes*60)
                    else:self.set_timer(-remain if self.deadline>0 else int(ts)+remain)
                elif hit(p,(658,505,1030,620)):self.set_timer(0)
                return
            for i,m in enumerate(CHOICES):
                x,y=81+(i%4)*286,173+(i//4)*126
                if hit(p,(x,y,x+260,y+103)):self.minutes=m;return
            if hit(p,(276,470,410,571)):self.minutes=max(1,self.minutes-1)
            if hit(p,(872,470,1006,571)):self.minutes=min(90,self.minutes+1)
            if hit(p,(370,624,910,737)):self.set_timer(int(ts)+self.minutes*60);self.page='home'
            return
        if self.simple:self.simple=False;return
        if self.music.state and p[0]>=674 and 173<=p[1]<545:return mini_action(p)
        if hit(p,SETTINGS):
            self.volume=volume.status()
            self.facts=device_facts()
            self.page='settings'
            return
        if hit(p,NIGHT):self.night=not self.night;self.save();return
        if hit(p,WIFI):return 'wifi'
        if hit(p,DIAL if self.music.state else DIAL_CENTER):self.simple=True;return
        if hit(p,COMPOSE):return 'compose' if self.paired else 'muse'
        for box,action in zip(CARDS,('muse','camera','music','timer')):
            if hit(p,box):
                if action=='timer':self.page='timer';return
                return action

    def notice(self,text):
        self.message=text
        self.page='message'

    def timer_tile(self,ts):
        im=Image.new('RGBA',(277,141))
        d=ImageDraw.Draw(im)
        self.draw_tile(im,d,0,0,276,140,self.timer_info(ts))
        return im

    def timer_info(self,ts):
        n=self.left(ts)
        note='暂停  '+duration(n) if self.deadline<0 else duration(n) if n else '时间到' if self.deadline else '设定时长'
        return ('timer','计时器',note,PEACH,self._dock_color())

    def _dock_color(self):
        return NIGHT_BG if self.night else BG

    def draw_tile(self,im,d,x,y,X,Y,info):
        sym,title,subtitle,accent,base=info
        active=sym=='timer' and self.deadline
        # panel_layers copies the timer text at local (98,22)-(267,118).
        # Keep that entire crop opaque, even on the separate OVL2 plane.
        d.rectangle((x,y,X,Y),base)
        icon(im,sym,accent,x+56,y+70,62)
        control_label(d,x+106,y+48,title,30 if sym!='music' else 28,
                      NIGHT_FG if self.night else WHITE,'num' if sym in ('chat','music') else 'b')
        if active:
            digits=self.deadline>0 and ':' in subtitle
            size,weight=(29,'num') if digits else (23,'cn')
            if len(subtitle)>(5 if digits else 9):
                subtitle=_fit(subtitle,face(size,weight),155)
            label(d,x+106,y+93,subtitle,size,accent,weight)
        else:control_label(d,x+106,y+93,subtitle,22,PALE)

    def _notice(self):
        im=Image.new('RGB',(SW,SH),BG)
        d=ImageDraw.Draw(im)
        icon(im,'notice',PEACH,640,231,84)
        message=' '.join(self.message.split()) or '操作未完成，请稍后重试'
        f=face(33,'b')
        width=990
        first=_fit(message,f,width)
        if first==message:label(d,640,361,message,33,WHITE,'b','mm')
        else:
            split=len(first)-1
            # Keep sentence endings with their preceding Chinese character.
            if message[split] in '。，、；！？：）】」,.!?:;':split-=1
            label(d,640,332,message[:split].rstrip(),33,WHITE,'b','mm')
            tail=_fit(message[split:].lstrip(),f,width)
            label(d,640,388,tail,33,WHITE,'b','mm')

        mid(d,(445,482,835,582),'返回桌面',30,True)
        return im

    def draw(self,ts,overlay=False):
        if self.page=='timer':return self.draw_timer(ts)
        if self.page=='settings':return self.settings()
        if self.page=='message':return self._notice()
        if self.simple:im=Image.new('RGB',(SW,SH),self._dock_color())
        else:im=Image.new('RGBA',(SW,SH)) if overlay else wallpaper(self.night).copy()
        d=ImageDraw.Draw(im)
        tm=time.localtime(ts)
        date=f'{tm.tm_mon} 月 {tm.tm_mday} 日    星期'+'一二三四五六日'[tm.tm_wday]
        hr=tm.tm_hour
        stamp=f'{(hr%12 or 12) if self.twelve else hr:02d}:{tm.tm_min:02d}'
        if self.twelve:date+='    '+('上午' if hr<12 else '下午')
        shade=NIGHT_FG if self.night else WHITE
        if self.simple:
            _dial(d,640,321,stamp,352,shade)
            label(d,640,546,date,38,PALE if self.night else ICE,'cn','mm')
            if self.deadline:self._clock_timer(d,ts)
            return im
        icon(im,'horizon',PEACH,87,74,54)
        control_label(d,132,74,'暮光',36,shade,'b')
        icon(im,'wifi',MINT if self.status=='已连接' else PALE,878,74,39)
        control_label(d,911,74,self.status,23,shade)
        icon(im,'sun' if self.night else 'night',shade,1073,74,40)
        icon(im,'gear',shade,1180,74,42)
        cx=345 if self.music.state else 640
        _dial(d,cx,252,stamp,207 if self.music.state else 265,shade)
        label(d,cx,400,date,34,shade,'b','mm')
        panel(d,(66,459,321,541),RAISED,41,None)
        icon(im,'wave',MINT,114,500,42)
        control_label(d,212,500,'问 Muse' if self.paired else '配对 Muse',28,shade,'b','mm')
        if self.music.state:draw_music(im,d,self.music.card())
        base=self._dock_color()
        d.rectangle((0,608,SW,SH),base)
        captions=(('chat','Muse','对话记录' if self.paired else '连接手机',MINT,base),
                  ('camera','摄像头','查看画面' if self.direct or self.camera else '连接网关',ICE,base),
                  ('music','Apple Music','返回播放器' if self.music.state else '浏览曲库',ROSE,base),
                  self.timer_info(ts))
        for box,info in zip(CARDS_DRAW,captions):
            self.draw_tile(im,d,*box,info)
        for x in (329,599,937):d.line((x,645,x,711),DIVIDER,2)
        return im

    def _clock_timer(self,d,ts,x=0,y=0):
        caption='已暂停' if self.deadline<0 else '计时器'
        text=caption+'   '+duration(self.left(ts))
        if len(text)>11:text=_fit(text,face(32),390)
        label(d,640-x,663-y,text,32,MINT,'cn','mm')

    def sheet(self,title,hint):
        im=Image.new('RGB',(SW,SH),BG)
        d=ImageDraw.Draw(im)
        d.bitmap((60,44),_disc(36),RAISED)
        icon(im,'back',WHITE,96,80,37)
        control_label(d,158,80,title,40,WHITE,'b')
        control_label(d,1196,82,hint,23,PALE,'cn','rm')
        return im,d

    def draw_timer(self,ts):
        return next(im for im in self.timer_parts(ts) if im is not None)

    def timer_parts(self,ts):
        im,d=self.sheet('计时器','轻点顶部返回桌面')
        yield
        remain=self.left(ts)
        if not self.deadline:
            panel(d,(64,156,1216,420),DARK,34,None)
            for x in (354,640,926):
                for y in (224,350):d.line((x,y-26,x,y+26),DIVIDER,2)
            for i,m in enumerate(CHOICES):
                im.paste(_preset(m,self.minutes),(81+i%4*286,173+i//4*126))
                if i%2:yield
            for cx in (343,939):
                d.bitmap((cx-43,477),_disc(43),RAISED)
                d.bitmap((cx-24,496),_transport_mask(b'-' if cx==343 else b'+'),WHITE)
            im.paste(_minutes(self.minutes),(440,470))
            yield
            mid(d,(370,624,910,737),'开始计时',32,True)
        else:
            paused=self.deadline<0
            im.paste(_timer_title(paused,remain),(483,190))
            _dial(d,640,352,duration(remain),185,WHITE if remain else PEACH)
            im.paste(_timer_button(paused,remain,self.minutes),(250,505))
            mid(d,(658,505,1030,620),'取消计时' if remain else '完成',32)
        control_label(d,640,769,'到时仅显示提醒，不响铃',21,PALE,'cn','mm')
        yield
        yield im

    def settings(self):
        return next(im for im in self.settings_parts() if im is not None)

    def settings_parts(self):
        im,d=self.sheet('桌面设置','轻点顶部返回桌面')
        yield
        entries=(('wifi','无线网络',self.status+'  ·  2.4 GHz',MINT if self.status=='已连接' else PALE,None),
                 ('night','夜间配色',_setting_detail(2,self.night),ICE,self.night),
                 ('clock','12 小时制',_setting_detail(3,self.twelve),PEACH,self.twelve),
                 ('expand','纯时钟','轻点屏幕退出',ICE,None))
        for i,(key,title,desc,tint,checked) in enumerate(entries):
            x=75+(i%2)*575
            y=251+(i//2)*147
            right=605 if i%2==0 else 1205
            icon(im,key,tint,x+61,y,48)
            control_label(d,x+113,y-22,title,30,WHITE,'b')
            control_label(d,x+113,y+23,desc,22,PALE)
            if checked is None:
                icon(im,'next',PALE,right-53,y,32)
            else:
                im.paste(_switch(checked),(right-112,y-24))
            if i<2:d.line((x+38,325,right-30,325),DIVIDER,1)
            yield
        panel(d,(75,484,1205,604),DARK,30,None)
        icon(im,'speaker',MINT,136,VOLUME_Y,50)
        im.paste(volume_label(self.volume,self.volume_error),(178,VOLUME_Y-48))
        for x in (489,1131):
            d.bitmap((x-36,VOLUME_Y-36),_disc(36),RAISED)
            d.bitmap((x-24,VOLUME_Y-24),_transport_mask(b'-' if x==489 else b'+'),WHITE)
        im.paste(volume_track(self.volume),(TRACK[0],VOLUME_Y-30))
        yield
        rel,free=self.facts
        info=(('设备','Redmi X08C'),('系统','Alpine '+rel),('架构','ARM64'),('可用存储',free.removesuffix(' 可用')))
        for x,(k,v) in zip((112,398,684,956),info):
            control_label(d,x,676,k,21,PALE)
            control_label(d,x,719,_fit(v,face(25),239),25,WHITE)
            yield
        yield im

    def settings_key(self):
        return ('settings',self.status,self.night,self.twelve,self.facts,self.volume,self.volume_error)

    def drop_sheets(self):
        self.preparing=None
        self.sheets.clear()

    def sheet_steps(self,page):
        import panel_layers
        _caption('桌面设置' if page=='settings' else '计时器',40,'b','lm')
        yield
        _caption('轻点顶部返回桌面',23,'cn','rm')
        yield
        for im in self.settings_parts() if page=='settings' else self.timer_parts(0):
            if im is not None:break
            yield
        # Keep the largest idle job below a full 4 MB rotation. Work from
        # right to left, appending consecutive rows of the portrait buffer.
        buf=bytearray()
        for x in range(SW,0,-256):
            buf.extend(panel_layers.pixels(im.crop((x-256,0,x,SH))))
            if x>256:yield
        yield buf

    def warm_sheet(self):
        # At most one piece after an idle input wait. No threads, I/O to the
        # panel, background redraw loop or saved user content. The stored
        # images are the static settings and inactive timer only.
        if self.page!='home' or self.simple or self.music.channel or not self.sheet_room:
            return
        for key in (self.settings_key(),('timer',0,self.minutes,0)):
            page=key[0]
            if page=='timer' and self.deadline:continue
            if page in self.sheets and self.sheets[page][0]==key:continue
            try:
                if not self.preparing or self.preparing[0]!=key:
                    self.sheets.pop(page,None)
                    self.preparing=(key,self.sheet_steps(page))
                buf=next(self.preparing[1])
                if buf is not None:
                    self.sheets[page]=(key,buf)
                    self.preparing=None
            except (StopIteration,OSError,ValueError,MemoryError):
                self.preparing=None
                self.sheet_room=False
            return
        self.preparing=None

    def frame_key(self,ts):
        # Only visible state invalidates an opaque sheet. Keep the home key
        # layout stable for panel_layers' independent music and timer tiles.
        if self.page=='settings':return self.settings_key()
        if self.page=='timer':return ('timer',self.deadline,self.minutes,self.left(ts))
        if self.simple:return ('clock',self.night,self.twelve,int(ts)//60,self.deadline,self.left(ts))
        home=self.page=='home'
        return (self.page,self.status,self.paired,self.night,self.twelve,self.simple,
                self.camera,self.direct,None,self.deadline,self.left(ts) if home else 0,
                int(ts)//60 if home else 0,'' if home else self.message,
                self.music.card() if home else None)

    def slide_sheet(self,screen,ts,key,wait):
        # Landscape X is the scanout row. A moving sheet is a contiguous
        # slice of a single rotated destination, with no framebuffer reads.
        import panel_layers
        home=key[0]=='home'
        overlay=screen.enabled and home
        if overlay and screen.bg!=self.night:return False
        plain=home and not self.deadline and not key[-1]
        if plain and screen.home and screen.home[:2]==(key,overlay):
            buf=screen.home[2]
        elif key[0] in self.sheets and self.sheets[key[0]][0]==key:
            buf=self.sheets[key[0]][1]
        else:
            buf=panel_layers.pixels(self.draw(ts,overlay))
            if plain:screen.home=(key,overlay,buf)
            if self.sheet_room and not self.music.channel and (key[0]=='settings' or
                                                               (key[0]=='timer' and not self.deadline)):
                self.sheets[key[0]]=(key,buf)
        back=home or (key[0]=='timer' and screen.previous[0]=='timer')
        reveal(buf,back,wait)
        screen.previous=key
        return True

    def present(self,screen,ts,force=False,wait=None):
        import panel_layers
        key=self.frame_key(ts)
        dragging,self.dragging=self.dragging,False
        old=None if force else screen.previous
        if key==old:return key
        # Only transition between our own local pages. A display handoff
        # must restore both planes in full before any feedback is drawn.
        if (wait and old and old[0]!='message' and key[0]!='message' and
                (old[0]!=key[0] or (key[0]=='timer' and old[1] and not self.deadline))):
            try:
                if self.slide_sheet(screen,ts,key,wait):return key
            except OSError:force=True
        if old and key[0]=='settings' and old[:2]==key[:2] and old[4:]==key[4:]:
            # Keep both toggles local, including the short explanatory label.
            try:
                for index,x,y,right in ((2,763,251,1205),(3,188,398,605)):
                    if old[index]==key[index]:continue
                    checked=key[index]
                    detail=Image.new('RGB',(266,42),BG)
                    control_label(ImageDraw.Draw(detail),2,21,_setting_detail(index,checked),22,PALE)
                    panel_layers.tile(detail,x-2,y+2)
                    def flip(t):
                        panel_layers.tile(_switch(t if checked else 1-t),right-112,y-24)
                    tween(wait,5,flip)
                    flip(1)
            except OSError:force=True
            else:
                screen.previous=key
                return key
        if old and key[0]=='settings' and old[:-2]==key[:-2]:
            try:
                panel_layers.tile(volume_label(self.volume,self.volume_error),178,VOLUME_Y-48)
                if old[-2]!=self.volume:
                    previous=old[-2]
                    x0,x1=sorted((level_x(previous),level_x(self.volume)))
                    # Only repaint the swept thumb region. Each extra column
                    # requires a separate rotated framebuffer write.
                    rect=(x0-23-TRACK[0],0,x1+24-TRACK[0],60)
                    def paint(t):
                        bar=volume_track(previous+(self.volume-previous)*t)
                        panel_layers.tile(bar.crop(rect),x0-23,VOLUME_Y-30)
                    if not dragging:tween(wait,6,paint)
                    paint(1)
            except OSError:force=True
            else:
                screen.previous=key
                return key
        if old and key[0]==old[0] and key[0] in ('timer','clock'):
            def patch(x,y,w,h,color=BG):
                return Image.new('RGB',(w,h),color),x,y
            changes=[]
            fades=[]
            if (wait and self.page=='timer' and old[1]*self.deadline<0 and
                    old[-1]==key[-1] and key[-1]>0):
                # Both controls change on pause. Keep the digits and the
                # rest of the timer still, even during rapid reversals.
                def controls(paused):
                    return _timer_title(paused,key[-1]),_timer_button(paused,key[-1],self.minutes)

                current=controls(self.deadline<0)
                previous=controls(old[1]<0)
                for a,b,(x,y) in zip(previous,current,((483,190),(250,505))):
                    fades.append((a,b,x,y))
                    changes.append((b,x,y))
                def toggle(t):
                    for a,b,x,y in fades:panel_layers.tile(Image.blend(a,b,t),x,y)
                try:tween(wait,5,toggle)
                except OSError:force=True
            elif self.deadline>0 and key[:-1]==old[:-1] and min(key[-1],old[-1])>0:
                # Preserve title/buttons on ticks, but refresh everything on
                # pause, expiry, wall-clock rollover or display-owner changes.
                if self.simple:
                    im,x,y=patch(440,629,400,68,self._dock_color())
                    self._clock_timer(ImageDraw.Draw(im),ts,x,y)
                else:
                    # In portrait memory each landscape column is a write.
                    # Keep the box to just the changed digits, including both
                    # old and new glyph bearings at a minute boundary.
                    then,now=duration(old[-1]),duration(key[-1])
                    if len(then)!=5 or len(now)!=5:
                        im,x,y=patch(288,260,704,184)
                    else:
                        ends=[]
                        for i,(a,b) in enumerate(zip(then,now)):
                            if a==b:continue
                            for ch in (a,b):
                                glyph,dx,_=_digit(185,ch)
                                start=640+_digit_x(i,185)+dx
                                ends.extend((start,start+glyph.width))
                        im,x,y=patch(min(ends),260,max(ends)-min(ends),184)

                    _dial(ImageDraw.Draw(im),640-x,352-y,now,185)
                changes.append((im,x,y))
            elif self.page=='timer' and self.deadline==old[1]==0:
                # Only the old/new presets and selected minutes change.
                for i,m in enumerate(CHOICES):
                    if m not in (old[2],self.minutes):continue
                    x,y=81+i%4*286,173+i//4*126
                    im=_preset(m,self.minutes)
                    if wait:fades.append((_preset(m,old[2]),im,x,y))
                    changes.append((im,x,y))
                im,x,y=_minutes(self.minutes),440,470
                changes.append((im,x,y))
                if wait:
                    before=_minutes(old[2])

                    def choose(t):
                        for a,b,cx,cy in fades:
                            panel_layers.tile(Image.blend(a,b,t),cx,cy)
                        offset=round(t*im.height)*(1 if self.minutes>old[2] else -1)
                        frame=Image.new('RGB',im.size,BG)
                        frame.paste(before,(0,-offset))
                        frame.paste(im,(0,(im.height if offset>=0 else -im.height)-offset))
                        panel_layers.tile(frame,x,y)
                    try:tween(wait,5,choose)
                    except OSError:force=True
            if changes and not force:
                try:
                    for change in changes:panel_layers.tile(*change)
                except OSError:force=True
                else:
                    screen.previous=key
                    return key
        screen.present(self,ts,force=force)
        return key


def display(im):
    import panel_layers
    buf=panel_layers.pixels(im)
    with open('/dev/fb0','r+b',buffering=0) as fb:
        if fb.write(buf)!=len(buf):raise OSError('short framebuffer write')


class Input:
    sliding=None
    dragging=False

    def __init__(self):
        self.stream=None
        self.reopen()
    def reopen(self):
        from panel_layers import touch_path
        if self.stream:self.stream.close()
        self.stream=open(touch_path(),'rb',buffering=0)
        self.mode=integer(ROOT/'touch-map')
        self.x=self.y=0
        self.down=self.prev=False
        self.queued=None
        self.sliding=None
        self.dragging=False

    def interrupt(self,timeout,channel=None):
        # Drain motion and release from the current contact. Deliver a new
        # press to the normal dispatch loop exactly once, without waiting
        # for the remaining animation frames.
        end=time.monotonic()+timeout
        sources=[self.stream,channel] if channel else [self.stream]
        while not self.queued:
            ready=select.select(sources,[],[],max(0,end-time.monotonic()))[0]
            if not ready:return False
            if channel in ready:return True
            self.queued=self.wait(timeout=0)
            if time.monotonic()>=end:break
        return bool(self.queued)

    def wait(self,channel=None,timeout=.25):
        if self.queued:
            point,self.queued=self.queued,None
            return point
        self.dragging=False
        latest=None
        origin=self.sliding
        sources=[self.stream,channel] if channel else [self.stream]
        if self.stream not in select.select(sources,[],[],timeout)[0]:return
        while select.select([self.stream],[],[],0)[0]:
            _,_,kind,code,v=SEAT.unpack(self.stream.read(SEAT.size))
            if kind==1 and code==330:self.down=bool(v)
            if kind==3 and code==0:self.x=v
            if kind==3 and code==1:self.y=v
            if kind==0 and code==3:
                self.down=self.prev=True
                self.sliding=None
                latest=None
            if kind==0 and code==0:
                pressed=self.down and not self.prev
                self.prev=self.down
                if not self.down:
                    self.sliding=None
                    if latest is not None:break
                if pressed or self.sliding is not None:
                    x,y=(self.y,self.x) if self.mode&1 else (self.x,self.y)
                    if 0<=x<SW and 0<=y<SH:
                        x=SW-1-x if self.mode&2 else x
                        y=SH-1-y if self.mode&4 else y
                        if pressed:return x,y
                        # Capture only a drag starting on the settings track.
                        # Moving beyond an endpoint must not press a button.
                        # Drain pending motion within this contact. Do not
                        # replay stale positions, or consume the next press.
                        latest=level_at(x)
        if latest is not None and latest!=origin:
            if self.down:self.sliding=latest
            self.dragging=True
            return level_x(latest),VOLUME_Y


class MuseSeat:
    """Disposable, pre-imported interpreter. A tap consumes it exactly once."""
    def __init__(self):
        self.proc=None
        self.retry=0

    def warm(self,now):
        if self.proc is not None:
            if self.proc.poll() is None:return
            self.proc.stdin.close()
            self.proc=None
        if now<self.retry:return
        self.retry=now+10
        try:
            info=Path('/proc/meminfo').read_text()
            free=int(info.split('MemAvailable:')[1].split()[0])
            if free<230*1024:return
            self.proc=subprocess.Popen([sys.executable,'-B',str(BASE/'muse.py'),'--standby'],
                stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,bufsize=0)
        except (OSError,IndexError,ValueError):pass

    def launch(self,action):
        p,self.proc=self.proc,None
        if p is None:return None
        self.retry=0
        try:
            if p.poll() is not None:return None
            try:sent=p.stdin.write(b'c' if action=='compose' else b'm')
            except BrokenPipeError:return None
            if sent!=1:return None
        finally:p.stdin.close()
        return p.wait()


def feedback(point,desk=None,overlay=True,wait=None,returning=False):
    """Press/settle only the touched glyph. Restore its exact plane beneath it."""
    from panel_layers import tile
    if hit(point,COMPOSE):
        cx,cy,symbol,accent,bg,r,size=114,500,'wave',MINT,RAISED,29,42
    elif desk and desk.music.state and mini_action(point)=='music':
        cx,cy,symbol,accent,bg,r,size=728,223,'music',ROSE,DARK,31,46
    elif hit(point,SETTINGS):
        tone=NIGHT_FG if desk and desk.night else WHITE
        cx,cy,symbol,accent,bg,r,size=1180,74,'gear',tone,None,35,42
    elif hit(point,WIFI):
        tone=MINT if desk and desk.status=='已连接' else PALE
        cx,cy,symbol,accent,bg,r,size=878,74,'wifi',tone,None,30,39
    else:
        index=next((i for i,box in enumerate(CARDS) if hit(point,box)),None)
        if index is None:return
        x,y,_,_=CARDS_DRAW[index]
        symbol,accent=DOCK[index]
        bg=desk._dock_color() if desk else BG
        cx,cy,r,size=x+56,y+70,43,62
    if bg or overlay:
        base=Image.new('RGBA' if overlay else 'RGB',(2*r,2*r),bg or 0)
    else:
        base=wallpaper(bool(desk and desk.night)).crop((cx-r,cy-r,cx+r,cy+r))
    rgb=ImageColor.getrgb(accent)
    def icon_frame(amount):
        im=base.copy()
        if amount:
            radius=r-round(4*amount)
            fill=tuple(round(a+(b-a)*amount*.25) for a,b in zip(ImageColor.getrgb(bg or DARK),rgb))
            ImageDraw.Draw(im).ellipse((r-radius,r-radius,r+radius,r+radius),fill)
        icon(im,symbol,accent,r,r,size-round(size*.17*amount))
        tile(im,cx-r,cy-r)
    if returning:
        tween(wait,6,lambda t:icon_frame(1-t))
        icon_frame(0)
    else:
        tween(wait,3,lambda t:icon_frame(.25+.75*t))
        icon_frame(1)


def run_app(desk,action,lock=None):
    if isinstance(action,bytes):
        if not desk.music.command(action):desk.notice('暂时无法控制音乐，请重新打开播放器')
        return
    if action=='wifi':
        import muse,wifi_ui,wifi_local
        wifi_ui.run(muse.taps(),muse.show,muse.face,wifi_local,return_to='桌面')
        return
    if action=='camera':
        if desk.direct and lock is not None:
            import miloco_local
            miloco_local.run(lock,desk.music if desk.music.channel else None)
        elif not desk.camera:desk.notice('请先连接 Miloco 预览网关')
        return
    if action=='timer':desk.page='timer';return
    if action in ('muse','compose') and desk.music.state:
        if not desk.music.command(b'q'):
            desk.notice('无法暂停音乐，请先退出音乐再打开 Muse')
            return
    name,cmd={'muse':('Muse',[sys.executable,'-B',str(BASE/'muse.py')]),
              'music':('Apple Music',[str(BASE/'apple-music')]),
              'compose':('Muse',[sys.executable,'-B',str(BASE/'muse.py'),'--compose'])}[action]
    if action!='music' and hasattr(desk,'muse'):
        status=desk.muse.launch(action)
        if status is not None:
            if status:desk.notice('Muse 暂时无法打开')
            return
    if action!='music' or desk.music.channel is None:
        im=Image.new('RGB',(SW,SH),BG)
        pen=ImageDraw.Draw(im)
        icon(im,'music' if action=='music' else 'chat',ROSE if action=='music' else MINT,640,333,108)
        label(pen,640,456,'正在打开 '+name,36,WHITE,'b','mm')
        display(im)
    if action=='music':rc=desk.music.foreground(cmd[0])
    else:rc=subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode
    if rc:
        errors={11:'请先连接 Wi-Fi',12:'音频设备暂时不可用',13:'本机浏览器组件不完整',14:'本机音乐账户不可用'}
        desk.notice(errors.get(rc,name+' 暂时无法打开') if action=='music' else name+' 暂时无法打开')


def run():
    if Path('/sys/class/graphics/fb0/virtual_size').read_text().strip()!='800,1280' or integer(Path('/sys/class/graphics/fb0/stride'))!=3200:
        raise RuntimeError('unexpected panel')
    os.umask(0o077)
    import panel_layers
    screen=panel_layers.Panel()
    desk=Desk()
    desk.muse=MuseSeat()
    inp=Input()
    last=until=return_point=None
    def interrupt(timeout):
        return inp.interrupt(timeout,desk.music.channel)
    # Keep USB video and calibration exclusive while they own the panel.
    with DISPLAY.open('a+b') as lock:
        while True:
            if desk.volume_due is not None:desk.save_volume(time.monotonic())
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                last=return_point=None;desk.page='home';desk.simple=False
                inp.wait()
                continue
            try:
                if last is None:inp.reopen()
                now=time.monotonic()
                ts=time.time()
                if desk.music.poll() and desk.page=='home' and not desk.simple:
                    desk.notice('后台播放已中断，请重新打开 Apple Music')
                    until=now+5
                if now-desk.last>2:desk.refresh()
                if until and now>=until:
                    desk.page='home';until=None
                if desk.deadline>0 and ts>=desk.deadline and desk.page=='home' and not getattr(desk,'seen',False):
                    desk.page='timer';desk.simple=False;desk.seen=True;until=None
                if not desk.deadline or desk.deadline>ts:desk.seen=False
                last=desk.present(screen,ts,force=last is None,wait=interrupt)
                if return_point:
                    if desk.page=='home' and not desk.simple:
                        try:feedback(return_point,desk,screen.enabled,interrupt,True)
                        except OSError:last=desk.present(screen,ts,force=True)
                    return_point=None
            finally:
                if desk.page=='home' and not desk.simple:fcntl.flock(lock,fcntl.LOCK_UN)
            point=inp.wait(desk.music.channel,.045 if desk.preparing else .25)
            if not point:
                if desk.page=='home' and not desk.simple:
                    desk.muse.warm(time.monotonic())
                    desk.warm_sheet()
                continue
            desk.preparing=None
            if desk.page=='home' and not desk.simple and hit(point,CARDS[1]) and busy(WATCH):
                # Give the USB camera watcher first access to the display lock.
                time.sleep(.2)
                continue
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                last=None;continue
            home=desk.page=='home' and not desk.simple
            if not inp.dragging and desk.page=='settings' and hit(point,TRACK):
                inp.sliding=level_at(point[0])
            action=desk.action(point,time.time(),inp.dragging)
            if action=='camera' and busy(WATCH):
                fcntl.flock(lock,fcntl.LOCK_UN)
                time.sleep(.2)
            elif home and desk.page in ('timer','settings'):
                try:feedback(point,desk,screen.enabled,interrupt)
                except OSError:pass
            elif action:
                if home and action in ('muse','compose','music','camera','wifi'):
                    desk.drop_sheets()
                    return_point=point
                    try:feedback(point,desk,screen.enabled,interrupt)
                    except OSError:pass
                if action==b'x':
                    try:_music_press(action,desk.music.state,interrupt)
                    except OSError:pass
                try:run_app(desk,action,lock)
                except (OSError,ValueError,ImportError):desk.notice('操作未完成，请稍后重试')
                if isinstance(action,bytes) and action!=b'x' and desk.page=='home' and desk.music.state:
                    try:_music_press(action,desk.music.state,interrupt)
                    except OSError:last=None
                desk.refresh()
                if not isinstance(action,bytes) or action==b'x':last=None
            until=time.monotonic()+5 if desk.page=='message' else None


if __name__=='__main__':
    run()
