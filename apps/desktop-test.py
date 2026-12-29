"""Offline tests, independent of framebuffer and production state."""
import os, tempfile, time, unittest, statistics
from pathlib import Path
from unittest.mock import patch
import desktop as ui

class DesktopTest(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root=Path(td.name)
        self.now=1798220000
        audio=patch.multiple(ui.volume,LIVE=self.root/'live',SAVED=self.root/'volume',OWNER=os.geteuid())
        audio.start()
        self.addCleanup(audio.stop)
        state=patch.multiple(ui,wifi=lambda:'已连接',busy=lambda _:False)
        state.start()
        self.addCleanup(state.stop)
        self.d=ui.Desk(self.root)
        self.d.paired=True

    def tap(self,x,y):
        return self.d.action((x,y),self.now)

    def clock(self):
        ns=0
        def wait(delay):
            nonlocal ns
            self.assertTrue(0<=delay<=1/60)
            ns+=round(delay*1e9)
            return False
        clock=patch.object(ui.time,'monotonic_ns',lambda:ns)
        clock.start()
        self.addCleanup(clock.stop)
        return wait

    def test_press(self):
        import panel_layers as pl
        d=self.d
        wait=self.clock()
        t=self.now
        for overlay in (False,True):
            for point in ((147,674),(481,685),(800,675),(1097,660),(204,484),(900,65),(1175,70)):
                d.night=overlay
                d.deadline=t+100 if point==(1097,660) else 0
                frame=d.draw(t,overlay)
                expected=frame.tobytes()
                steps=[]
                def tile(im,x,y):
                    self.assertLess(im.width*im.height,8000)
                    steps.append(im.tobytes())
                    frame.paste(im,(x,y))
                with patch.object(pl,'tile',tile):
                    ui.feedback(point,d,overlay,wait)
                    self.assertEqual(len(set(steps)),3)
                    self.assertNotEqual(expected,frame.tobytes())
                    ui.feedback(point,d,overlay,wait,True)
                    self.assertEqual(len(steps),9)
                    self.assertTrue(expected==frame.tobytes(),(overlay,point))

    def test_dial_and_dock(self):
        # The minute pair is touchable on the centred dial. In split view
        # the same point must open the real player and leave the clock alone.
        d=self.d
        self.tap(883,272)
        self.assertTrue(d.simple)
        self.tap(640,400)
        d.music.state=('星夜','匿名','Paused',('PlayPause',),'')
        self.assertEqual(self.tap(883,272),'music')
        self.assertFalse(d.simple)
        self.tap(538,272)
        self.assertTrue(d.simple)
        self.tap(538,272)
        self.assertFalse(d.simple)
        d.paired=False
        self.assertEqual(self.tap(198,491),'muse')
        self.assertEqual(self.tap(340,626),'camera')
        self.assertEqual(self.tap(587,735),'camera')
        self.assertIsNone(self.tap(588,735))
        self.assertIsNone(self.tap(587,736))

    def test_clock_formats(self):
        d=self.d
        for hour,period,expected in ((0,'上午','12:08'),(12,'下午','12:08'),(23,'下午','11:08')):
            ts=int(time.mktime((2026,12,31,hour,8,0,0,0,-1)))
            for simple,twelve in ((False,True),(True,True),(False,False)):
                d.simple,d.twelve=simple,twelve
                with patch.object(ui,'_dial',wraps=ui._dial) as dial,patch.object(ui,'label',wraps=ui.label) as text:
                    d.draw(ts)
                    self.assertEqual(dial.call_args.args[3],expected if d.twelve else f'{hour:02d}:08')
                    date=text.call_args.args[3]
                    self.assertIn('星期四',date)
                    self.assertEqual(period in date,d.twelve)

    def test_launch_and_failure(self):
        d=self.d
        for code,message in ((11,'Wi-Fi'),(12,'音频'),(13,'浏览器'),(14,'账户'),(15,'Apple Music')):
            with patch.object(d.music,'foreground',return_value=code),patch.object(ui,'display') as show:
                ui.run_app(d,'music')
                self.assertEqual(show.call_args.args[0].size,(1280,800))
                self.assertEqual(d.page,'message')
                self.assertIn(message,d.message)
                self.tap(640,530)
                self.assertEqual(d.page,'home')

    def test_illustration_optional(self):
        ui.wallpaper.cache_clear()
        try:
            with patch.object(ui.Image,'open',side_effect=OSError('missing')):
                for night in (False,True):
                    self.d.night=night
                    self.assertEqual(self.d.draw(self.now).size,(1280,800))
        finally:ui.wallpaper.cache_clear()

    def test_twilight_planes(self):
        d=self.d
        for night in (False,True):
            d.night=d.twelve=night
            d.status='获取地址' if night else '已连接'
            for song in (None,('夜'*96,'长名字'*32,'Paused',('PlayPause',),'')):
                d.music.state=song
                d.music.timing=(604799,604800) if song else None
                d.deadline=-5400 if song else 0
                wall=ui.wallpaper(night)
                self.assertIs(ui.wallpaper(night),wall)
                layer=d.draw(self.now,True)
                actual=ui.Image.alpha_composite(wall.convert('RGBA'),layer).convert('RGB')
                self.assertEqual(actual,d.draw(self.now))
                # The exported timer patch is identical on either plane.
                patchbox=(1046,630,1215,726)
                self.assertEqual(layer.crop(patchbox),d.timer_tile(self.now).crop((98,22,267,118)))

    def test_music_press(self):
        import panel_layers as pl
        d=self.d
        wait=self.clock()
        for status,caps in (('Playing',('PlayPause','Next','Previous')),('Stopped',())):
            d.music.state=('匿名','本机',status,caps,'')
            for overlay in (False,True):
                frame=d.draw(self.now,overlay)
                original=frame.copy()
                def tile(im,x,y):
                    self.assertLessEqual(im.width*im.height,8000)
                    frame.paste(im,(x,y))
                with patch.object(pl,'tile',side_effect=tile):
                    for action,x in ui.TRANSPORT:
                        self.assertEqual(self.tap(x,461),action)
                        ui._music_press(action,d.music.state,wait)
                        self.assertEqual(frame,original)
                    ui.feedback((760,222),d,overlay,wait)
                    self.assertNotEqual(frame,original)
                    ui.feedback((760,222),d,overlay,wait,True)
                    self.assertEqual(frame,original)
                    ui._music_press(b'x',d.music.state,wait)
                    self.assertNotEqual(frame,original)

    def test_settings_toggle_tiles(self):
        import panel_layers as pl
        d=self.d
        d.page='settings'
        with patch.object(pl,'available',return_value=False):
            screen=pl.Panel()
        screen.previous=d.frame_key(self.now)
        frame=d.draw(self.now)
        def tile(im,x,y):
            self.assertLess(im.width*im.height,12000)
            frame.paste(im,(x,y))
        with patch.object(pl,'tile',tile),patch.object(pl,'write',side_effect=AssertionError('full screen')):
            for wait in (self.clock(),lambda _:True,None):
                for point in ((1120,250),(530,388),(530,398),(1100,260)):
                    self.tap(*point)
                    d.present(screen,self.now,wait=wait)
                    self.assertEqual(frame,d.draw(self.now))

    def test_timer_digit_writes(self):
        import panel_layers as pl
        d=self.d
        d.page='timer'
        d.deadline=self.now+5400
        with patch.object(pl,'available',return_value=False):
            screen=pl.Panel()
        screen.previous=d.frame_key(self.now)
        frame=d.draw(self.now)
        sizes=[]
        def tile(im,x,y):
            sizes.append(im.size)
            frame.paste(im,(x,y))
        with patch.object(pl,'tile',tile),patch.object(pl,'write',side_effect=AssertionError('full screen')):
            for i,elapsed in enumerate((1,2,3,4,5,6,7,8,9,10,11,60,61,3600,5399)):
                d.present(screen,self.now+elapsed)
                self.assertEqual(len(sizes),i+1)
                if 1<=i<10:self.assertLess(sizes[-1][0],145)
                self.assertEqual(frame,d.draw(self.now+elapsed))

    def test_error_copy(self):
        d=self.d
        d.deadline=self.now+12
        d.notice('暂时无法播放，请稍后重试。'*12)
        self.assertEqual(d.frame_key(self.now),d.frame_key(self.now+1))
        with patch.object(ui,'label',wraps=ui.label) as draw:
            d.draw(self.now)
            lines=[args for args,kw in draw.call_args_list]
            self.assertEqual(len(lines),2)
            for args in lines:
                self.assertLessEqual(ui.face(args[4],args[6]).getlength(args[3]),990)
            self.assertTrue(lines[1][3].endswith('…'))
        self.tap(640,522)
        with patch.object(ui,'atomic',side_effect=OSError('full')):
            self.tap(1073,74)
            self.assertFalse(d.night)
            self.assertEqual(d.page,'message')
            self.tap(640,522)
            self.tap(1090,674)
            self.tap(340,531)
            self.assertEqual(d.page,'message')
            self.assertEqual(d.deadline,self.now+12)
        self.tap(640,522)
        self.assertEqual(d.page,'home')

    def test_music_copy(self):
        for title,status,hint in (('山海'*48,'Playing',''),('','Stopped',''),('','Paused','调节失败')):
            with patch.object(ui,'label',wraps=ui.label) as draw:
                im=ui.music_body((title,'匿名歌手'*24,status,(),hint,None))
                self.assertEqual(im.size,(514,254))
                lines=[args for args,kw in draw.call_args_list]
                for args in lines:
                    font=ui.face(args[4],args[6] if len(args)>6 else 'cn')
                    self.assertLessEqual(font.getlength(args[3]),476)
                self.assertTrue(lines[0][3])
                if title:self.assertTrue(lines[0][3].endswith('…'))
                if hint:self.assertEqual(lines[1][3],hint)

    def test_motion(self):
        import panel_layers as pl
        wait=self.clock()
        t=self.now
        pixels=bytearray(4096000)
        events=[]
        def write(i,data,start=0):
            if i:return
            self.assertTrue(0<=start<=len(pixels)-len(data))
            pixels[start:start+len(data)]=data
            events.append((start,len(data)))
        def tile(im,x,y):
            view=memoryview(pl.pixels(im))
            pitch=im.height*4
            for row in range(im.width):
                offset=((1280-x-im.width+row)*800+y)*4
                pixels[offset:offset+pitch]=view[row*pitch:(row+1)*pitch]
            events.append(('tile',len(view)))
        for overlay in (False,True):
            d=ui.Desk(self.root)
            d.deadline=0
            with patch.multiple(pl,write=write,tile=tile,available=lambda:overlay):
                screen=pl.Panel()
                def verify(count,force=False,poll=wait):
                    events.clear()
                    d.present(screen,t,force,poll)
                    self.assertEqual(len(events),count,(d.page,d.deadline,d.minutes,events))
                    self.assertTrue(pixels==pl.pixels(d.draw(t,overlay and not d.simple and d.page=='home')))
                    self.assertEqual(screen.previous,d.frame_key(t))
                verify(1,True)
                verify(0)
                d.page='settings'
                verify(13)
                self.assertEqual(events[0][0],0)
                self.assertEqual(sum(length for _,length in events),4480000)
                self.assertTrue(all(i[0]<=j[0] for i,j in zip(events,events[1:])))
                d.page='home'
                verify(13)
                self.assertEqual(sum(events[0]),len(pixels))
                self.assertEqual(sum(length for _,length in events),4480000)
                self.assertTrue(all(i[0]>=j[0] for i,j in zip(events,events[1:])))
                d.simple=True
                verify(1,poll=lambda _:True)
                d.simple=False
                verify(13)
                d.page='timer'
                verify(13)
                d.minutes=25
                verify(15)
                d.minutes=26
                verify(10)
                d.minutes=24
                verify(5)
                d.action((500,644),t)
                verify(13)
                d.action((1050,680),t)
                verify(13)
                d.action((356,533),t)
                verify(10)
                d.action((356,533),t)
                verify(10)
                d.action((737,515),t)
                verify(13)
                verify(0)
                d.page='home'
                verify(1,True)
                d.page='timer'
                def fail(*args):
                    if len(args)>1 and len(args[1])!=len(pixels):raise OSError()
                    write(*args)
                with patch.object(pl,'write',fail):verify(1)

    def test_interrupt(self):
        a,b=os.pipe()
        with os.fdopen(a,'rb',buffering=0) as stream,os.fdopen(b,'wb',buffering=0) as source:
            inp=ui.Input.__new__(ui.Input)
            inp.stream=stream
            inp.mode=0
            inp.queued=None
            inp.down=inp.prev=True
            inp.x=inp.y=0
            def send(*rows):
                source.write(b''.join(ui.SEAT.pack(0,0,*r) for r in rows))
            send((1,330,0),(0,0,0))
            self.assertFalse(inp.interrupt(0))
            send((3,0,180),(3,1,624),(1,330,1),(0,0,0))
            self.assertTrue(inp.interrupt(0))
            self.assertEqual(inp.wait(timeout=0),(180,624))
            self.assertIsNone(inp.wait(timeout=0))

    def test_idle_sheets_do_not_touch_display(self):
        import panel_layers as pl
        d=self.d
        d.sheet_room=True
        with patch.object(pl,'write',side_effect=AssertionError('live write')), \
                patch.object(pl,'tile',side_effect=AssertionError('live tile')):
            for _ in range(48):d.warm_sheet()
            self.assertEqual(set(d.sheets),{'settings','timer'})
            for page,(key,buf) in d.sheets.items():
                d.page=page
                self.assertEqual(d.frame_key(self.now),key)
                self.assertEqual(pl.pixels(d.draw(self.now)),buf)
                self.assertEqual(len(buf),4096000)
            d.page='home'
            d.volume=20
            d.warm_sheet()
            self.assertNotIn('settings',d.sheets)
            self.assertIsNotNone(d.preparing)
            d.volume=30
            d.status='获取地址'
            d.night=not d.night
            d.twelve=not d.twelve
            d.minutes=22
            for _ in range(48):d.warm_sheet()
            for page,(key,buf) in d.sheets.items():
                d.page=page
                self.assertEqual(d.frame_key(self.now),key)
                self.assertEqual(pl.pixels(d.draw(self.now)),buf)
            d.drop_sheets()
            d.page='home'
            d.deadline=self.now+300
            for _ in range(25):d.warm_sheet()
            self.assertEqual(set(d.sheets),{'settings'})
            d.music.channel=object()
            d.refresh()
            d.warm_sheet()
            self.assertFalse(d.sheets)
            self.assertIsNone(d.preparing)
            d.music.channel=None
            d.sheet_room=False
            d.warm_sheet()
            self.assertIsNone(d.preparing)

    @unittest.skipUnless(os.environ.get('X08_DESKTOP_TIMING'),'optional RAM timing')
    def test_timing(self):
        import panel_layers as pl
        t=self.now
        d=self.d
        frame=bytearray(4096000)
        intervals={}
        cpu={}
        traffic={}
        first={}
        def receipt(n):
            nonlocal start,amount,lag
            if not amount:lag=(time.perf_counter_ns()-start)/1e6
            amount+=n
        amount=lag=start=0
        def write(i,data,start=0):
            if i==0:
                receipt(len(data))
                frame[start:start+len(data)]=data
        def tile(im,x,y):
            src=memoryview(pl.pixels(im))
            receipt(len(src))
            n=im.height*4
            for i in range(im.width):
                pos=((1280-x-im.width+i)*800+y)*4
                frame[pos:pos+n]=src[i*n:(i+1)*n]
        def wait(dt):
            if dt>0:time.sleep(dt)
        def sample(name,fn):
            nonlocal start,amount,lag
            amount=lag=0
            start=time.perf_counter_ns()
            before=time.process_time_ns()
            fn()
            cpu.setdefault(name,[]).append((time.process_time_ns()-before)/1e6)
            traffic.setdefault(name,[]).append(amount)
            first.setdefault(name,[]).append(lag)
            intervals.setdefault(name,[]).append((time.perf_counter_ns()-start)/1e6)
        with patch.multiple(pl,write=write,tile=tile,available=lambda:True):
            if hasattr(ui,'_caption'):ui._caption.cache_clear()
            ui.face.cache_clear()
            ui.pict.cache_clear()
            screen=pl.Panel()
            d.present(screen,t,True)
            present=lambda:d.present(screen,t,wait=wait)
            if os.environ.get('X08_DESKTOP_IDLE'):
                times=[]
                for _ in range(48):
                    tick=time.perf_counter_ns()
                    d.warm_sheet()
                    times.append((time.perf_counter_ns()-tick)/1e6)
                    if len(d.sheets)==2:break
                self.assertEqual(set(d.sheets),{'settings','timer'})
                print('idle_steps',len(times),'max_ms',round(max(times),2),'total_ms',round(sum(times),2))
                print('idle_ms',[round(t,1) for t in times])
            d.page='settings'
            sample('first_settings',present)
            d.page='home'
            present()
            for _ in range(4):
                sample('press',lambda:ui.feedback((156,682),d,True,wait))
                sample('return',lambda:ui.feedback((156,682),d,True,wait,True))
                d.page='timer'
                sample('sheet',present)
                d.minutes=25 if d.minutes==5 else 5
                sample('selection',present)
                d.page='home'
                sample('home',present)
                self.assertTrue(frame==pl.pixels(d.draw(t,True)))
                d.page='settings'
                sample('settings',present)
                for x in (810,834):
                    d.action((x,544),t)
                    sample('tap',present)
                for x in (858,882,786,762):
                    if hasattr(d,'dragging'):d.action((x,544),t,True)
                    else:d.action((x,544),t)
                    sample('drag',present)
                self.assertTrue(frame==pl.pixels(d.draw(t)))
                d.page='home'
                sample('back',present)
                self.assertTrue(frame==pl.pixels(d.draw(t,True)))
            print('Desktop RAM medians: wall_ms cpu_ms first_write_ms bytes')
            for name in intervals:
                print(name,*[round(statistics.median(values[name]),2)
                             for values in (intervals,cpu,first,traffic)])

    def test_warm_music(self):
        self.d.music.channel=object()
        with patch.object(self.d.music,'foreground',return_value=0) as resume,patch.object(ui,'display') as display:
            ui.run_app(self.d,'music')
            display.assert_not_called()
            resume.assert_called_once()

    def test_muse_once(self):
        from unittest.mock import Mock
        for route,code in [('muse',b'm'),('compose',b'c')]:
            seat=ui.MuseSeat()
            with patch.object(ui.Path,'read_text',return_value='MemAvailable: 600000 kB'),patch('subprocess.Popen') as popen:
                p=popen.return_value
                p.poll.return_value=None
                p.wait.return_value=0
                p.stdin.write.return_value=1
                seat.warm(1)
                seat.warm(20)
                popen.assert_called_once()
                p.stdin.write.assert_not_called()
                self.assertEqual(seat.launch(route),0)
                p.stdin.write.assert_called_once_with(code)
                p.stdin.close.assert_called_once()
                self.assertIsNone(seat.launch(route))
        seat=ui.MuseSeat()
        with patch.object(ui.Path,'read_text',return_value='MemAvailable: 70000 kB'),patch('subprocess.Popen') as popen:
            seat.warm(1)
            popen.assert_not_called()
        seat.proc=Mock()
        seat.proc.poll.return_value=1
        self.assertIsNone(seat.launch('muse'))

    def test_cards(self):
        for x,y,name in [(152,670,'muse'),(480,691,'camera'),(742,683,'music'),
                         (197,487,'compose'),(940,69,'wifi')]:
            self.assertEqual(self.tap(x,y),name)
        self.tap(350,212)
        self.assertTrue(self.d.simple)
        self.tap(750,700)
        self.assertFalse(self.d.simple)
        self.assertEqual(self.d.page,'home')

    def test_settings(self):
        self.tap(1071,78)
        self.tap(1184,71)
        self.assertEqual(self.d.page,'settings')
        self.tap(250,396)
        self.assertEqual(self.tap(234,206),'wifi')
        self.d=ui.Desk(self.root)
        self.assertTrue(self.d.night and self.d.twelve)
        self.d.prefs.write_text('{oops')
        self.assertFalse(ui.Desk(self.root).twelve)

    def test_volume(self):
        d=self.d
        d.music.state=('测试','后台','Playing',('PlayPause',),'')
        before=d.frame_key(self.now)
        ui.volume.decrease()
        self.tap(1184,71)
        self.assertEqual(d.volume,95)
        self.tap(489,544)
        self.assertEqual(d.volume,90)
        self.tap(810,544)
        self.assertEqual(d.volume,50)
        ui.volume.increase()    # Physical key before the next UI refresh.
        self.tap(1131,544)
        self.assertEqual(d.volume,60)
        d.save_volume(d.volume_due-.1)
        self.assertFalse(ui.volume.SAVED.exists())
        ui.volume.decrease()
        d.save_volume(d.volume_due)
        self.assertEqual(d.volume,55)
        self.assertEqual(ui.volume.SAVED.read_text(),'55\n')
        ui.volume.decrease()
        d.refresh()
        self.assertEqual(d.volume,50)
        self.tap(542,544)
        self.assertEqual(d.volume,0)
        self.tap(489,544)
        self.assertEqual(d.volume,0)
        self.tap(1079,544)
        self.assertEqual(d.volume,100)
        self.tap(1131,544)
        self.assertEqual(d.volume,100)
        self.tap(117,61)
        self.assertEqual(ui.volume.SAVED.read_text(),'100\n')
        self.assertIsNone(d.volume_due)
        self.assertEqual(before[-1],d.frame_key(self.now)[-1])
        self.tap(1184,71)
        with patch.object(ui.volume,'set_level',side_effect=OSError):
            self.tap(810,544)
            self.assertTrue(d.volume_error)
            self.assertEqual(d.volume,100)
        self.tap(810,544)
        self.assertFalse(d.volume_error)
        with patch.object(ui.volume,'save',side_effect=OSError):
            d.save_volume()
            self.assertTrue(d.volume_error)
            self.assertEqual(ui.volume.status(),50)

    def test_slider_drag(self):
        a,b=os.pipe()
        with os.fdopen(a,'rb',buffering=0) as stream,os.fdopen(b,'wb',buffering=0) as source:
            inp=ui.Input.__new__(ui.Input)
            inp.stream=stream
            inp.mode=0
            inp.queued=None
            inp.down=inp.prev=False
            inp.x=inp.y=0
            def send(x,y,down=1):
                rows=((3,0,x),(3,1,y),(1,330,down),(0,0,0))
                source.write(b''.join(ui.SEAT.pack(0,0,*r) for r in rows))
            send(810,544)
            point=inp.wait(timeout=0)
            self.assertTrue(ui.hit(point,ui.TRACK))
            inp.sliding=ui.level_at(point[0])
            send(811,540)
            self.assertIsNone(inp.wait(timeout=0))
            send(1181,74)
            self.assertTrue(inp.interrupt(0))
            self.assertEqual(inp.wait(timeout=0),(1050,544))
            send(430,640)
            self.assertEqual(inp.wait(timeout=0),(570,544))
            send(430,640,0)
            self.assertIsNone(inp.wait(timeout=0))
            self.assertIsNone(inp.sliding)
            send(760,260)
            self.assertEqual(inp.wait(timeout=0),(760,260))
            send(740,530)
            self.assertIsNone(inp.wait(timeout=0))
            send(740,530,0)
            send(810,544)
            self.assertEqual(inp.wait(timeout=0),(810,544))
            inp.sliding=50
            for x in (930,815,685,619,520):send(x,544)
            send(520,544,0)
            send(115,70)
            self.assertTrue(inp.interrupt(0))
            self.assertEqual(inp.wait(timeout=0),(570,544))
            self.assertTrue(inp.dragging)
            self.assertIsNone(inp.sliding)
            self.assertEqual(inp.wait(timeout=0),(115,70))
            self.assertFalse(inp.dragging)

    def test_exit_with_pending_volume(self):
        self.tap(1180,74)
        self.tap(810,544)
        with patch.object(ui.volume,'save',side_effect=OSError):
            self.tap(96,80)
            self.assertEqual(self.d.page,'message')
            self.assertIn('音量',self.d.message)
        self.tap(640,522)
        self.assertEqual(self.d.page,'home')

    def test_volume_tiles(self):
        import panel_layers as pl
        wait=self.clock()
        d=self.d
        d.page='settings'
        with patch.object(pl,'available',return_value=False):
            screen=pl.Panel()
        screen.previous=d.frame_key(self.now)
        frame=d.draw(self.now)
        def tile(im,x,y):
            self.assertTrue(480<=y<600 and im.height<=96 and im.width<=540)
            frame.paste(im,(x,y))
        with patch.object(pl,'tile',side_effect=tile) as draw,patch.object(pl,'write') as full:
            for level in (95,0,5,100,55,50):
                draw.reset_mock()
                self.tap(ui.level_x(level),544)
                d.present(screen,self.now,wait=wait)
                self.assertEqual(draw.call_count,7)
                self.assertEqual(frame,d.draw(self.now))
            for x in (834,858,642):
                draw.reset_mock()
                d.action((x,544),self.now,True)
                d.present(screen,self.now,wait=wait)
                self.assertEqual(draw.call_count,2)
                self.assertEqual(frame,d.draw(self.now))
            ui.volume.increase()
            d.refresh()
            d.present(screen,self.now,wait=lambda _:True)
            self.assertEqual(frame,d.draw(self.now))
            full.assert_not_called()
            draw.side_effect=OSError()
            self.tap(810,544)
            d.present(screen,self.now,wait=wait)
            full.assert_called_once()

    def test_reveal_interrupt(self):
        import panel_layers as pl
        expected=os.urandom(4096000)
        for back in (True,False):
            for cut in range(7):
                delay=self.clock()
                pending=[False]*cut+[True]
                frame=bytearray(len(expected))
                counts=[]
                def write(i,data,start=0):
                    counts.append(len(data))
                    frame[start:start+len(data)]=data
                def wait(dt):
                    delay(dt)
                    return pending.pop(0)
                with patch.object(pl,'write',write):
                    ui.reveal(expected,back,wait)
                self.assertTrue(frame==expected)
                self.assertLessEqual(sum(counts),4480000)

    def test_home_cache(self):
        d=self.d
        before=d.frame_key(self.now)
        d.minutes=19
        d.message='old'
        self.assertEqual(before,d.frame_key(self.now))
        self.assertNotEqual(before,d.frame_key(self.now+60))
        d.deadline=self.now+19*60
        self.assertNotEqual(before,d.frame_key(self.now))
        self.assertNotEqual(d.frame_key(self.now),d.frame_key(self.now+1))

    def test_control_masks(self):
        d=self.d
        for page in ('home','settings','timer'):
            d.page=page
            for level in (0,5,65,100):
                d.volume=level
                d.night=d.twelve=level>50
                d.status='已连接' if d.night else '获取地址'
                overlay=page=='home' and d.night
                frame=d.draw(self.now,overlay)
                with patch.object(ui,'control_label',ui.label):
                    self.assertEqual(frame,d.draw(self.now,overlay))


    def test_timer(self):
        self.tap(1000,657)
        self.assertEqual(self.d.page,'timer')
        self.tap(95,200)
        self.tap(380,511)
        self.assertEqual(self.d.minutes,1)
        self.tap(908,512)
        self.tap(500,664)
        self.now+=6
        self.assertEqual(self.d.left(self.now),114)
        self.tap(1150,701)
        self.tap(459,551)
        self.now+=333
        self.d=ui.Desk(self.root)
        self.assertEqual(self.d.left(self.now),114)
        self.tap(980,673)
        self.tap(340,549)
        self.now+=114
        self.assertEqual(self.d.left(self.now),0)
        self.tap(790,560)
        self.assertEqual(self.d.deadline,0)
        self.tap(1024,366)
        self.tap(975,507)
        self.assertEqual(self.d.minutes,90)

    def test_timer_patches(self):
        import panel_layers
        with patch.object(panel_layers,'available',return_value=False):
            screen=panel_layers.Panel()
        d=self.d
        d.page='timer'
        t=self.now//60*60
        frame=d.draw(t)
        screen.previous=d.frame_key(t)
        def tile(im,x,y):frame.paste(im,(x,y))
        with patch.object(panel_layers,'tile',side_effect=tile) as draw,patch.object(panel_layers,'write') as full:
            for m in (1,2,10,90,89):
                d.minutes=m
                d.present(screen,t)
                self.assertEqual(frame.tobytes(),d.draw(t).tobytes())
            full.assert_not_called()
            for simple in (False,True):
                d.page='home' if simple else 'timer'
                d.simple=simple
                d.deadline=t+600
                frame=d.draw(t)
                screen.previous=d.frame_key(t)
                for elapsed in (1,2,13):
                    draw.reset_mock()
                    d.present(screen,t+elapsed)
                    self.assertEqual(draw.call_count,1)
                    self.assertEqual(frame.tobytes(),d.draw(t+elapsed).tobytes())
                full.assert_not_called()
                d.present(screen,t+13,force=True)
                d.present(screen,t+14)
                d.present(screen,t+600)
                d.deadline=-120
                d.present(screen,t+601)
                self.assertEqual(full.call_count,3)
                full.reset_mock()
            d.simple=False
            d.page='settings'
            d.deadline=t+600
            d.present(screen,t)
            d.present(screen,t+64)
            self.assertEqual(full.call_count,1)
            d.page='timer'
            d.present(screen,t)
            draw.side_effect=OSError()
            d.present(screen,t+1)
            self.assertEqual(full.call_count,3)

    def test_screens(self):
        for page in ('home','timer','settings','message'):
            self.d.page=page
            for night in (False,True):
                self.d.night=night
                im=self.d.draw(self.now)
                self.assertEqual(im.size,(1280,800))
                self.assertEqual(im.transpose(ui.Image.Transpose.ROTATE_90).size,(800,1280))
        with patch.object(ui,'display') as draw:
            self.d.page='home'
            self.d.camera=False
            ui.run_app(self.d,'camera')
            self.assertEqual(self.d.page,'message')
            draw.assert_not_called()

    def test_background(self):
        self.d.music.state=('雨'*96,'测试'*36,'Playing',('PlayPause','Next'),'')
        before=self.d.frame_key(self.now)
        for target,code in [(740,b'-'),(840,b'b'),(948,b'p'),(1056,b'n'),(1156,b'+')]:
            self.assertEqual(self.tap(target,461),code)
        self.assertEqual(self.tap(1140,225),b'x')
        self.assertEqual(self.tap(908,314),'music')
        self.assertEqual(self.tap(832,642),'music')
        self.assertEqual(self.tap(480,690),'camera')
        self.assertEqual(self.tap(202,472),'compose')
        self.d.draw(self.now)
        self.tap(1089,675)
        self.assertEqual(self.d.page,'timer')
        self.tap(97,88)
        self.assertEqual(self.d.frame_key(self.now),before)
        with patch.object(self.d.music,'command',return_value=False) as cmd,patch('subprocess.run') as proc:
            ui.run_app(self.d,'compose')
            cmd.assert_called_once_with(b'q')
            self.assertEqual(self.d.page,'message')
            proc.assert_not_called()
if __name__=='__main__':unittest.main()
