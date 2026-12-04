import sys
import tempfile
import unittest
from pathlib import Path
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gate import initialize, advance, check_edit, approve_retry

class GateTests(unittest.TestCase):
    def test_order_and_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); src=p/'src.png'; cand=p/'candidate.png'; st=p/'state.json'
            Image.new('RGB',(1200,1600),'white').save(src)
            Image.new('RGB',(1200,1600),'white').save(cand)
            initialize(st,src)
            with self.assertRaises(ValueError): advance(st,'edit','test',image=cand)
            advance(st,'rules','synthetic rules',passed=True)
            advance(st,'analysis','synthetic analysis',passed=True)
            with self.assertRaises(ValueError): advance(st,'edit','test',image=cand,source=src,mode='text-to-image')
            for i in range(4):
                check_edit(st)
                advance(st,'edit','synthetic edit',image=cand,source=src,mode='reference-edit')
                with self.assertRaises(ValueError): advance(st,'crop','skip',passed=True)
                advance(st,'fidelity','synthetic rejection')
                with self.assertRaises(ValueError): check_edit(st)
                with self.assertRaises(ValueError): advance(st,'edit','test',image=cand,source=src,mode='reference-edit')
                with self.assertRaises(ValueError): advance(st,'fidelity','skip',passed=True)
                with self.assertRaises(ValueError): approve_retry(st,'','synthetic plan')
                with self.assertRaises(ValueError): approve_retry(st,'synthetic approval','')
                if i < 3:
                    approve_retry(st,'synthetic user approval','synthetic plan')
                    with self.assertRaises(ValueError): approve_retry(st,'duplicate','synthetic plan')
    def test_delivery_and_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); src=p/'src.png'; cand=p/'candidate.png'; st=p/'state.json'; out=p/'out.jpg'
            Image.new('RGB',(1200,1600),'white').save(src)
            Image.new('RGB',(1200,1600),'white').save(cand)
            initialize(st,src)
            advance(st,'rules','synthetic rules',passed=True)
            advance(st,'analysis','synthetic analysis',passed=True)
            advance(st,'edit','synthetic edit',image=cand,source=src,mode='reference-edit')
            advance(st,'fidelity','synthetic review',passed=True)
            advance(st,'crop','synthetic landmarks',passed=True,image=out,crown=300,chin=980,center=600)
            with self.assertRaises(ValueError): advance(st,'numeric','bad landmarks',passed=True,crown=200,chin=1200)
            advance(st,'numeric','synthetic final landmarks',passed=True,crown=112,chin=1200)
            with self.assertRaises(ValueError): advance(st,'delivery','skip',passed=True)
            advance(st,'visual','synthetic review',passed=True)
            out.write_bytes(b'changed')
            with self.assertRaises(ValueError): advance(st,'delivery','test',passed=True)
if __name__=='__main__': unittest.main()
