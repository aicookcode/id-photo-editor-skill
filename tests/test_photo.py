import sys
import tempfile
import unittest
from pathlib import Path
from PIL import Image, ImageDraw
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from photo import crop_box, export, inspect, calibrate_white, encode_white_jpeg

class PhotoTests(unittest.TestCase):
    def test_export(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'synthetic.png'; dst=Path(d)/'out.jpg'
            Image.new('RGB',(1200,1600),'white').save(src)
            transform=export(src,dst,300,980,600)
            self.assertEqual(transform['scale_x'],transform['scale_y'])
            report=inspect(dst,112,1200)
            self.assertTrue(report['numeric_pass'])
            self.assertFalse(inspect(dst)['numeric_pass'])
            self.assertFalse(inspect(src)['numeric_pass'])
    def test_near_white_only(self):
        im=Image.new('RGB',(200,200),(254,254,254))
        d=ImageDraw.Draw(im); d.rectangle((60,60,140,140),fill=(90,70,60))
        d.rectangle((90,90,100,100),fill=(254,254,254))
        out,count=calibrate_white(im)
        self.assertGreater(count,0)
        self.assertEqual(out.getpixel((10,10)),(255,255,255))
        self.assertEqual(out.getpixel((95,95)),(254,254,254))
        self.assertEqual(out.getpixel((59,100)),(254,254,254))
        self.assertEqual(out.getpixel((70,70)),(90,70,60))
        data,quality,count=encode_white_jpeg(im)
        import io
        with Image.open(io.BytesIO(data)) as decoded:
            self.assertEqual(decoded.getpixel((4,4)),(255,255,255))
        with self.assertRaises(ValueError): encode_white_jpeg(Image.new('RGB',(200,200),(220,220,220)))
    def test_outside(self):
        with self.assertRaises(ValueError): crop_box((100,100),0,90,50)
    def test_bad_landmarks(self):
        with self.assertRaises(ValueError): crop_box((100,100),70,30,50)
if __name__=='__main__': unittest.main()
