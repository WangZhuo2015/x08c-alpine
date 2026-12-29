"""Generate the 800x1280 X08C Linux framebuffer for the USB console."""
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
import gzip
import sys

def text(x,y,value,size,bold=False,color='#ecfbff'):
    font='Arial Bold.ttf' if bold else 'Arial.ttf'
    face=ImageFont.truetype('/System/Library/Fonts/Supplemental/'+font,size)
    d.text((x,y),value,font=face,fill=color,anchor='la')

im=Image.new('RGB',(1280,800),'#0a1826')
d=ImageDraw.Draw(im)
for y in range(550):
    d.line((0,y,1280,y),fill=(10+y//36,24+y//16,38+y//12))
d.ellipse((858,115,1042,299),fill='#f6cb8c')
d.polygon([(0,450),(257,337),(367,376),(575,270),(660,315),(810,196),(947,331),(1080,257),(1280,375),(1280,550),(0,550)],fill='#38667a')
d.polygon([(680,302),(810,196),(921,305),(816,241),(791,262),(778,248)],fill='#afd8d8')
d.polygon([(0,494),(380,339),(585,437),(790,305),(895,350),(1120,182),(1280,305),(1280,550),(0,550)],fill='#22475e')
d.polygon([(1020,257),(1120,182),(1210,252),(1129,212),(1112,234),(1101,221)],fill='#79a8b7')
d.polygon([(0,403),(278,475),(425,416),(625,473),(1040,335),(1180,384),(1280,355),(1280,570),(0,570)],fill='#15344b')
d.polygon([(0,486),(290,517),(567,466),(875,533),(1280,421),(1280,579),(0,579)],fill='#0a1826')
d.ellipse((126,107,139,120),fill='#75e5bb')
text(155,99,'REDMI    /    X08C',22,True,'#91cdc8')
text(120,169,'Alpine Linux',82,True)
arch = sys.argv[3] if len(sys.argv) > 3 else 'ARMv7'
assert arch in ('ARMv7', 'ARM64')
text(126,283,f'3.25.1     /     {arch}     /     Slot A',27,False,'#b8dce3')
text(125,566,'USB console',32,True)
text(895,574,sys.argv[1],22,False,'#91cdc8')
text(125,685,'Connect via USB serial at 115200 baud to sign in.',24,False,'#b8dce3')
d.rounded_rectangle((125,637,1135,642),2,fill='#75e5bb')
# With the speaker grille below the LCD, logical (x, y) maps to (y, 1279-x).
raw=im.transpose(Image.Transpose.ROTATE_90).convert('RGBA').tobytes()
Path(sys.argv[2]).write_bytes(gzip.compress(raw,mtime=0))
