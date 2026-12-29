"""Build X08C Twilight assets and read-only USB pages. Use the local Mac fonts."""
import sys, os, json, math, random, struct, itertools
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
W,H=1280,800
fontpath='/System/Library/Fonts/'
def face(size,bold=False,latin=False):
    if latin: return ImageFont.truetype(fontpath+'Supplemental/Arial'+(' Bold' if bold else '')+'.ttf',size)
    return ImageFont.truetype(fontpath+'STHeiti '+('Medium' if bold else 'Light')+'.ttc',size)
def label(d,x,y,text,size,fill='#f8f9ff',bold=False,latin=False):
    d.text((x,y),text,font=face(size,bold,latin),fill=fill,anchor='lm')
def skyline():
    im=Image.new('RGB',(W,H));d=ImageDraw.Draw(im)
    stops=[(0,(15,22,52)),(225,(61,68,114)),(420,(203,109,107)),(505,(254,177,119)),(800,(17,26,53))]
    for (y,a),(e,b) in zip(stops,stops[1:]):
        for v in range(y,e):
            color=tuple(round(i+(j-i)*(v-y)/(e-y)) for i,j in zip(a,b))
            d.line((0,v,W,v),color)
    rng=random.Random(12)
    for i in range(160):
        x,y=rng.randrange(W),rng.randrange(310)
        d.point((x,y),fill=rng.choice(['#b5bad9','#787fa1','#a8a6ba']))
    d.ellipse((850,194,1058,402),fill='#ffdfac')
    for level,shade in enumerate(['#8e5871','#5b476c','#39375c','#242945','#141c36']):
        offset=level*62
        pts=[(0,H)]
        for x in range(0,W+8,8):
            y=428+level*42+43*math.sin((x+offset)/96)+12*math.sin((x-offset)/32)-110*math.exp(-((x-1130+30*level)/310)**2)+rng.randint(-6,6)
            pts.append((x,round(y)))
        d.polygon(pts+[(W,H)],fill=shade)
    shade=Image.new('RGBA',(W,H));g=ImageDraw.Draw(shade)
    for x in range(750):g.line((x,0,x,H),fill=(14,21,46,int(168*(1-x/750)**.8)))
    im.paste(shade,mask=shade)
    d=ImageDraw.Draw(im)
    for i,h in enumerate([10,24,36,20,11]):d.rounded_rectangle((85+i*9,87-h//2,90+i*9,87+h//2),3,fill='#ffbf99')
    label(d,148,88,'暮光',34,bold=True)
    label(d,252,88,'TWILIGHT',19,'#cfcee5',True,True)
    label(d,1022,88,'X08C   /   ARM64',22,'#e6e6f4',True,True)
    for x,w,title,sub in [(72,248,'Muse','本机记录'),(340,248,'摄像头','Miloco'),(608,282,'Apple Music','本机播放'),(910,298,'计时器','')]:
        d.rounded_rectangle((x,626,x+w,736),26,fill='#242e4c',outline='#48516a',width=1)
        if sub:
            label(d,x+28,663,title,29,bold=True)
            label(d,x+28,704,sub,20,'#b2bbd3')
        else:label(d,x+18,681,title,20,'#ffc99b')
    return im
def rotated(im):return im.transpose(Image.Transpose.ROTATE_90).convert('RGBA')
def digits(path,w,h,size):
    with path.open('wb') as out:
        for ch in '0123456789:-':
            im=Image.new('L',(w,h));d=ImageDraw.Draw(im);f=face(size,False,True)
            a,b,r,e=d.textbbox((0,0),ch,font=f)
            x=(w//2 if ch==':' else w)-(r-a)
            d.text((x//2-a,(h-(e-b))//2-b),ch,font=f,fill=255);out.write(im.tobytes())
def assets(folder):
    with (folder/'labels.raw').open('wb') as fp:
        for text in ['请依次轻点亮起的圆点','触摸校准完成','请在 Mac 打开「音响应用」的摄像头触控','', '5 分钟','15 分钟','25 分钟','45 分钟','60 分钟','取消计时',
                     'Apple Music  ·  本机播放','音响尚未联网','未检测到本机音频输出',
                     '尚未安装本机浏览器和图形会话','尚未配置本机音乐用户','本机浏览器启动失败',
                     '轻点屏幕返回暮光','music.apple.com','正在打开 Muse…','Muse 启动失败，轻点返回',
                     '画面暂停，正在恢复直播…']:
            m=Image.new('L',(640,56))
            ImageDraw.Draw(m).text((320,28),text,font=face(28,True),anchor='mm',fill=255)
            fp.write(m.tobytes())
    (folder/'clock.rgba').write_bytes(rotated(skyline()).tobytes())
    digits(folder/'digits.raw',116,166,198)
    digits(folder/'small.raw',38,52,56)
def ui(title,subtitle):
    im=Image.new('RGB',(W,H),'#10182d'); d=ImageDraw.Draw(im)
    d.rounded_rectangle((66,61,76,107),5,fill='#ffb789')
    label(d,102,85,title,38,bold=True)
    label(d,844,87,subtitle,23,'#b2bbd3')
    d.line((66,143,1214,143),fill='#30405a')
    return im,d
def wrap(s,width):
    f=face(29);lines=[];line=''
    for ch in s[:8192]:
        if ch=='\n' or f.getlength(line+ch)>width:
            lines.append(line);line=''
        if ch!='\n':line+=ch
    return lines+[line]
def chat_pages(payload,lazy=False):
    root=payload.get('result',payload)
    events=root['chat_events']
    rows=[]
    for m in events:
        if not isinstance(m,dict):continue
        role=m.get('role')
        if role not in ('assistant','user') or m.get('hidden') or m.get('recipient')=='commentary':continue
        if m.get('event_name')!='message.'+role or m.get('visibility')!='public' or m.get('transcript_surface')!='main_chat' or m.get('display_text_ready') is not True:continue
        text=m.get('display_text')
        if isinstance(text,str) and text.strip():rows.append((role,text))
    groups=[[]];total=0
    for role,text in rows[-40:]:
        lines=wrap(text,780)
        for i in range(0,len(lines),9):
            block=lines[i:i+9];h=50+44*len(block)
            if total+h>570:groups.append([]);total=0
            groups[-1].append((role,block,h));total+=h
    if not rows:return [ui('Muse','暂无可显示的公开消息')[0]]
    def render(i):
        group=groups[i]
        im,d=ui('Muse',f'顶部返回    /    {i+1}  ·  {len(groups)}')
        y=182
        for role,lines,h in group:
            user=role=='user'
            w=max(168,round(max(face(29).getlength(l) for l in lines))+62)
            x=W-70-w if user else 70
            d.rounded_rectangle((x,y,x+w,y+h-18),23,fill='#394f76' if user else '#212d46')
            for j,line in enumerate(lines):label(d,x+28,y+38+j*44,line,29)
            y+=h
        return im
    class PageList:
        def __len__(self):return len(groups)
        def __getitem__(self,i):return render(i)
    return PageList() if lazy else [render(i) for i in range(len(groups))]
def chooser(title,hint,choices):
    im,d=ui(title,'轻点顶部返回')
    label(d,94,245,hint,31,'#c4cde4')
    for i,text in enumerate(choices):
        x=94+i*562
        d.rounded_rectangle((x,347,x+530,565),28,fill='#273754',outline='#51688b',width=2)
        d.text((x+265,456),text,font=face(34,True),anchor='mm',fill='#fff3e9')
    return im
def pack(im):
    import numpy as np
    px=np.frombuffer(rotated(im).tobytes(),dtype='<u4')
    edges=np.r_[0,np.flatnonzero(px[1:]!=px[:-1])+1,len(px)]
    runs=np.column_stack((np.diff(edges),px[edges[:-1]])).astype('<u4')
    return struct.pack('<I',len(runs))+runs.tobytes()
if __name__=='__main__':assets(Path(sys.argv[1]))
