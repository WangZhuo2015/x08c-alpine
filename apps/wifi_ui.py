"""On-device Wi-Fi touch UI. Only the supplied backend handles networking."""
from functools import lru_cache
import queue
import threading
import time
import unicodedata

from PIL import Image, ImageDraw

from muse_compose import (BG, CARD as PANEL, KEY, DIVIDER, FG as WHITE, MUTED,
                          MINT, ICE, APRICOT as PEACH, INK,
                          sky, surface, mark, key_label)

LETTERS = ('1234567890', 'qwertyuiop', 'asdfghjkl', 'zxcvbnm')
SYMBOLS = ('!@#$%^&*', '()-_=+[]', '{}<>;:\'"', '/?.,~`|\\')
ROWS = 5
RESULTS = ('无线服务未能加载配置', '连接失败，请检查密码和信号',
           '已连接，已获取 IP 地址', '已连接 Wi-Fi，正在等待 IP 地址',
           '密码需为 8 至 63 位可打印英文字符', '未获取 IP 地址，已恢复原配置',
           '网络名称无效，请重新扫描')
SCAN_ERROR = '扫描失败，请稍后重新扫描'


def valid_ssid(raw):
    return isinstance(raw, bytes) and 1 <= len(raw) <= 32 and bool(raw.strip(b'\0'))


def title(raw):
    # The displayed name is never used for association.
    if not valid_ssid(raw):
        return '未知网络'
    name = ''.join('�' if unicodedata.category(c)[0] == 'C' else c
                   for c in raw.decode('utf-8', 'replace'))
    if '�' in name or name != name.strip():
        # Preserve visible distinctions for binary SSIDs and trailing spaces.
        return 'HEX  ' + raw.hex(' ')
    return name


def fit(text, font, width):
    if font.getlength(text) <= width:
        return text
    # Many access points differ only by their last few characters.
    lo,hi = 0,len(text)
    while hi-lo>1:
        n = (lo+hi)//2
        short = text[:(n+1)//2] + '…' + text[len(text)-n//2:]
        if font.getlength(short) <= width:
            lo = n
        else:
            hi = n
    return text[:(lo+1)//2] + '…' + text[len(text)-lo//2:]


@lru_cache(maxsize=12)
def _signal(bars, size):
    # Separate opacity for each arc keeps the shape visible even at low RSSI.
    mask = Image.new('L',(192,192))
    d = ImageDraw.Draw(mask)
    for i,r in enumerate((43,69,95),2):
        d.arc((96-r,153-r,96+r,153+r),223,317,255 if i<=bars else 62,15)
    d.ellipse((82,138,110,166),255 if bars else 62)
    return mask.resize((size,size),Image.Resampling.LANCZOS)


class Settings:
    def __init__(self, show, face, backend, return_to='Muse'):
        self.show, self.face, self.backend = show, face, backend
        self.return_to = '桌面' if return_to == '桌面' else 'Muse'
        self.items = []
        self.page = 0
        self.active = self.ssid = None
        self.password = ''
        self.caps = self.symbols = self.busy = False
        self.keys = []
        self.result = queue.SimpleQueue()
        self.not_before = 0
        self.keyboard = None

    def text(self, d, x, y, text, size, color=WHITE, anchor='lm', width=None):
        f = self.face(size)
        if width:
            text = fit(text, f, width)
        d.text((x, y), text, font=f, anchor=anchor, fill=color)

    def button(self, d, rect, label, action, fill=KEY, size=27, icon=None):
        x, y, w, h = rect
        color = INK if fill in (MINT, PEACH, ICE) else WHITE
        if action is None:
            color, fill = MUTED, PANEL
        surface(d,(x,y,x+w-1,y+h-1),fill,h//2 if action=='refresh' else 13)
        cx, cy = x+w//2, y+h//2
        if icon:
            span = round(self.face(size).getlength(label))
            side = 1 if icon=='right' else -1
            mark(d,icon,cx+side*(span//2+6),cy,color,32)
            cx -= side*21
        key_label(d,self.face,cx,cy,label,size,color)
        if action is not None:
            self.keys.append((rect, action))

    def header(self, heading, back, help_text):
        self.keys = []
        im = Image.new('RGB', (1280,800), BG)
        im.paste(sky())
        d = ImageDraw.Draw(im)
        if back:
            self.keys.append(((54,34,205,76),'back'))
            mark(d,'left',69,72,ICE)
            self.text(d,96,72,'返回'+back,26,ICE)
        self.text(d,286 if back else 54,72,heading,40)
        self.text(d,1224,72,help_text,23,MUTED,'rm')
        d.line((54,135,1226,135),DIVIDER)
        return im, d

    def display(self, im, guard=.24):
        self.show(im)
        self.not_before = time.monotonic() + guard

    @staticmethod
    def signal(d, x, y, level, color, size=48):
        bars = 1 + sum(level >= cut for cut in (-80, -69, -56)) if level < 0 else 0
        d.bitmap((x-size//2,y-size//2-3),_signal(bars,size),color)

    def networks(self, hint=''):
        self.keyboard = self.ssid = None
        self.password = ''
        pages = max(1, (len(self.items)+ROWS-1)//ROWS)
        self.page = min(self.page, pages-1)
        im,d = self.header('Wi-Fi 设置', self.return_to, '仅支持 2.4 GHz  ·  WPA2 个人版')
        color = MINT if self.active else PEACH
        surface(d,(58,177,72,191),color,7)
        state = '已连接   ' + title(self.active) if self.active else '未连接'
        self.text(d,90,184,state,27,color,width=510 if hint else 930)
        if hint and (self.items or hint!=SCAN_ERROR):
            self.text(d,1223,184,hint,23,MINT if hint in RESULTS[2:4] else PEACH,'rm',595)
        elif self.items:
            self.text(d,1223,184,f'附近网络   {len(self.items)}',23,MUTED,'rm')

        start = self.page * ROWS
        visible = self.items[start:start+ROWS]
        if visible:
            surface(d,(54,224,1225,224+86*len(visible)-1),PANEL,22)
        for i,(ssid, level, supported) in enumerate(visible):
            y = 229 + i*86
            cy = y+38
            current = ssid == self.active
            if i:
                d.line((155,y-5,1186,y-5),DIVIDER)
            self.signal(d,104,cy,level,MINT if current else ICE if supported else MUTED)
            self.text(d,155,cy,title(ssid),29,WHITE if supported or current else MUTED,width=685)
            self.text(d,992,cy,f'{level} dBm' if level < 0 else '信号未知',22,MUTED,'rm',140)
            if current:
                self.text(d,1150,cy,'已连接',24,MINT,'rm')
                mark(d,'check',1182,cy,MINT)
            elif supported:
                self.text(d,1150,cy,'输入密码',24,ICE,'rm')
                mark(d,'right',1182,cy,ICE)
                self.keys.append(((54,y,1172,76),ssid))
            else:
                self.text(d,1150,cy,'不支持',24,MUTED,'rm')

        if not self.items:
            if hint == SCAN_ERROR:
                mark(d,'refresh',640,310,PEACH,72)
                self.text(d,640,405,'暂时无法扫描网络',36,WHITE,'mm')
                self.text(d,640,468,'无线服务可能正在启动，请稍后重试',26,MUTED,'mm')
            else:
                mark(d,'search',640,310,ICE,72)
                self.text(d,640,405,'没有找到可用的网络',36,WHITE,'mm')
                self.text(d,640,468,'请确认路由器已开启 2.4 GHz Wi-Fi，再重新扫描',26,MUTED,'mm')
        if pages>1:
            self.button(d,(54,682,202,82),'上一页','prev' if self.page else None,icon='left')
            self.text(d,384,723,f'第 {self.page+1} / {pages} 页',25,WHITE,'mm')
            self.button(d,(512,682,202,82),'下一页','next' if self.page+1<pages else None,icon='right')
        self.button(d,(956,682,270,82),'重新扫描','refresh',MINT,icon='refresh')
        self.display(im)

    def edit(self, changing=True):
        # Only the static, unpopulated layout survives a keystroke.
        rebuild = changing or self.keyboard is None
        if rebuild:
            im,d = self.header('Wi-Fi 密码','网络','8 至 63 位  ·  英文字母、数字、符号或空格')
            strength = next((level for name,level,_ in self.items if name==self.ssid),0)
            self.signal(d,79,181,strength,ICE,44)
            self.text(d,121,182,title(self.ssid),29,WHITE,width=1100)
            surface(d,(54,221,1225,294),PANEL,18)
            rows = SYMBOLS if self.symbols else LETTERS
            for j,row in enumerate(rows):
                step = 147 if self.symbols else 118
                for i,ch in enumerate(row):
                    if self.caps:
                        ch = ch.upper()
                    x = 645 - len(row)*step//2 + i*step
                    self.button(d,(x,314+j*90,step-10,80),ch,ch,size=33)
            self.button(d,(55,680,204,84),'小写' if self.caps else '大写','shift',
                        ICE if self.caps else PANEL)
            self.button(d,(269,680,204,84),'字母' if self.symbols else '符号','symbols',
                        ICE if self.symbols else PANEL)
            self.button(d,(483,680,306,84),'空格',' ',DIVIDER)
            self.button(d,(799,680,195,84),'退格','erase',PANEL,icon='erase')
            self.keyboard = im

        n = len(self.password)
        # The Muse and desktop presenters accept small panel regions. Other
        # callers still receive a complete frame. Never retain the dot layer.
        paint = None if rebuild else getattr(self.show,'region',None)
        field = self.keyboard.crop((74,231,1205,285))
        d = ImageDraw.Draw(field)
        if n:
            for i in range(n):
                x = 16 + i*15
                surface(d,(x-5,22,x+5,32),WHITE,5)
        else:
            self.text(d,12,27,'请输入网络密码',26,MUTED)
        self.text(d,1120,27,f'{n} / 63',24,MINT if n>=8 else PEACH,'rm')
        if paint:
            paint(field,74,231)
        else:
            im = self.keyboard.copy()
            im.paste(field,(74,231))

        enabled = n>=8
        if not paint or enabled != any(action=='join' for _,action in self.keys):
            self.keys = [key for key in self.keys if key[1]!='join']
            join = Image.new('RGB',(221,84),BG)
            d = ImageDraw.Draw(join)
            surface(d,(0,0,220,83),MINT if enabled else PANEL,13)
            self.text(d,110,42,'连接',28,INK if enabled else MUTED,'mm')
            if enabled:
                self.keys.append(((1004,680,221,84),'join'))
            if paint:
                paint(join,1004,680)
            else:
                im.paste(join,(1004,680))
        if paint:
            self.not_before = time.monotonic() + .025
        else:
            self.display(im,.18 if changing else .025)

    def start(self, join=False):
        self.busy = True
        self.keyboard = None
        im,d = self.header('Wi-Fi 设置',None if join else self.return_to,'2.4 GHz  ·  WPA2 个人版')
        self.signal(d,640,301,-40,MINT,92)
        self.text(d,640,391,'正在连接' if join else '正在扫描附近的网络…',36,WHITE,'mm')
        if join:
            self.text(d,640,456,title(self.ssid),29,MINT,'mm',1100)
            self.text(d,640,537,'连接成功后会自动保存，失败时会恢复原配置。',24,MUTED,'mm')
        self.display(im)
        args = (self.ssid,self.password) if join else ()
        self.password = ''
        threading.Thread(target=self.work,args=args,daemon=not join).start()

    def work(self, ssid=None, password=''):
        # No raw backend response, command output or exception reaches the screen.
        items = self.items
        try:
            if ssid is None:
                items = [row for row in self.backend.scan()
                         if valid_ssid(row[0]) and isinstance(row[1],int)]
                hint = ''
            else:
                message = self.backend.join(ssid,password)
                hint = message if isinstance(message,str) and message in RESULTS else RESULTS[1]
        except Exception:
            hint = RESULTS[1] if ssid else SCAN_ERROR
        finally:
            password = ''
        try:
            active = self.backend.status()
        except Exception:
            active = None
        if not valid_ssid(active):
            active = None
        if active:
            items = sorted(items,key=lambda row: row[0] != active)
        self.result.put((items,active,hint))

    def handle(self, tap):
        if self.busy:
            try:
                self.items,self.active,hint = self.result.get_nowait()
            except queue.Empty:
                if self.ssid is None and tap and tap[1]<136:
                    return 'exit'
                return
            self.busy = False
            self.page = 0
            self.networks(hint)
            return
        if not tap or time.monotonic()<self.not_before:
            return
        x,y = tap
        if y<136:
            if self.ssid is None:
                return 'exit'
            self.networks()
            return
        for (left,top,w,h),action in self.keys:
            if not (left<=x<left+w and top<=y<top+h):
                continue
            if isinstance(action,bytes):
                self.ssid = action
                self.caps = self.symbols = False
                self.edit()
            elif action in ('prev','next'):
                self.page += 1 if action=='next' else -1
                self.networks()
            elif action=='refresh':
                self.start()
            elif action=='join':
                self.start(True)
            elif action=='shift':
                self.caps = not self.caps
                self.symbols = False
                self.edit()
            elif action=='symbols':
                self.symbols = not self.symbols
                self.edit()
            elif action=='erase':
                self.password = self.password[:-1]
                self.edit(False)
            elif len(self.password)<63:
                self.password += action
                self.edit(False)
            break


def run(touches, show, face, backend, return_to='Muse'):
    ui = Settings(show,face,backend,return_to)
    try:
        ui.start()
        for tap in touches:
            if ui.handle(tap)=='exit':
                break
    finally:
        ui.password = ''
