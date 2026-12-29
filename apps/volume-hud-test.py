"""No framebuffer access. Check incremental HUD drawing against full compositing."""
import unittest
from PIL import Image
import volume_hud as hud


class Plane(bytearray):
    row=hud.LINES[47]
    armed=False

    def race(self,pixel):
        self.pixel=pixel
        self.reads=0
        self.armed=True

    def __getitem__(self,key):
        if self.armed and key==slice(self.row,self.row+hud.DIM):
            self.reads+=1
            if self.reads==2:
                # A narrow new foreground mark after snapshot, before commit.
                self[self.row+160:self.row+164]=self.pixel
                self.armed=False
        return super().__getitem__(key)

    def capture(self):
        data=b''.join(self[i:i+hud.DIM] for i in hud.LINES)
        return Image.frombytes('RGBA',(hud.H,hud.W),data)


class Tests(unittest.TestCase):
    def setUp(self):
        self.mem=Plane(bytes((32,64,96,255))*1280*800)
        self.surface=hud.Surface(self.mem)

    def test_animation(self):
        under=self.mem.capture()
        for value in [*range(101),*range(100,-1,-1),98,31,72,18,0,100]:
            overlay=hud.badge(value,1)
            self.surface.draw(overlay)
            self.assertEqual(self.mem.capture(),Image.alpha_composite(under,overlay),value)
        for opacity in (1,.95,.4,.1,0):
            overlay=hud.badge(80,opacity)
            self.surface.draw(overlay)
            self.assertEqual(self.mem.capture(),Image.alpha_composite(under,overlay))
        self.surface.close()
        self.assertEqual(self.mem.capture(),under)

    def test_close_race(self):
        before=self.mem[:]
        self.surface.draw(hud.badge(40,1))
        self.mem.race(b'abcd')
        self.surface.close()
        self.assertFalse(self.mem.armed)
        before[self.mem.row+160:self.mem.row+164]=b'abcd'
        self.assertEqual(self.mem,before)
        self.assertFalse(any(vars(self.surface).values()))

    def test_redraw_race(self):
        before=self.mem[:]
        self.surface.draw(hud.badge(30,1))
        self.mem.race(b'efgh')
        self.surface.draw(hud.badge(60,.4))
        self.assertFalse(self.mem.armed)
        self.surface.draw(hud.badge(60,1))
        self.surface.close()
        before[self.mem.row+160:self.mem.row+164]=b'efgh'
        self.assertEqual(self.mem,before)


if __name__=='__main__':unittest.main()
