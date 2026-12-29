"""Synthetic inputs and in-memory X08C panel only. Works on host and speaker."""
from pathlib import Path
import os
import tempfile
import time
import unittest
import statistics
from unittest.mock import Mock,patch
from PIL import Image
import key_service as ks
import panel_layers as panel
import volume_hud as hud


class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp=Path(tmp.name)
        self.screen=Mock(target=1,deadline=None)
        self.hud=Mock(deadline=None)
        self.volume=Mock(increase=Mock(return_value=55),decrease=Mock(return_value=45))
        self.down=True
        self.controls=ks.Controller(self.screen,self.hud,self.volume,lambda fd,code:self.down)

    def test_keymap(self):
        for n,(name,key,mask) in enumerate([
             ('mtk-pmic-keys','14000000000000 0','0'),
             ('mt6779-keypad','8000000000000 0','0'),
             ('other','14000000000000 0','260800000000003'),
             ('generic ft5x06 (17)','400 0 0 0 0 0','260800000000003')]):
            base=self.tmp/f'event{n}'/'device'
            caps=base/'capabilities'
            caps.mkdir(parents=True)
            (base/'name').write_text(name+'\n')
            (caps/'key').write_text(key+'\n')
            (caps/'abs').write_text(mask+'\n')
        self.assertEqual(ks.key_inputs(self.tmp),{'/dev/input/event0':{114,116},'/dev/input/event1':{115}})
        self.assertEqual(panel.touch_path(self.tmp),'/dev/input/event3')
        self.assertTrue(panel.input_mask(base,'key')&(1<<330))
        (caps/'abs').write_text('0')
        with self.assertRaises(FileNotFoundError):panel.touch_path(self.tmp)

    def test_volume(self):
        k=self.controls
        self.assertIsNone(k.timeout(0))
        k.key(10,1,ks.UP,1,0)
        k.key(10,1,ks.UP,1,.007)
        k.key(10,1,ks.UP,2,.02)
        self.volume.increase.assert_called_once()
        k.tick(.421)
        k.tick(.55)
        k.key(10,1,ks.UP,0,.56)
        self.assertEqual(self.volume.increase.call_count,3)
        k.key(9,1,ks.DOWN,1,.61)
        k.key(9,1,ks.DOWN,0,.66)
        self.hud.show.assert_called_with(45,.61)
        k.tick(1.6)
        self.volume.save.assert_not_called()
        k.tick(1.62)
        k.tick(3)
        self.volume.save.assert_called_once()
        self.volume.decrease.assert_called_once()
        self.assertIsNone(k.timeout(3))

    def test_lost_release(self):
        k=self.controls
        k.key(10,1,ks.UP,1,0)
        self.down=False
        k.tick(.45)
        self.volume.increase.assert_called_once()
        k.key(10,0,3,0,.5)
        k.key(10,1,ks.DOWN,1,.6)
        k.key(10,0,0,0,.65)
        self.volume.decrease.assert_not_called()
        self.assertFalse(k.pending)
        k.key(10,1,ks.UP,1,.8)
        self.assertEqual(self.volume.increase.call_count,2)

    def test_power(self):
        k=self.controls
        for t in (0,.06,.34,2):
            k.key(9,1,ks.POWER,1,t)
            k.key(9,1,ks.POWER,0,t+(.05 if t<1 else 3))
        self.assertEqual(self.screen.toggle.call_count,2)
        self.assertEqual(self.hud.hide.call_count,2)
        self.screen.target=0
        k.key(10,1,ks.DOWN,1,6)
        self.hud.show.assert_not_called()
        self.volume.decrease.assert_called_once()
        k.close()
        self.volume.save.assert_called_once()

    def light(self):
        base=self.tmp/'pwmchip1'
        hw=self.tmp/'1100f000.pwm'
        (hw/'of_node').mkdir(parents=True)
        (hw/'of_node/compatible').write_bytes(b'mediatek,mt8167-disp-pwm\0')
        node=base/'pwm0'
        node.mkdir(parents=True)
        (base/'device').symlink_to(hw)
        (base/'npwm').write_text('1')
        for path,value in [('enable','1'),('polarity','normal'),('period','65535'),('duty_cycle','21400')]:
            (node/path).write_text(value)
        self.assertEqual(ks.pwm_device(self.tmp),base)
        return ks.Light(base,self.tmp/'restore')

    def test_screen(self):
        light=self.light()
        sc=ks.Screen(light)
        sc.claim=Mock()
        sc.toggle(1)
        values=[]
        for i in range(13):
            sc.tick(1+i*.02)
            values.append(int(light.duty.read_text()))
        self.assertEqual(values,sorted(values,reverse=True))
        self.assertEqual(values[-1],0)
        self.assertTrue(light.record.exists())
        sc.release=Mock()
        sc.event(1,330,1,2)
        sc.tick(2.2)
        self.assertEqual(int(light.duty.read_text()),21400)
        sc.release.assert_not_called()
        sc.event(1,330,0,2.3)
        sc.event(0,0,0,2.31)
        sc.release.assert_called_once()
        self.assertFalse(light.record.exists())
        sc.toggle(3)
        sc.tick(3.04)
        sc.toggle(3.05)
        sc.tick(3.25)
        self.assertEqual(int(light.duty.read_text()),21400)

    def test_recovery(self):
        light=self.light()
        light.checkpoint()
        light.apply(0)
        recovered=ks.Light(ks.pwm_device(self.tmp),light.record)
        self.assertEqual(int(recovered.duty.read_text()),21400)
        self.assertFalse(light.record.exists())
        light.duty.write_text('0')
        with self.assertRaises(OSError):ks.Light(ks.pwm_device(self.tmp),light.record)
        self.assertEqual(light.duty.read_text(),'0')

    def test_badge(self):
        plane=bytearray(os.urandom(4096000))
        before=plane[:]
        h=hud.Indicator(lambda:hud.Surface(plane))
        h.show(80,0)
        h.tick(0)
        self.assertNotEqual(plane,before)
        h.tick(.15)
        for i in hud.LINES[121:218]:
            a=i+40;b=i+220
            plane[a:b]=before[a:b]=bytes(b-a)
        h.show(0,.3)
        h.tick(.45)
        h.tick(1.49)
        h.tick(1.6)
        self.assertTrue(plane==before)
        self.assertIsNone(h.surface)
        self.assertIsNone(h.deadline)
        h.show(100,2);h.tick(2)
        plane[:]=before[:]=os.urandom(4096000)
        h.hide()
        self.assertTrue(plane==before)

    def test_budget(self):
        mem=bytearray(4096000)
        h=hud.Indicator(lambda:hud.Surface(mem))
        cost=[]
        for i in range(45):
            t=i/28
            if not i%4:h.show((i//4)*5,t)
            start=time.perf_counter()
            h.tick(t)
            cost.append(1000*(time.perf_counter()-start))
        h.hide()
        self.assertTrue(mem==bytes(len(mem)))
        print('volume RAM median_ms=%.2f p95_ms=%.2f'%(statistics.median(cost),sorted(cost)[42]))


if __name__=='__main__':unittest.main()
