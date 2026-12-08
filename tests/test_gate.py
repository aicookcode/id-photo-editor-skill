import sys,tempfile,unittest,json
from pathlib import Path
from PIL import Image,ImageDraw
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gate import initialize,advance,check_edit,approve_retry,audit_fidelity,read_spec_file,preview_geometry
from photo import HK_PROFILE
from compare import compare,check_masks

class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); p=Path(self.tmp.name)
        self.src=p/'src.png'; self.cand=p/'candidate.png'; self.st=p/'state.json'; self.out=p/'out.jpg'; self.mask=p/'mask.png'; self.bg=p/'bg.png'
        Image.new('RGB',(1200,1600),'white').save(self.src); Image.new('RGB',(1200,1600),'white').save(self.cand)
        m=Image.new('L',(1200,1600),0); ImageDraw.Draw(m).rectangle((0,0,99,1599),fill=255); m.save(self.mask); Image.new('L',(1200,1600),0).save(self.bg)
        initialize(self.st,self.src)
    def setup_rules(self):
        advance(self.st,'rules','synthetic rules',passed=True,spec=HK_PROFILE)
        advance(self.st,'analysis','synthetic plan',passed=True,editable_mask=self.mask,background_mask=self.bg)
    def edit(self):
        return advance(self.st,'edit','synthetic edit',image=self.cand,source=self.src,mode='reference-edit')
    def test_order_and_reference(self):
        with self.assertRaises(ValueError): self.edit()
        with self.assertRaises(ValueError): advance(self.st,'rules','missing',passed=True)
        self.setup_rules()
        with self.assertRaises(ValueError): advance(self.st,'edit','test',image=self.cand,source=self.src,mode='text-to-image')
        for i in range(4):
            check_edit(self.st); self.edit()
            with self.assertRaises(ValueError): advance(self.st,'crop','skip',passed=True)
            d=advance(self.st,'fidelity','visual rejection')
            self.assertTrue(d['awaiting_confirmation']); self.assertEqual(d['fidelity_report']['status'],'pass')
            with self.assertRaises(ValueError): check_edit(self.st)
            with self.assertRaises(ValueError): self.edit()
            with self.assertRaises(ValueError): advance(self.st,'fidelity','skip',passed=True)
            with self.assertRaises(ValueError): approve_retry(self.st,'','plan')
            with self.assertRaises(ValueError): approve_retry(self.st,'approval','')
            if i<3:
                approve_retry(self.st,'synthetic approval','plan')
                with self.assertRaises(ValueError): approve_retry(self.st,'duplicate','plan')
    def test_delivery_and_mutation(self):
        self.setup_rules(); self.edit(); advance(self.st,'fidelity','visual pass',passed=True)
        with self.assertRaises(ValueError): advance(self.st,'crop','override',passed=True,image=self.out,crown=300,chin=980,center=600,spec=dict(HK_PROFILE,width=5))
        advance(self.st,'crop','landmarks',passed=True,image=self.out,crown=300,chin=980,center=600)
        with self.assertRaises(ValueError): advance(self.st,'numeric','bad landmarks',passed=True,crown=200,chin=1200,center=640)
        d=advance(self.st,'numeric','independent landmarks',passed=True,crown=112,chin=1200,center=640)
        self.assertEqual(d['transform']['profile'],d['numeric_report']['profile'])
        with self.assertRaises(ValueError): advance(self.st,'delivery','skip',passed=True)
        advance(self.st,'visual','visual pass',passed=True); self.out.write_bytes(b'changed')
        with self.assertRaises(ValueError): advance(self.st,'delivery','test',passed=True)
    def test_protected_pixel_failure(self):
        self.setup_rules(); im=Image.open(self.cand); im.putpixel((600,600),(254,255,255)); im.save(self.cand); self.edit()
        d=advance(self.st,'fidelity','visual pass',passed=True)
        self.assertTrue(d['awaiting_confirmation']); self.assertEqual(d['fidelity_report']['protected_changed_pixels'],1)
        with self.assertRaises(ValueError): advance(self.st,'crop','skip',passed=True)
    def test_allowed_edit(self):
        self.setup_rules(); im=Image.open(self.cand); im.putpixel((10,600),(240,255,255)); im.save(self.cand); self.edit()
        preliminary=audit_fidelity(self.st); d=advance(self.st,'fidelity','visual pass',passed=True)
        self.assertEqual(preliminary,d['fidelity_report']); self.assertEqual(d['stage'],4); self.assertEqual(d['fidelity_report']['editable_changed_pixels'],1)
    def test_canvas_unknown(self):
        self.setup_rules(); Image.new('RGB',(600,800),'white').save(self.cand); self.edit()
        d=advance(self.st,'fidelity','visual pass',passed=True)
        self.assertEqual(d['fidelity_report']['status'],'unknown'); self.assertTrue(d['awaiting_confirmation'])
    def test_mask_invalid(self):
        advance(self.st,'rules','rules',passed=True,spec=HK_PROFILE)
        with self.assertRaises(ValueError): advance(self.st,'analysis','no mask',passed=True)
        Image.new('L',(1200,1600),255).save(self.mask)
        with self.assertRaises(ValueError): advance(self.st,'analysis','all editable',passed=True,editable_mask=self.mask,background_mask=self.bg)
    def test_profile_tampering(self):
        self.setup_rules(); d=json.loads(self.st.read_text()); d['profile']['max_bytes']=99; self.st.write_text(json.dumps(d))
        with self.assertRaises(ValueError): check_edit(self.st)
    def test_mask_tampering(self):
        self.setup_rules(); Image.new('L',(1200,1600),0).save(self.mask)
        with self.assertRaises(ValueError): check_edit(self.st)
    def test_background_mask_does_not_authorize_stage03(self):
        bg=Image.open(self.bg); bg.putpixel((600,600),255); bg.save(self.bg); self.setup_rules()
        im=Image.open(self.cand); im.putpixel((600,600),(254,255,255)); im.save(self.cand); self.edit()
        d=advance(self.st,'fidelity','visual pass',passed=True)
        self.assertEqual(d['fidelity_report']['protected_changed_pixels'],1)
    def test_no_edit_dynamic_gate(self):
        s=dict(HK_PROFILE,width=600,height=800,ratio=[3,4],format='PNG',background='visual',dpi=None,top=[.09,.1,.11],head=[.59,.6,.61])
        Image.new('L',(1200,1600),0).save(self.mask); self.cand.unlink()
        advance(self.st,'rules','other rules',passed=True,spec=s)
        advance(self.st,'analysis','program only',passed=True,editable_mask=self.mask)
        advance(self.st,'edit','lossless copy',image=self.cand,source=self.src,mode='no-edit')
        self.assertEqual(audit_fidelity(self.st)['status'],'pass')
        advance(self.st,'fidelity','visual pass',passed=True)
        out=self.out.with_suffix('.png')
        advance(self.st,'crop','landmarks',passed=True,image=out,crown=160,chin=1120,center=600)
        d=advance(self.st,'numeric','independent landmarks',passed=True,crown=80,chin=560,center=300)
        self.assertEqual(d['numeric_report']['profile'],s)
        self.assertTrue(d['numeric_report']['numeric_pass'])
    def test_no_edit_with_visual_mask_rejected(self):
        self.setup_rules(); self.cand.unlink()
        with self.assertRaises(ValueError): advance(self.st,'edit','skip',image=self.cand,source=self.src,mode='no-edit')
        self.assertFalse(self.cand.exists())
    def test_wrong_mask_size(self):
        Image.new('L',(10,10),0).save(self.mask)
        with self.assertRaises(ValueError): check_masks(self.src,self.mask)
    def test_duplicate_profile_fields(self):
        p=self.st.with_name('duplicate.json'); p.write_text('{"width":600,"width":1200}')
        with self.assertRaisesRegex(ValueError,'Duplicate'): read_spec_file(p)
    def test_icc_profile_changed(self):
        self.setup_rules(); im=Image.open(self.cand); im.save(self.cand,icc_profile=b'changed'); self.edit()
        self.assertEqual(audit_fidelity(self.st)['status'],'unknown')
    def test_rotation_planned_at_analysis_and_preview_after_fidelity(self):
        advance(self.st,'rules','rules',passed=True,spec=HK_PROFILE)
        with self.assertRaises(ValueError): advance(self.st,'analysis','bad angle',passed=True,editable_mask=self.mask,background_mask=self.bg,roll=90)
        advance(self.st,'analysis','whole frame roll plan',passed=True,editable_mask=self.mask,background_mask=self.bg,roll=3,recenter=True)
        preview=self.st.with_name('preview.png')
        with self.assertRaises(ValueError): preview_geometry(self.st,preview)
        self.edit(); advance(self.st,'fidelity','visual pass',passed=True)
        self.assertEqual(preview_geometry(self.st,preview)['roll_degrees_ccw'],3)
        with self.assertRaises(ValueError): advance(self.st,'crop','override',passed=True,image=self.out,crown=400,chin=1080,center=600,roll=0)
        d=advance(self.st,'crop','preview landmarks',passed=True,image=self.out,crown=400,chin=1080,center=600)
        self.assertEqual(d['transform']['roll_degrees_ccw'],3)
        d=advance(self.st,'numeric','final landmarks',passed=True,crown=112,chin=1200,center=640)
        self.assertEqual(d['numeric_report']['center_offset_px'],0)
    def test_rotation_plan_tampering(self):
        self.setup_rules(); d=json.loads(self.st.read_text()); d['roll_degrees_ccw']=4; self.st.write_text(json.dumps(d))
        with self.assertRaises(ValueError): check_edit(self.st)
    def test_tone_locked_and_no_edit_path(self):
        Image.new('L',(1200,1600),0).save(self.mask); self.cand.unlink()
        advance(self.st,'rules','rules',passed=True,spec=HK_PROFILE)
        with self.assertRaises(ValueError):
            advance(self.st,'analysis','bad tone',passed=True,editable_mask=self.mask,background_mask=self.bg,tone_gamma=2)
        advance(self.st,'analysis','explicit whole-frame authorization',passed=True,editable_mask=self.mask,background_mask=self.bg,tone_gamma=.9)
        advance(self.st,'edit','no visual edit',image=self.cand,source=self.src,mode='no-edit')
        self.assertEqual(audit_fidelity(self.st)['status'],'pass')
        advance(self.st,'fidelity','visual pass',passed=True)
        with self.assertRaises(ValueError):
            advance(self.st,'crop','override',passed=True,image=self.out,crown=300,chin=980,center=600,tone_gamma=1.1)
        d=advance(self.st,'crop','locked tone',passed=True,image=self.out,crown=300,chin=980,center=600)
        self.assertEqual(d['transform']['tone_report']['gamma'],.9)
        self.assertTrue(d['transform']['tone_report']['applied'])
        d=advance(self.st,'numeric','final landmarks',passed=True,crown=112,chin=1200,center=640)
        self.assertTrue(d['numeric_report']['numeric_pass'])
        self.assertIn('tone_stats',d['numeric_report'])
    def test_tone_plan_tampering(self):
        self.setup_rules(); d=json.loads(self.st.read_text()); d['tone_gamma']=.9; self.st.write_text(json.dumps(d))
        with self.assertRaises(ValueError): check_edit(self.st)
if __name__=='__main__': unittest.main()
