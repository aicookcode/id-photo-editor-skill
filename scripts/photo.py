"""Deterministic crop/export and validation; no segmentation or face edits."""
import argparse
import io
import json
import math
from pathlib import Path
from PIL import Image, ImageOps, ImageDraw, ImageFilter, ImageChops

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

def white_samples(im):
    w,h = im.size
    return [im.getpixel((int(w*x),int(h*y))) for x,y in ((.02,.02),(.5,.02),(.98,.02),(.02,.25),(.98,.25))]

def calibrate_white(im):
    # Correct only nearly white neutral pixels connected to the outer border.
    # Keep a four-pixel safety buffer around non-white regions; no subject cutout.
    if im.mode != 'RGB': raise ValueError('RGB required')
    r,g,b=im.split()
    lo=ImageChops.darker(ImageChops.darker(r,g),b)
    hi=ImageChops.lighter(ImageChops.lighter(r,g),b)
    mask=ImageChops.multiply(lo.point(lambda x: 255 if x>=248 else 0),ImageChops.subtract(hi,lo).point(lambda x: 255 if x<=3 else 0))
    padded=ImageOps.expand(mask,border=1,fill=255)
    ImageDraw.floodfill(padded,(0,0),128)
    connected=padded.crop((1,1,im.width+1,im.height+1)).point(lambda x: 255 if x==128 else 0)
    safe=connected.filter(ImageFilter.MinFilter(9))
    out=Image.composite(Image.new('RGB',im.size,'white'),im,safe)
    changed=ImageChops.difference(out,im).convert('RGB')
    r,g,b=changed.split()
    count=ImageChops.lighter(ImageChops.lighter(r,g),b).point(lambda x: 255 if x else 0).histogram()[255]
    return out,count

def encode_white_jpeg(im):
    corrected,count=calibrate_white(im)
    for quality in (95,100,90,85,80,75,70,65,60,55,50,45,40):
        buf=io.BytesIO()
        corrected.save(buf,'JPEG',quality=quality,subsampling=0,dpi=(300,300))
        data=buf.getvalue()
        if len(data)>LIMIT: continue
        with Image.open(io.BytesIO(data)) as decoded:
            if all(x==(255,255,255) for x in white_samples(decoded.convert('RGB'))):
                return data,quality,count
    raise ValueError('White background samples or JPEG size failed after encoding; do not recolor subject or waive rule')

def export(source, destination, crown, chin, center):
    if Path(source).resolve() == Path(destination).resolve():
        raise ValueError('Keep source immutable')
    with Image.open(source) as raw:
        im = ImageOps.exif_transpose(raw).convert('RGB')
        box = crop_box(im.size,crown,chin,center)
        out = im.resize((W,H),Image.Resampling.LANCZOS,box=box)
        scale = H/(box[3]-box[1])
    data,quality,count=encode_white_jpeg(out)
    Path(destination).write_bytes(data)
    return {'crop_box':box,'scale_x':scale,'scale_y':scale,'quality':quality,'background_pixels_corrected':count}

def inspect(path, crown=None, chin=None):
    with Image.open(path) as im:
        im.load()
        w,h = im.size
        n = Path(path).stat().st_size
        rgb = im.convert('RGB')
        samples = white_samples(rgb)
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
