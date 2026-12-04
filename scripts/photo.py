"""Deterministic crop/export and validation; no segmentation or face edits."""
import argparse
import io
import json
import math
from pathlib import Path
from PIL import Image, ImageOps

W, H, LIMIT = 1280, 1600, 5_000_000

def crop_box(size, crown, chin, center):
    if not all(map(math.isfinite, (crown, chin, center))) or not 0 <= crown < chin <= size[1] or not 0 <= center <= size[0]:
        raise ValueError('Invalid measured landmarks')
    height = (chin-crown)/.68
    width = height*W/H
    x = center-width/2
    y = crown-height*.07
    box = (x,y,x+width,y+height)
    if x < 0 or y < 0 or box[2] > size[0] or box[3] > size[1]:
        raise ValueError('Crop outside source; do not stretch or invent pixels')
    return box

def export(source, destination, crown, chin, center):
    if Path(source).resolve() == Path(destination).resolve():
        raise ValueError('Keep source immutable')
    with Image.open(source) as raw:
        im = ImageOps.exif_transpose(raw).convert('RGB')
        box = crop_box(im.size,crown,chin,center)
        out = im.resize((W,H),Image.Resampling.LANCZOS,box=box)
        scale = H/(box[3]-box[1])
    for quality in range(95,39,-5):
        buf = io.BytesIO()
        out.save(buf,'JPEG',quality=quality,subsampling=0,dpi=(300,300))
        if len(buf.getvalue()) <= LIMIT:
            Path(destination).write_bytes(buf.getvalue())
            return {'crop_box':box,'scale_x':scale,'scale_y':scale,'quality':quality}
    raise ValueError('JPEG exceeds limit')

def inspect(path, crown=None, chin=None):
    with Image.open(path) as im:
        im.load()
        w,h = im.size
        n = Path(path).stat().st_size
        rgb = im.convert('RGB')
        points = [(int(w*x),int(h*y)) for x,y in ((.02,.02),(.5,.02),(.98,.02),(.02,.25),(.98,.25))]
        samples = [rgb.getpixel(p) for p in points]
        checks = {'jpeg':im.format=='JPEG','dimensions':(w,h)==(W,H),'ratio':w*5==h*4,'bytes':n<=LIMIT,'rgb':im.mode=='RGB','top_margin':None,'head_height':None,'white_samples':all(p==(255,255,255) for p in samples)}
        if crown is not None and chin is not None:
            if not 0 <= crown < chin <= h: raise ValueError('Invalid final landmarks')
            checks.update(top_margin=.06<=crown/h<=.08,head_height=.64<=(chin-crown)/h<=.72)
        return {'format':im.format,'width':w,'height':h,'bytes':n,'mode':im.mode,'dpi':im.info.get('dpi'),'background_samples':samples,'top_fraction':None if crown is None else crown/h,'head_fraction':None if crown is None or chin is None else (chin-crown)/h,'checks':checks,'numeric_pass':all(v is True for v in checks.values()),'visual_and_official_acceptance':'not verified by script'}

def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='cmd',required=True)
    c=sub.add_parser('crop'); c.add_argument('source'); c.add_argument('destination'); c.add_argument('--crown',type=float,required=True); c.add_argument('--chin',type=float,required=True); c.add_argument('--center',type=float,required=True)
    i=sub.add_parser('inspect'); i.add_argument('path'); i.add_argument('--crown',type=float); i.add_argument('--chin',type=float)
    a=p.parse_args()
    result=export(a.source,a.destination,a.crown,a.chin,a.center) if a.cmd=='crop' else inspect(a.path,a.crown,a.chin)
    print(json.dumps(result,indent=2))
if __name__=='__main__': main()
