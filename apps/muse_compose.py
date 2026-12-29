"""Local Muse touchscreen editor. Only the caller can submit a message."""
from contextlib import contextmanager
from functools import lru_cache
import json
import os
import select
import subprocess
import sys
import tempfile

LIMIT = 1000
# Also loaded by path in Apple Music's isolated interpreter. Keep these
# twilight_ui colours local and leave Pillow out of the dictionary worker.
BG, CARD, KEY, DIVIDER = '#080F1D', '#101B2D', '#1B2B43', '#293D55'
FG, MUTED, MINT, ICE = '#F5F8FF', '#A1B4CD', '#91E6D2', '#A9CFFF'
APRICOT, INK, ROSE = '#FFC298', '#0A1A28', '#FF929E'
DIM = '#607590'


class Pinyin:
    """One libpinyin context, private temporary model, no training or save."""
    def __init__(self, folder):
        from ctypes import CDLL, c_void_p as ptr, c_char_p as string, c_uint, c_int, c_bool, c_size_t, POINTER
        lib = self.lib = CDLL('/usr/lib/libpinyin.so.15')
        def bind(name, result, *args):
            fn = getattr(lib, 'pinyin_'+name)
            fn.restype, fn.argtypes = result, list(args)
            return fn
        init = bind('init',ptr,string,string)
        options = bind('set_options',c_bool,ptr,c_uint)
        alloc = bind('alloc_instance',ptr,ptr)
        self.reset = bind('reset',c_bool,ptr)
        self.parse = bind('parse_more_full_pinyins',c_size_t,ptr,string)
        self.sentence = bind('guess_sentence',c_bool,ptr)
        self.guess = bind('guess_candidates',c_bool,ptr,c_size_t,c_uint)
        self.count = bind('get_n_candidate',c_bool,ptr,POINTER(c_uint))
        self.get = bind('get_candidate',c_bool,ptr,c_uint,POINTER(ptr))
        self.word = bind('get_candidate_string',c_bool,ptr,ptr,POINTER(string))
        self.choose = bind('choose_candidate',c_int,ptr,c_size_t,ptr)
        self.free = bind('free_instance',None,ptr)
        self.fini = bind('fini',None,ptr)
        self.context = init(b'/usr/lib/libpinyin/data',os.fsencode(folder))
        if not self.context:raise RuntimeError('pinyin init')
        options(self.context,0)
        self.instance = alloc(self.context)
        if not self.instance:raise RuntimeError('pinyin instance')
        self.candidates = []

    def query(self, raw):
        from ctypes import c_uint, c_void_p, c_char_p, byref
        ins = self.instance
        self.reset(ins)
        self.candidates.clear()
        self.used = self.parse(ins,raw.encode('ascii'))
        if not self.used:return []
        self.sentence(ins)
        # No longer completions. Order by phrase length, then frequency.
        self.guess(ins,0,0x02 | 0x04 | 0x10)
        count = c_uint()
        self.count(ins,byref(count))
        words = []
        for i in range(min(count.value,150)):
            cand, word = c_void_p(),c_char_p()
            if not self.get(ins,i,byref(cand)) or not cand:continue
            if not self.word(ins,cand,byref(word)) or not word.value:continue
            value = word.value.decode()
            if value not in words:
                words.append(value)
                self.candidates.append(cand)
        return words

    def commit(self, i):
        used = self.choose(self.instance,0,self.candidates[i])
        if not 0<used<=self.used:raise ValueError()
        return used

    def close(self):
        self.free(self.instance)
        self.fini(self.context)


def worker(folder):
    engine = Pinyin(folder)
    try:
        for line in sys.stdin:
            arg = json.loads(line)
            result = engine.commit(arg) if isinstance(arg,int) else engine.query(arg)
            print(json.dumps(result,ensure_ascii=False),flush=True)
    finally:
        engine.close()


@contextmanager
def keyboard():
    # A broken native dictionary should leave the editor and draft usable.
    with tempfile.TemporaryDirectory(prefix='muse-ime-') as folder:
        with subprocess.Popen([sys.executable,'-B',__file__,'--worker',folder],
                              stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as child:
            def request(value):
                child.stdin.write(json.dumps(value).encode()+b'\n')
                child.stdin.flush()
                if not select.select([child.stdout],[],[],3)[0]:
                    raise TimeoutError()
                return json.loads(child.stdout.readline())
            try:
                yield request
            finally:
                try:child.stdin.close()
                except OSError:pass
                try:child.wait(.5)
                except subprocess.TimeoutExpired:child.kill()


def selftest():
    with keyboard() as ask:
        for spelling, target in [('nihao','你好'),('zhongguo','中国')]:
            words = ask(spelling)
            assert target in words
            assert ask(words.index(target)) == len(spelling)
        assert ask('nihao')
        assert ask(ask('nihao').index('你')) == 2
    print('PASS offline libpinyin full phrase and prefix selection')


if __name__=='__main__':
    if sys.argv[1:]==['--test']:selftest()
    elif len(sys.argv)==3 and sys.argv[1]=='--worker':worker(sys.argv[2])
    else:sys.exit(2)


@lru_cache(maxsize=1)
def sky():
    """A quiet strip of colour, fading to the body at the redraw boundary."""
    from PIL import Image, ImageColor
    strip = Image.new('RGB', (6, 3))
    strip.putdata([ImageColor.getrgb(c) for c in (
        '#10223A', '#12323F', '#152740', '#202442', '#322433', '#221C2B',
        '#0C192C', '#0E202E', '#101C31', '#131A2F', '#201B2A', '#151622',
        BG, BG, BG, BG, BG, BG)])
    return strip.resize((1280, 106), Image.Resampling.BILINEAR)


@lru_cache(maxsize=16)
def _ends(h, radius):
    # Supersample just the ends, even for a full-width writing surface.
    from PIL import Image, ImageDraw
    w = 2*radius+4
    mask = Image.new('L', (w*3, h*3))
    ImageDraw.Draw(mask).rounded_rectangle((0,0,w*3-1,h*3-1), radius*3, fill=255)
    mask = mask.resize((w,h), Image.Resampling.LANCZOS)
    return mask.crop((0,0,radius,h)),mask.crop((w-radius,0,w,h))


def surface(d, box, fill, radius=13):
    x,y,r,b = box
    left,right = _ends(b-y+1,radius)
    d.bitmap((x,y),left,fill)
    d.rectangle((x+radius,y,r-radius,b),fill)
    d.bitmap((r-radius+1,y),right,fill)


@lru_cache(maxsize=24)
def _mark(name, size):
    from PIL import Image, ImageDraw
    mask = Image.new('L',(144,144))
    d = ImageDraw.Draw(mask)
    def path(*points):
        d.line([v*4 for v in points], fill=255, width=11, joint='curve')
        for x,y in zip(points[::2],points[1::2]):
            d.ellipse((4*x-5,4*y-5,4*x+5,4*y+5), fill=255)
    if name in ('left','right','up','down'):
        path(22,9,13,18,22,27)
        mask = mask.rotate({'left':0,'right':180,'up':270,'down':90}[name])
    elif name=='erase':
        path(2,18,11,7,33,7,33,29,11,29,2,18)
        path(17,14,25,22)
        path(17,22,25,14)
    elif name=='voice':
        d.rounded_rectangle((52,9,92,85),20,outline=255,width=11)
        d.arc((32,25,112,109),0,180,255,11)
        path(18,27,18,33)
        path(13,33,23,33)
    elif name=='search':
        d.ellipse((14,14,105,105),outline=255,width=12)
        path(23,23,32,32)
    elif name=='send':
        path(18,31,18,5)
        path(6,17,18,5,30,17)
    elif name=='return':
        path(32,8,32,21,5,21)
        path(12,14,5,21,12,28)
    elif name=='check':
        path(5,19,14,27,31,9)
    elif name=='refresh':
        d.arc((19,19,125,125),-12,312,255,12)
        path(28,4,28,12,20,12)
    return mask.resize((size,size), Image.Resampling.LANCZOS)


def mark(d, name, x, y, color, size=32):
    d.bitmap((x-size//2,y-size//2), _mark(name,size), color)


@lru_cache(maxsize=4)
def _latin(size):
    from PIL import ImageFont
    try:
        return ImageFont.truetype('/usr/share/fonts/opensans/OpenSans-SemiBold.ttf',
                                  size, layout_engine=ImageFont.Layout.BASIC)
    except OSError:
        return None


def key_label(d, face, x, y, text, size, ink):
    # Full-width punctuation often has most of its advance on one side.
    font = (_latin(size) if text.isascii() else None) or face(size)
    if len(text)==1 and not text.isalnum() and text!='_':
        box = font.getmask(text).getbbox()
        if box:
            l,t,_,_ = font.getbbox(text)
            d.text((x-l-(box[0]+box[2])//2,y-t-(box[1]+box[3])//2),
                   text, font=font, fill=ink)
            return
    d.text((x,y),text,font=font,fill=ink,anchor='mm')


class Editor:
    def __init__(self, face, ask, initial='', hint='', voice=False, music=False, search=False):
        self.face, self.ask = face,ask
        self.text, self.cursor = initial,len(initial)
        self.hint, self.voice = hint,voice
        self.music = music
        self.search = search
        self.mode = 'zh'
        self.shift = False
        self.raw = ''
        self.words = []
        self.page = 0
        self.first = 0
        self.follow = True
        self.keys = {}
        self.rows = []
        self.layout = None
        self.header = None
        self.previous = None
        self.accent = ICE if search else ROSE if music else MINT
        self.measure = lru_cache(maxsize=1024)(face(31).getlength)
        # Lifetime is one editor. Never retain input or candidates across sessions.
        @lru_cache(maxsize=48)
        def cap(w,h,text,color,ink,size):
            from PIL import Image,ImageDraw
            im=Image.new('RGB',(w,h),BG)
            pen=ImageDraw.Draw(im)
            surface(pen,(0,0,w-1,h-1),color)
            key_label(pen,face,w//2,h//2,text,size,ink)
            return im
        self.cap=cap

    def preedit(self, raw):
        self.raw = raw
        self.page = 0
        self.words = self.ask(raw) if raw else []

    def insert(self, value):
        if len(self.text)+len(value)>LIMIT:
            self.hint = '最多 1000 字，请先删减'
            return False
        pos = self.cursor
        self.text = self.text[:pos]+value+self.text[pos:]
        self.cursor += len(value)
        self.follow = True
        return True

    def choose(self, index):
        word = self.words[index]
        if len(self.text)+len(word)>LIMIT:
            self.hint = '最多 1000 字，请先删减'
            return
        used = self.ask(index)
        self.insert(word)
        self.preedit(self.raw[used:].lstrip("'"))

    def select(self, key):
        self.hint = ''
        if key=='backspace':
            if self.raw:self.preedit(self.raw[:-1])
            elif self.cursor:
                self.text = self.text[:self.cursor-1]+self.text[self.cursor:]
                self.cursor -= 1
                self.follow = True
        elif key=='before':self.page=max(0,self.page-1)
        elif key=='after':self.page=min(max(0,(len(self.words)-1)//6),self.page+1)
        elif key=='literal':
            if self.insert(self.raw):self.preedit('')
        elif isinstance(key,int):self.choose(key)
        elif key=='up' or key=='down':
            self.follow = False
            self.first=max(0,min(len(self.rows)-3,self.first+(-3 if key=='up' else 3)))
        elif key=='space' and self.words:self.choose(self.page*6)
        elif self.mode=='zh' and len(key)==1 and ('a'<=key<='z' or key=="'"):
            if len(self.raw)>=28:
                self.hint='拼音已满，请选词或退格修改' if self.words else '拼音已满，请退格或点「原文」'
            elif key=="'" and (not self.raw or self.raw.endswith("'")):return
            else:self.preedit(self.raw+key)
        elif self.raw:self.hint='请先选词，或点「原文」'
        elif key in ('left','right'):
            self.cursor = max(0,min(len(self.text),self.cursor+(-1 if key=='left' else 1)))
            self.follow = True
        elif key in ('zh','en','symbols'):
            self.mode = key
            self.shift = False
        elif key=='shift':self.shift=not self.shift
        elif key=='space':self.insert(' ')
        elif key=='newline':self.insert('\n')
        elif len(key)==1:self.insert(key)

    def wrap(self):
        rows=[]
        start=width=0
        for i,ch in enumerate(self.text):
            if ch=='\n':
                rows.append((start,i))
                start,width=i+1,0
                continue
            advance=self.measure(ch)
            if width+advance>995:
                rows.append((start,i))
                start,width=i,0
            width+=advance
        rows.append((start,len(self.text)))
        self.rows=rows
        self.line=max(i for i,(a,b) in enumerate(rows) if a<=self.cursor)
        if self.follow:self.first=min(self.line,max(self.first,self.line-2))
        self.first=max(0,min(len(rows)-3,self.first))

    def place(self,x,y):
        line=self.first+min(2,max(0,(y-123)//44))
        if line>=len(self.rows):return
        a,b=self.rows[line]
        u=72
        self.cursor=b
        for i in range(a,b):
            advance=self.measure(self.text[i])
            if x<u+advance/2:
                self.cursor=i
                break
            u+=advance
        self.follow=True

    def button(self,im,box,key,text,color=KEY,ink=FG,size=28):
        self.keys[key]=box
        l,t,r,b=box
        im.paste(self.cap(r-l+1,b-t+1,text,color,ink,size),(l,t))

    def board(self):
        from PIL import Image
        if self.layout==(self.mode,self.shift):
            return self.base.copy(),self.static.copy()
        self.keys={}
        im=Image.new('RGB',(1280,800),BG)
        if self.mode=='symbols':
            rows=['1234567890','!@#$%^&*()','-_=+[]{}<>'] if not self.shift else [
                '~\x60|\\/:;"\'?',',.，。！？、：；…','（）《》“”【】·—']
        else:
            rows=['qwertyuiop','asdfghjkl','zxcvbnm']
            if self.shift:rows=[row.upper() for row in rows]
        for row,letters in enumerate(rows):
            y=418+row*92
            for i,c in enumerate(letters):
                x=40+(10-len(letters))*60+120*i
                self.button(im,(x,y,x+110,y+81),c,c,size=33)
        if self.mode!='symbols':
            if self.mode=='zh':self.button(im,(40,602,208,683),"'","分音  '",CARD,ICE,25)
            else:self.button(im,(40,602,208,683),'shift','小写' if self.shift else '大写',
                             ICE if self.shift else CARD, INK if self.shift else ICE)
            self.button(im,(1060,602,1230,683),'newline','换行',CARD)
        lang='en' if self.mode=='zh' else 'zh'
        self.button(im,(40,695,207,778),lang,'英文' if lang=='en' else '中文',CARD,ICE)
        other='shift' if self.mode=='symbols' else 'symbols'
        self.button(im,(219,695,381,778),other,'更多' if other=='shift' else '123  #+',CARD,ICE)
        self.button(im,(393,695,812,778),'space','空格',DIVIDER)
        if self.mode=='symbols':
            self.button(im,(824,695,1006,778),'en','英文',CARD,ICE)
            self.button(im,(1018,695,1230,778),'newline','换行',CARD)
        else:
            for i,c in enumerate('，。？' if self.mode=='zh' else ',.?'):
                x=824+i*138
                self.button(im,(x,695,x+128,778),c,c)
        self.layout=(self.mode,self.shift)
        self.base,self.static=im,self.keys
        return im.copy(),self.keys.copy()

    def render(self,parts=None):
        from PIL import Image, ImageDraw
        if parts is None:
            self.wrap()
            im,self.keys=self.board()
            parts={0,1,2}
        else:
            im=Image.new('RGB',(1280,418),BG)
            # The candidate buttons have variable identities and must be
            # removed even when the new page has no candidates.
            if 2 in parts:
                self.keys={k:v for k,v in self.keys.items() if not 273<=v[1]<418}
        d=ImageDraw.Draw(im)
        def label(x,y,text,size=23,color=FG,anchor='lm'):
            d.text((x,y),text,font=self.face(size),fill=color,anchor=anchor)
        accent=self.accent
        if 0 in parts:
            self.keys['cancel']=(40,20,171,94)
            if self.voice:self.keys['voice']=(184,20,315,94)
            x=335 if self.voice else 196
            if self.header is None:
                im.paste(sky())
                mark(d,'left',59,56,FG)
                label(84,56,'取消',27)
                if self.voice:
                    mark(d,'voice',210,56,MINT)
                    label(233,56,'录音',27,MINT)
                title='搜索聊天' if self.search else 'Apple Music' if self.music else '写消息'
                label(x,36,title,36)
                self.header=im.crop((0,0,1280,106))
            else:
                im.paste(self.header)
            label(708,38,f'{len(self.text)} / {LIMIT}',21,
                  APRICOT if len(self.text)>=LIMIT else MUTED,'rm')
            helptext=('仅搜索音响上的聊天记录' if self.search else
                      '填入已选中的网页搜索框' if self.music else '轻点正文移动光标')
            hint=self.hint or helptext
            # Error strings come from multiple callers and may contain Latin text.
            limit=710-x
            if self.hint and self.face(21).getlength(hint)>limit:
                hint=hint[:limit//10]
                while hint and self.face(21).getlength(hint+'…')>limit:
                    hint=hint[:-1]
                hint+='…'
            label(x,78,hint,21,APRICOT if self.hint else MUTED)
            self.keys['left']=(740,20,823,94)
            self.keys['right']=(834,20,917,94)
            self.keys['backspace']=(928,20,1057,94)
            mark(d,'left',782,57,FG if self.cursor and not self.raw else DIM)
            mark(d,'right',875,57,FG if self.cursor<len(self.text) and not self.raw else DIM)
            mark(d,'erase',992,57,FG if self.cursor or self.raw else DIM,37)
            self.keys['send']=(1069,20,1230,94)
            ready=self.sendable()
            ink=INK if ready else MUTED
            surface(d,self.keys['send'],accent if ready else KEY,36)
            mark(d,'search' if self.search else 'return' if self.music else 'send',1117,57,ink,30)
            label(1140,57,'搜索' if self.search else '填入' if self.music else '发送',27,ink)
        if 1 in parts:
            surface(d,(40,110,1230,268),CARD,22)
            if not self.text:
                label(84,145,'输入关键词' if self.search else '输入艺人、专辑或歌曲名' if self.music
                      else '给 Muse 发消息',30,MUTED)
            for i,(a,b) in enumerate(self.rows[self.first:self.first+3]):
                y=145+44*i
                label(72,y,self.text[a:b],31)
                if self.first+i==self.line:
                    cx=72+round(self.face(31).getlength(self.text[a:self.cursor]))
                    d.rounded_rectangle((cx-1,y-18,cx+2,y+18),2,accent)
            self.keys['up']=(1113,110,1230,183)
            self.keys['down']=(1113,195,1230,268)
            d.line((1100,131,1100,247),DIVIDER,2)
            if len(self.rows)>3:
                h=max(12,117*3//len(self.rows))
                t=131+(117-h)*self.first//(len(self.rows)-3)
                d.rounded_rectangle((1098,t,1102,t+h-1),2,accent)
            mark(d,'up',1169,149,accent if self.first else DIM)
            mark(d,'down',1169,229,accent if self.first+3<len(self.rows) else DIM)
        if 2 in parts:
            if self.raw:
                label(54,304,self.raw,28,APRICOT)
                self.keys['literal']=(1084,273,1230,336)
                label(1157,304,'原文',24,ICE,'mm')
                if not self.words:
                    tip='退格修改' if len(self.raw)>=28 or self.mode!='zh' else '继续输入'
                    label(54,370,f'暂无候选词，{tip}或点「原文」保留字母',25,MUTED)
                for i,word in enumerate(self.words[self.page*6:self.page*6+6]):
                    x=40+162*i
                    self.keys[i+self.page*6]=(x,337,x+153,407)
                    if i==0:
                        surface(d,self.keys[self.page*6],accent,15)
                    elif i>1:
                        d.line((x-5,357,x-5,387),DIVIDER,2)
                    text=word
                    while len(text)>1 and self.face(27).getlength(text)>140:
                        text=text[:-2]+'…'
                    label(x+77,372,text,27,INK if i==0 else FG,'mm')
                if len(self.words)>6:
                    self.keys['before']=(1014,337,1116,407)
                    self.keys['after']=(1128,337,1230,407)
                    label(1020,304,f'{self.page+1} / {(len(self.words)+5)//6}',21,MUTED,'rm')
                    mark(d,'left',1065,372,FG if self.page else DIM)
                    mark(d,'right',1179,372,FG if (self.page+1)*6<len(self.words) else DIM)
            else:
                name,helptext={
                    'zh':('中文全拼','空格选首词，输入 ü 请用 v'),
                    'en':('英文大写' if self.shift else '英文小写','轻点「中文」切换到拼音'),
                    'symbols':('数字符号','轻点「更多」切换符号页')
                }[self.mode]
                label(54,345,name,26,accent)
                d.line((187,332,187,358),DIVIDER,2)
                label(217,345,helptext,23,MUTED)
                if len(self.rows)>3:
                    label(1212,345,f'第 {self.first+1}–{self.first+3} 行，共 {len(self.rows)} 行',22,MUTED,'rm')
        return im

    def sendable(self):
        return not self.raw and bool(self.text.strip()) and len(self.text)<=LIMIT

    def present(self,show,paint):
        # Letter keys below y=418 only change when switching layouts. Track
        # the three independent areas above them to avoid uploading gaps.
        from PIL import ImageChops
        partial=(paint is not None and self.previous is not None
                 and self.layout==(self.mode,self.shift))
        if partial:self.wrap()
        else:
            frame=self.render()
            show(frame)
            if paint is None:return
        state=((len(self.text),self.sendable(),self.hint,bool(self.cursor),
                self.cursor<len(self.text),bool(self.raw)),
               (self.text,self.cursor,self.first),
               (self.raw,tuple(self.words),self.page,self.first,len(self.rows)))
        if partial:
            old,current=self.previous
            parts={i for i,item in enumerate(state) if item!=old[i]}
            if not parts:return
            frame=self.render(parts)
        else:
            parts={0,1,2}
            current=[None]*3
        bands=((0,106),(106,273),(273,418))
        for i in sorted(parts):
            top,bottom=bands[i]
            band=frame.crop((0,top,1280,bottom))
            if partial:
                rect=ImageChops.difference(band,current[i]).getbbox()
                if rect:paint(band.crop(rect),rect[0],top+rect[1])
            current[i]=band
        self.previous=state,current


def compose(touches,show,face,initial='',hint='',voice=False,music=False,paint=None,search=False):
    with keyboard() as ask:
        editor=Editor(face,ask,initial,hint,voice,music,search)
        editor.present(show,paint)
        # A retry opens under the previous send button. Discard queued send
        # taps until a quiet input interval, just like voice confirmation.
        ready=not (voice and initial and hint)
        for tap in touches:
            if tap is None:
                ready=True
                continue
            x,y=tap
            key=next((k for k,(l,t,r,b) in editor.keys.items() if l<=x<=r and t<=y<=b),None)
            if key=='cancel':return None
            if key=='voice' and voice:
                if not editor.text and not editor.raw:return False
                editor.hint='请先发完或清空文字，再录音'
            elif key=='send':
                if not ready:continue
                if editor.sendable():return editor.text
                if editor.raw:editor.hint='请先选词，或点「原文」'
                elif len(editor.text)>LIMIT:editor.hint='最多 1000 字，请先删减'
                elif search:editor.hint='请先输入关键词'
                elif music:editor.hint='请先输入艺人、专辑或歌曲名'
                else:editor.hint='请先输入消息'
            elif key is not None:
                try:editor.select(key)
                except (OSError,ValueError,IndexError):
                    editor.mode='en'
                    editor.words=[]
                    editor.hint='拼音暂不可用，可点原文保留输入'
            elif 40<=x<=1100 and 110<=y<=268 and not editor.raw:editor.place(x,y)
            else:continue
            editor.present(show,paint)
    return None
