"""Read-only panel, damage-band and touchscreen checks using buffers in RAM."""
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from PIL import Image, ImageDraw

HERE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(HERE/'service'),str(HERE.parent/'apps')]
import panel


class Touch(unittest.TestCase):
    def feed(self,touch,down,x,y):
        touch.event(1,330,down)
        touch.event(3,0,x)
        touch.event(3,1,y)
        return touch.event(0,0,0)

    def test_x08c_mapping(self):
        t=panel.Touch(3)
        for x,y in [(0,0),(1279,799),(496,156),(0,799),(1279,0),(640,400)]:
            self.assertEqual(self.feed(t,1,y,1279-x),('press',x,y))
            self.assertEqual(t.event(0,0,0),('move',x,y))
            self.assertEqual(self.feed(t,0,y,1279-x),('release',0,0))
        self.assertIsNone(self.feed(t,1,-1,0))

    def test_drop_releases_stuck_pointer(self):
        t=panel.Touch(3)
        self.feed(t,1,127,412)
        self.assertEqual(t.event(0,3,0),('cancel',1279,799))
        self.assertIsNone(self.feed(t,1,0,0))
        self.assertIsNone(self.feed(t,0,0,0))
        t.event(1,330,1)
        self.assertIsNone(t.event(0,0,0))
        self.assertEqual(self.feed(t,1,0,1279),('press',0,0))
        with self.assertRaises(ValueError):
            panel.Touch(8)


class Composite(unittest.TestCase):
    def test_lens_aperture_opens_only_for_active_video(self):
        raw=bytearray(panel.SIZE)
        front=bytearray(panel.SIZE)
        for bgr in (0,1):
            key=bytes([73,32,1]) if bgr else bytes([1,32,73])
            raw[:8]=key+b'\xff'+key[:2]+bytes([key[2]+1,255])
            scan=panel.Scan(front,raw,0,bgr,LIB)
            scan.draw(True)
            self.assertEqual(front[-3200:-3196],bytes([1,32,73,255]))
            scan.video=True
            scan.draw(True)
            self.assertEqual(front[-3200:-3196],bytes(4))
            self.assertEqual(front[-6397],255)
            raw[4:7]=key
            scan.draw(False)
            self.assertEqual(front[-6400:-6396],bytes(4))
            scan.video=False
            scan.draw(True)
            self.assertEqual(front[-6397],255)

    def test_sparse_changes_across_tile_and_band_boundaries(self):
        # Check all four SIMD lanes, both halves of a pair and the last
        # possible group. Changing only unsampled pixels must still repaint.
        for bgr in (0,1):
            src=bytearray(panel.SIZE)
            out=bytearray(panel.SIZE)
            expected=bytearray(b'\0\0\0\xff')*(1280*800)
            scan=panel.Scan(out,src,0,bgr,LIB)
            scan.draw(True)
            for value in (b'\x03\x27\xe3',b'\0\0\0'):
                for x in (0,3,4,7,8,323,644,1099,1279):
                    for y in (0,3,4,31,32,63,191,195,795,799):
                        start=4*(y*1280+x)
                        dest=4*((1279-x)*800+y)
                        src[start:start+3]=value
                        expected[dest:dest+3]=value[::-1] if bgr else value
                self.assertGreater(scan.draw(False),0)
                self.assertTrue(out==expected)
                self.assertEqual(scan.draw(False),0)

    def test_exchange_skips_unread_frames_and_rejects_corrupt_indices(self):
        buf=bytearray(4096+3*panel.SIZE)
        buf[0]=1
        front=bytearray(panel.SIZE)
        scan=panel.Scan(front,bytearray(panel.SIZE),0,1,LIB)
        scan.bind(buf,LIB)
        writer=0
        for count in [1,3,4,2,6,1]:
            for i in range(count):
                self.assertNotEqual(writer,scan.current)
                start=4096+writer*panel.SIZE
                buf[start:start+4]=bytes([33,22,i+1,255])
                buf[0],writer=writer|4,buf[0]&3
            scan.draw(False)
            self.assertEqual(front[-3200:-3196],bytes([count,22,33,255]))
            self.assertEqual(scan.draw(False),0)
        buf[0]=7
        with self.assertRaises(ValueError):
            scan.draw(False)

    def test_rotated_frame_with_hole_and_partial_changes(self):
        w,h=1280,800
        raw=Image.linear_gradient('L').resize((w,h))
        image=Image.merge('RGB',(raw,raw.transpose(Image.Transpose.ROTATE_180),raw.rotate(90)))
        ImageDraw.Draw(image).rectangle((0,0,41,21),fill='#c2d813')
        out=bytearray(w*h*4)
        alpha=Image.new('L',(288,288))
        draw=ImageDraw.Draw(alpha)
        draw.ellipse((0,0,287,287),fill=255,outline=49)
        decoded=SimpleNamespace(mask=alpha.tobytes(),window=SimpleNamespace(pos=(40,158)))
        for bgr,fmt in enumerate(['RGBX','BGRX']):
            src=bytearray(112)+bytearray(image.tobytes('raw',fmt))
            scan=panel.Scan(out,src,112,bgr,LIB)
            self.assertEqual(scan.draw(True),w*h*4)
            self.assertEqual(scan.draw(False),0)
            def expected(hole):
                rgba=image.convert('RGBA')
                if hole:
                    tile=rgba.crop((40,158,328,446))
                    tile.putalpha(alpha.point(lambda v:255-v))
                    tile.paste((0,0,0,0),(0,0,288,288),alpha.point(lambda v:255 if v==255 else 0))
                    rgba.paste(tile,(40,158))
                return rgba.transpose(Image.Transpose.ROTATE_90).tobytes()
            self.assertTrue(out==expected(False))
            scan.draw(True,decoded)
            self.assertTrue(out==expected(True))
            image.putpixel((71,303),(98,23,32))
            image.putpixel((852,303),(102,38,42))
            src[112:]=image.tobytes('raw',fmt)
            scan.draw(False,decoded,1<<(303//32))
            self.assertTrue(out==expected(True))
            scan.cover(decoded)
            self.assertTrue(out==expected(False))
            self.assertEqual(scan.draw(False),0)
            with self.assertRaises(ValueError):
                scan.cover(SimpleNamespace(window=SimpleNamespace(pos=(993,0))))
            image=Image.new('RGB',(w,h),'#822b55')
            src[112:]=image.tobytes('raw',fmt)
            scan.draw(False)
            self.assertTrue(out==expected(False))
            self.assertEqual(scan.draw(False),0)


if __name__=='__main__':
    LIB=Path(sys.argv.pop(1)).resolve()
    unittest.main()
