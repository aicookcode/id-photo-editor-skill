import sys
import tempfile
import unittest
from pathlib import Path
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from photo import crop_box, export, inspect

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
    def test_outside(self):
        with self.assertRaises(ValueError): crop_box((100,100),0,90,50)
    def test_bad_landmarks(self):
        with self.assertRaises(ValueError): crop_box((100,100),70,30,50)
if __name__=='__main__': unittest.main()
