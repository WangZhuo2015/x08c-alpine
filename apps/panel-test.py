"""Compare partial timer writes with whole-frame output, including alpha."""
from pathlib import Path
import os,tempfile,unittest
from unittest.mock import patch
import panel_layers as layers
import desktop

class PanelTest(unittest.TestCase):
    def test_forced_return(self):
        with tempfile.TemporaryDirectory() as td:
            desk=desktop.Desk(Path(td))
            for enabled in (True,False):
                with patch.object(layers,'available',return_value=enabled),patch.object(layers,'write') as write:
                    panel=layers.Panel()
                    ts=1798220000
                    panel.present(desk,ts)
                    original=write.call_args_list[:]
                    write.reset_mock()
                    with patch.object(desk,'draw',side_effect=AssertionError('unnecessary redraw')):
                        panel.present(desk,ts+1,True)
                        self.assertEqual(write.call_args_list,original)
                    for name,value in [('night',True),('status','获取地址'),('paired',True),('twelve',True)]:
                        setattr(desk,name,value)
                        panel.present(desk,ts,True)
                        self.assertEqual(write.call_args.args[1],layers.pixels(desk.draw(ts,enabled)))
                    panel.present(desk,ts+61,True)
                    self.assertEqual(write.call_args.args[1],layers.pixels(desk.draw(ts+61,enabled)))

    def test_compare(self):
        with tempfile.TemporaryDirectory() as td:
            d=desktop.Desk(Path(td))
            ts=1798220000
            d.deadline=ts+300
            for enabled in [False,True]:
                hardware=[bytearray(4096000),bytearray(4096000)]
                def write(index,buf,start=0):
                    hardware[index][start:start+len(buf)]=buf
                    return len(buf)
                with patch.object(layers,'available',return_value=enabled),patch.object(layers,'write',write), \
                        patch.object(layers,'open',create=True,return_value=open(os.devnull,'w+b')) as handle, \
                        patch('os.pwrite',side_effect=lambda fd,data,off:write(0,data,off)):
                    panel=layers.Panel()
                    # The second write uses the real context manager.
                    panel.present(d,ts)
                    panel.present(d,ts+1)
                    self.assertTrue(hardware[0]==layers.pixels(d.draw(ts+1,enabled)))
                    if enabled:
                        self.assertTrue(hardware[1]==layers.pixels(desktop.wallpaper(False),'BGRA'))
                        hardware[1][:]=bytes(len(hardware[1]))
                        panel.present(d,ts+1,force=True)
                        self.assertTrue(hardware[1]==layers.pixels(desktop.wallpaper(False),'BGRA'))
                    handle.return_value.close()

    def test_background(self):
        with tempfile.TemporaryDirectory() as td:
            d=desktop.Desk(Path(td))
            ts=1798220000
            d.deadline=ts+300
            for enabled in (True,False):
                buffers=[bytearray(4096000),bytearray(4096000)]
                def write(index,data,start=0):
                    buffers[index][start:start+len(data)]=data
                    return len(data)
                def output(fd,data,offset):
                    nonlocal amount
                    amount+=len(data)
                    return write(0,data,offset)
                with patch.object(layers,'available',return_value=enabled),patch.object(layers,'write',write), \
                     patch.object(layers,'open',create=True,side_effect=lambda *a,**k:open(os.devnull,'w+b')), \
                     patch('os.pwrite',side_effect=output):
                    panel=layers.Panel()
                    d.music.state=None
                    panel.present(d,ts)
                    for i,status in enumerate(['Playing','Paused','Playing',None]):
                        d.music.state=('标题'*43,'音响','Playing',('Next','Previous','PlayPause'),'') if i==0 else (
                            ('第二首','本机',status,('PlayPause',),'音量 35%') if status else None)
                        amount=0
                        now=ts+i//2
                        panel.present(d,now)
                        assert buffers[0]==layers.pixels(d.draw(now,enabled))
                        if i==1:self.assertEqual(amount,514*254*4)
                        if i==2:self.assertEqual(amount,(514*254+169*96)*4)
                        if i==2:
                            for timing in [(0,342),(1,342),(604799,604800),None]:
                                prior=d.music.timing
                                d.music.timing=timing
                                amount=0
                                panel.present(d,now)
                                self.assertEqual(amount,(480*32 if prior and timing else 514*254)*4)
                                assert buffers[0]==layers.pixels(d.draw(now,enabled))
                        if enabled:assert buffers[1]==layers.pixels(desktop.wallpaper(False),'BGRA')
                    print('PASS music/timer partial rectangles, layered',enabled,'music bytes',514*254*4)

if __name__=='__main__':unittest.main()
