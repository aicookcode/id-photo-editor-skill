import sys,tempfile,unittest,copy
from pathlib import Path
from PIL import Image,ImageDraw
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from test_profile_fixture import TEST_PROFILE
from photo import validate_spec,crop_box,export,inspect,calibrate_white,encode,correct_tone,tone_stats,validate_tone

class PhotoTests(unittest.TestCase):
    def test_hong_kong_regression(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); src=p/'synthetic.png'; dst=p/'out.jpg'; mask=p/'bg.png'
            Image.new('RGB',(1200,1600),'white').save(src); Image.new('L',(1200,1600),0).save(mask)
            tr=export(src,dst,300,980,600,TEST_PROFILE,mask)
            self.assertAlmostEqual(tr['scale_x'],tr['scale_y'])
            self.assertTrue(inspect(dst,112,1200,TEST_PROFILE)['numeric_pass'])
            self.assertFalse(inspect(dst,None,None,TEST_PROFILE)['numeric_pass'])
            self.assertFalse(inspect(src,112,1200,TEST_PROFILE)['numeric_pass'])
    def test_alternate_profile(self):
        s=dict(TEST_PROFILE,width=600,height=600,ratio=[1,1],format='PNG',background='visual',dpi=None,top=[.09,.1,.11],head=[.59,.6,.61],max_bytes=200000)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); src=p/'src.png'; dst=p/'out.png'; Image.new('RGB',(900,900),(220,220,220)).save(src)
            tr=export(src,dst,90,630,450,s)
            self.assertEqual(tr['crop_box'],(0,0,900,900))
            self.assertTrue(inspect(dst,60,420,s)['numeric_pass'])
            self.assertFalse(inspect(dst,60,420,TEST_PROFILE)['numeric_pass'])
    def test_near_white_only(self):
        im=Image.new('RGB',(200,200),(254,254,254)); d=ImageDraw.Draw(im); d.rectangle((60,60,140,140),fill=(90,70,60)); d.rectangle((90,90,100,100),fill=(254,254,254))
        allowed=Image.new('L',im.size,255); ImageDraw.Draw(allowed).rectangle((55,55,145,145),fill=0)
        out,count=calibrate_white(im,allowed)
        self.assertGreater(count,0); self.assertEqual(out.getpixel((10,10)),(255,255,255)); self.assertEqual(out.getpixel((95,95)),(254,254,254)); self.assertEqual(out.getpixel((59,100)),(254,254,254)); self.assertEqual(out.getpixel((70,70)),(90,70,60))
        with self.assertRaises(ValueError): encode(Image.new('RGB',(200,200),(220,220,220)),TEST_PROFILE,allowed)
    def test_bad_specs(self):
        for s in (None,{},dict(TEST_PROFILE,width=0),dict(TEST_PROFILE,ratio=[1,1]),dict(TEST_PROFILE,head=[.7,.6,.8]),dict(TEST_PROFILE,format='WEBP'),dict(TEST_PROFILE,background='#FEFEFE'),dict(TEST_PROFILE,extra=True),dict(TEST_PROFILE,max_bytes=True),dict(TEST_PROFILE,top=[0,.5,.5])):
            with self.subTest(s=s),self.assertRaises(ValueError): validate_spec(s)
    def test_outside_and_bad_landmarks(self):
        for landmarks in ((0,90,50),(70,30,50)):
            with self.assertRaises(ValueError): crop_box((100,100),*landmarks,TEST_PROFILE)
    def test_failure_no_file(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); src=p/'src.png'; dst=p/'out.jpg'; mask=p/'bg.png'; Image.new('RGB',(1200,1600),'white').save(src); Image.new('L',(1200,1600),0).save(mask)
            with self.assertRaises(ValueError): export(src,dst,300,980,600,dict(TEST_PROFILE,max_bytes=1),mask)
            self.assertFalse(dst.exists())
    def test_offcenter_even_when_existing_ratio_and_height_pass(self):
        box=crop_box((1200,1500),105,1100,570,TEST_PROFILE)
        self.assertAlmostEqual((box[0]+box[2])/2,570)
        self.assertNotEqual(box,(0,0,1200,1500))
        self.assertEqual(crop_box((1200,1500),105,1100,570,TEST_PROFILE,recenter=False),(0,0,1200,1500))
        with self.assertRaises(ValueError): crop_box((1200,1500),105,1100,100,TEST_PROFILE)
    def test_whole_frame_rotation_and_no_fill(self):
        s=dict(TEST_PROFILE,width=800,height=1000,format='PNG',background='visual',dpi=None)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); src=p/'src.png'; dst=p/'out.png'
            im=Image.new('RGB',(1400,1800),(220,220,220)); ImageDraw.Draw(im).rectangle((650,650,750,950),fill=(40,70,90)); im.save(src)
            tr=export(src,dst,500,1180,700,s,roll=4)
            self.assertEqual(tr['roll_degrees_ccw'],4)
            self.assertAlmostEqual(tr['scale_x'],tr['scale_y'])
            with Image.open(dst) as out: self.assertGreater(min(out.convert('L').getextrema()),0)
            report=inspect(dst,70,750,s,center=400); self.assertTrue(report['numeric_pass']); self.assertEqual(report['center_offset_px'],0)
            failed=p/'failed.png'
            with self.assertRaises(ValueError): export(src,failed,126,1350,700,s,roll=12)
            self.assertFalse(failed.exists())
    def test_tone_default_and_endpoint_protection(self):
        im=Image.new('RGB',(256,1)); im.putdata([(i,i,i) for i in range(256)])
        self.assertIs(correct_tone(im,1)[0],im)
        for gamma in (.8,1.25):
            out,report=correct_tone(im,gamma)
            self.assertEqual(tone_stats(im),tone_stats(out))
            self.assertEqual(out.getpixel((0,0)),(0,0,0))
            self.assertEqual(out.getpixel((255,0)),(255,255,255))
            values=[v[0] for v in out.getdata()]
            self.assertEqual(values,sorted(values))
            self.assertTrue(report['applied'])
            self.assertTrue(values[128]>128 if gamma<1 else values[128]<128)
        for invalid in (True,None,float('nan'),float('inf'),.7,1.3):
            with self.assertRaises(ValueError): validate_tone(invalid)
    def test_tone_export_with_white_background(self):
        s=dict(TEST_PROFILE,width=400,height=500,format='PNG',dpi=None)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); src=p/'src.png'; dst=p/'out.png'; mask=p/'bg.png'
            im=Image.new('RGB',(400,500),'white'); ImageDraw.Draw(im).rectangle((140,120,260,350),fill=(100,100,100)); im.save(src)
            Image.new('L',im.size,0).save(mask)
            r=export(src,dst,35,375,200,s,mask,tone_gamma=.9)
            self.assertTrue(r['tone_report']['applied'])
            self.assertEqual(r['tone_report']['before'],r['tone_report']['after'])
            with Image.open(dst) as out:
                self.assertGreater(out.getpixel((200,200))[0],100)
                self.assertEqual(out.getpixel((10,10)),(255,255,255))
            self.assertTrue(inspect(dst,35,375,s,center=200)['numeric_pass'])
if __name__=='__main__': unittest.main()
