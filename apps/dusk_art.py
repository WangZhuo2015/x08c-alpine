"""Draw the offline Twilight lake wallpaper at build time. No downloaded imagery."""
import math,random,sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

def render(output):
    r=random.Random(7150)
    rng=np.random.default_rng(159)
    w,h=1280,800
    horizon=458
    def color(text):
        return np.array(list(bytes.fromhex(text)),dtype=np.float32)
    def ramp(stops,z):
        xp,c=zip(*stops)
        return np.stack([np.interp(z,xp,part) for part in zip(*map(color,c))],axis=-1)
    y,x=np.mgrid[0:800,0:1280].astype(np.float32)
    def glow(x0,y0,dx,dy):
        return np.exp(-((x-x0)/dx)**2-((y-y0)/dy)**2)
    sky=ramp([(0,'0f193a'),(125,'243966'),(270,'686398'),(367,'ef8e89'),(455,'ffcb87')],y)
    sky+=glow(974,350,342,213)[:,:,None]*[74,46,7]
    sky+=glow(973,317,115,111)[:,:,None]*[42,27,14]
    sky+=glow(470,147,460,255)[:,:,None]*[4,1,15]
    sky*=1-glow(60,223,620,300)[:,:,None]*[.68,.52,.37]
    def image(arr):return Image.fromarray(np.uint8(np.clip(arr,0,255)))
    im=image(sky)
    d=ImageDraw.Draw(im,'RGBA')
    for _ in range(290):
        xx,yy=r.randrange(w),r.randrange(300)
        rad=r.choices([0,1,2],[52,46,2])[0]
        a=r.randint(58,239)*(330-yy)//330
        d.ellipse((xx-rad,yy-rad,xx+rad,yy+rad),fill=(241,229,205,a))
    for xx,yy in [(653,165),(1162,207),(396,90),(86,151),(830,68)]:
        d.line((xx-4,yy,xx+4,yy),fill=(249,245,230,127))
        d.line((xx,yy-4,xx,yy+4),fill=(249,245,230,156))
    for i in range(2):
        xx0,yy0=[(745,102),(1130,158)][i]
        for j in range(84):
            a=round(190*(1-j/84)**2)
            d.line((xx0+j,yy0-j*.41,xx0+j+1,yy0-(j+1)*.41),fill=(255,240,210,a))
    cx,cy,rad=961,316,82
    disc=ramp([(0,'fff8ca'),(163,'ffcd84')],np.arange(rad*2))
    disc=image(np.repeat(disc[:,None,:],2*rad,axis=1))
    m=Image.new('L',disc.size)
    ImageDraw.Draw(m).ellipse((0,0,rad*2-1,rad*2-1),fill=255)
    im.paste(disc,(cx-rad,cy-rad),m)
    for x0,y0,l in [(880,262,93),(998,305,168),(1195,250,100),(796,334,160),(672,278,83),(488,325,240),(1080,235,170)]:
        for _ in range(11):
            a=x0+r.randint(-l//2,l//2);b=y0+r.randint(-3,3)
            d.ellipse((a,b,a+r.randrange(13,l),b+r.randrange(1,5)),fill=(255,206,167,r.randrange(6,31)))
    def ridge(points,shade,rough,bottom,trees=0):
        line=np.interp(np.arange(w),*zip(*points))
        for f,k in [(60,.65),(19,.32),(6,.12),(2,.06)]:
            xi=np.arange(0,w+f,f);line+=rough*k*np.interp(np.arange(w),xi,rng.normal(0,1,len(xi)))
        line=line.round().astype(int)
        pen=ImageDraw.Draw(im)
        pen.polygon([(i,int(v)) for i,v in enumerate(line)]+[(1279,bottom),(0,bottom)],fill=shade)
        if trees:
            for i in range(0,w,r.choice((2,3))):
                if line[i]>=bottom-1:continue
                ht=r.randint(2,trees)
                pen.polygon([(i-ht*.22,line[i]+3),(i,line[i]-ht),(i+ht*.22,line[i]+4)],fill=shade)
    ridge([(0,305),(188,355),(362,405),(481,371),(569,414),(652,362),(702,390),(835,342),(896,366),(986,381),(1165,292),(1280,332)],'#98607c',13,horizon)
    ridge([(0,314),(188,387),(351,403),(534,373),(648,418),(811,379),(893,420),(998,386),(1099,365),(1250,300),(1280,290)],'#664e75',12,horizon)
    ridge([(0,327),(156,392),(262,364),(350,404),(573,419),(633,409),(819,450),(1010,398),(1098,399),(1279,320)],'#423c62',11,horizon,5)
    ridge([(0,332),(209,395),(287,388),(440,437),(685,463),(801,510),(900,451),(974,448),(1115,393),(1280,382)],'#262d52',6,horizon,9)
    arr=np.asarray(im).astype(float)
    yy,xx=np.mgrid[0:h-horizon,0:w]
    waves=rng.normal(size=xx.shape)*2
    for i in range(3):waves=(waves+np.roll(waves,1,axis=1))*.5
    ref=arr[(horizon-1-yy*1.4+waves*(1+yy/15)).astype(int).clip(0,horizon-1),xx]
    water=ramp([(0,'eb9989'),(48,'a16685'),(120,'52557d'),(240,'14213f')],yy)
    water=.55*water+.45*ref
    water+=np.exp(-((xx-cx)/(31+.44*yy))**2-yy/114)[:,:,None]*[123,78,16]
    arr[horizon:]=water
    im=image(arr)
    d=ImageDraw.Draw(im,'RGBA')
    for _ in range(1240):
        j=r.random()**2*210
        xx=r.gauss(cx,16+j*.38) if _<750 else r.randrange(0,w)
        yy=horizon+j
        d.line((xx,yy,xx+r.uniform(3,18+j/6),yy),fill=(255,219,151,round((1-j/240)*r.randrange(20,180 if _<750 else 46))))
    ridge([(0,351),(150,422),(282,437),(400,484),(618,526),(810,595),(1050,610),(1230,484),(1280,424)],'#182440',8,810,12)
    # Two pine-clad outcrops frame the open water.
    def pine(x0,base,h0,shade):
        top=base-h0
        pen=ImageDraw.Draw(im)
        pen.line((x0,top,x0,base),fill=shade,width=max(1,int(h0/55)))
        for k in range(1,42):
            y0=top+h0*.022*k
            for side in (-1,1):
                length=h0*r.uniform(.08,.195)*(k/43)**.78
                tip=x0+side*length
                pts=[(x0,y0-h0*.06),(tip,y0+h0*.064)]
                for j in range(8):
                    pts.append((tip+(x0-tip)*j/8,y0+h0*r.uniform(.04,.09)))
                pen.polygon(pts,fill=shade)
    for _ in range(75):
        i=r.randrange(325)
        pine(i,467+i*.29,int(r.uniform(16,109)*(1-i/390)),'#182440')
    for _ in range(90):
        i=r.randrange(1120,1280)
        pine(i,613-(i-1120)*.64,int(r.uniform(20,158)*(i-1080)/185),'#182440')
    for i,y0,k in [(18,519,183),(63,550,155),(118,534,101),(1265,517,227),(1215,534,156),(1166,577,98)]:
        pine(i,y0,k,'#101b34')
    ridge([(0,454),(178,534),(350,585),(610,622),(873,667),(1100,602),(1280,467)],'#101b34',9,801,5)
    # Small sailboat and birds give a sense of scale.
    d=ImageDraw.Draw(im,'RGBA')
    d.polygon([(801,507),(850,507),(843,513),(810,513)],fill='#262845')
    d.line((825,464,825,507),fill='#272343',width=2)
    d.polygon([(822,470),(822,503),(802,503)],fill='#2e2b4d')
    d.polygon([(828,478),(828,503),(843,503)],fill='#ffcd9a')
    for i in range(7):
        d.line((807+i*3,515+3*i,842-r.randrange(0,10),515+3*i),fill=(40,39,76,97-10*i))
    for i,j,l in [(790,263,12),(813,243,9),(783,227,6),(846,249,6),(746,272,8)]:
        d.line((i-l,j-3,i-5,j-3,i,j,i+4,j-5,i+l,j-7),fill='#393556',width=2)
    arr=np.asarray(im).astype(float)
    k=np.clip((y-494)/250,0,1)[:,:,None]
    arr=arr*(1-k)+np.array([11,18,37])*k
    arr+=rng.normal(0,1.1,(800,1280,1))
    image(arr).save(output,quality=95,subsampling=0,optimize=True)

if __name__=='__main__':
    render(Path(sys.argv[1]))
