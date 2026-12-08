"""Deterministic geometry, encoding and validation using the locked rule profile."""
import argparse
import io
import json
import math
from pathlib import Path
from PIL import Image, ImageOps, ImageDraw, ImageFilter, ImageChops

# Historical user-selected Hong Kong production profile; never silently used by gate.
HK_PROFILE = dict(width=1280,height=1600,ratio=[4,5],max_bytes=5_000_000,
                  format='JPEG',mode='RGB',top=[.06,.07,.08],head=[.64,.68,.72],
                  background='#FFFFFF',dpi=300)


def validate_spec(spec):
    if not isinstance(spec,dict) or set(spec)!=set(HK_PROFILE):
        raise ValueError('All profile fields must be explicitly supplied; unknown fields rejected')
    s=json.loads(json.dumps(spec,allow_nan=False))
    for key in ('width','height','max_bytes'):
        if type(s[key]) is not int or s[key]<=0: raise ValueError('Invalid '+key)
    # Resource ceiling, not an official photo requirement.
    if s['width']*s['height']>25_000_000: raise ValueError('Unsupported image size')
    ratio=s['ratio']
    if not isinstance(ratio,list) or len(ratio)!=2 or any(type(v) is not int or v<=0 for v in ratio):
        raise ValueError('Invalid ratio')
    if s['width']*ratio[1]!=s['height']*ratio[0]: raise ValueError('Dimensions conflict with ratio')
    if s['format'] not in ('JPEG','PNG') or s['mode']!='RGB': raise ValueError('Unsupported format or mode')
    if s['background'] not in ('#FFFFFF','visual'): raise ValueError('Unsupported background policy')
    if s['dpi'] is not None and (type(s['dpi']) is not int or not 1<=s['dpi']<=65535):
        raise ValueError('Invalid dpi')
    for key in ('top','head'):
        v=s[key]
        if not isinstance(v,list) or len(v)!=3 or any(type(x) not in (int,float) or not math.isfinite(x) for x in v):
            raise ValueError('Invalid '+key+' range')
        if not 0<=v[0]<=v[1]<=v[2]<=1 or (key=='head' and v[0]<=0): raise ValueError('Invalid '+key+' range')
    if s['top'][2]+s['head'][2]>1: raise ValueError('Top and head ranges conflict')
    return s


def _profile(spec):
    if spec is None: raise ValueError('Locked stage 01 profile required')
    return validate_spec(spec)


def crop_box(size,crown,chin,center,spec,*,recenter=True,allow_full=True):
    s=_profile(spec); w,h=size
    if not all(map(math.isfinite,(crown,chin,center))) or not 0<=crown<chin<=h or not 0<=center<=w:
        raise ValueError('Invalid measured landmarks')
    W,H=s['width'],s['height']; top,head=s['top'],s['head']
    if allow_full and w*H==h*W and (not recenter or abs(center-w/2)<=.5) and top[0]<=crown/h<=top[2] and head[0]<=(chin-crown)/h<=head[2]:
        return (0,0,w,h)
    height=(chin-crown)/head[1]; width=height*W/H
    x=center-width/2; y=crown-height*top[1]; box=(x,y,x+width,y+height)
    if x<0 or y<0 or box[2]>w or box[3]>h:
        # An off-center subject may need a smaller crop within the locked ranges.
        # Keep the subject centered, rather than shifting the target to fit.
        span=chin-crown
        low=span/head[2]
        high=min(span/head[0],h,2*min(center,w-center)*H/W)
        if top[0]>0: high=min(high,crown/top[0])
        if top[2]<1: high=min(high,(h-crown)/(1-top[2]))
        if low>high or high<=0: raise ValueError('Crop outside source; do not stretch or invent pixels')
        height=min(max(height,low),high); width=height*W/H
        y_min=max(0,crown-height*top[2]); y_max=min(h-height,crown-height*top[0])
        if y_min>y_max+1e-8: raise ValueError('No safe centered crop within locked ranges')
        y=min(max(crown-height*top[1],y_min),y_max); x=center-width/2
        box=(x,y,x+width,y+height)
        if min(x,y)<-1e-8 or box[2]>w+1e-8 or box[3]>h+1e-8: raise ValueError('Crop outside source')
    return box


def validate_roll(angle):
    if type(angle) not in (int,float) or not math.isfinite(angle) or abs(angle)>=90:
        raise ValueError('Invalid whole-frame rotation angle')
    return float(angle)


def rotated_canvas(im,angle):
    angle=validate_roll(angle)
    if not angle: return im.copy()
    out=im.rotate(angle,Image.Resampling.BICUBIC,expand=False,fillcolor=(0,0,0))
    out.info.update(im.info)
    return out


def check_rotated_crop(size,box,angle,output_size):
    if not angle: return
    # Check inverse-transformed crop corners including interpolation support.
    # Never export pixels filled outside the source, including filter fringes.
    w,h=size; cx,cy=w/2,h/2; a=math.radians(angle); c=math.cos(a); t=math.sin(a)
    x0,y0,x1,y1=box
    margin=3*max(1,(x1-x0)/output_size[0],(y1-y0)/output_size[1])+3
    for x in (x0-margin,x1+margin):
        for y in (y0-margin,y1+margin):
            sx=c*(x-cx)-t*(y-cy)+cx; sy=t*(x-cx)+c*(y-cy)+cy
            if not (0<=sx<=w and 0<=sy<=h):
                raise ValueError('Rotated crop would use outside-source pixels; retake or revise plan')


def validate_tone(gamma):
    # Conservative implementation limit, not an official acceptance threshold.
    if type(gamma) not in (int,float) or not math.isfinite(gamma) or not .8<=gamma<=1.25:
        raise ValueError('Tone gamma must be finite and within 0.8 to 1.25')
    return float(gamma)


def tone_stats(im):
    # Endpoint counts are descriptive only; white background and dark hair
    # may be genuine. They do not diagnose subject exposure.
    hist=im.convert('RGB').histogram()
    return {'channel_zero':[hist[i*256] for i in range(3)],
            'channel_255':[hist[i*256+255] for i in range(3)],
            'pixels':im.width*im.height}


def correct_tone(im,gamma):
    gamma=validate_tone(gamma)
    if im.mode!='RGB': raise ValueError('RGB required for tone correction')
    if gamma==1: return im,{'gamma':gamma,'applied':False}
    # Monotonic point curve; endpoints fixed and no new 0/255 values.
    # No smoothing, sharpening, generated detail, or local geometry changes.
    lut=[0]+[min(254,max(1,round(255*(x/255)**gamma))) for x in range(1,255)]+[255]
    out=im.point(lut*3); out.info.update(im.info)
    before=tone_stats(im); after=tone_stats(out)
    if before!=after: raise ValueError('Tone correction changed channel endpoint counts')
    return out,{'gamma':gamma,'applied':True,'before':before,'after':after}


def white_samples(im):
    w,h=im.size
    return [im.getpixel((int(w*x),int(h*y))) for x,y in ((.02,.02),(.5,.02),(.98,.02),(.02,.25),(.98,.25))]


def calibrate_white(im,allowed):
    # Correct only near-white, neutral, border-connected pixels inside the
    # explicitly authorized background mask. No foreground cutout/compositing.
    if im.mode!='RGB' or allowed.mode!='L' or allowed.size!=im.size: raise ValueError('RGB image and matching L mask required')
    r,g,b=im.split(); lo=ImageChops.darker(ImageChops.darker(r,g),b); hi=ImageChops.lighter(ImageChops.lighter(r,g),b)
    mask=ImageChops.multiply(lo.point(lambda x:255 if x>=248 else 0),ImageChops.subtract(hi,lo).point(lambda x:255 if x<=3 else 0))
    mask=ImageChops.multiply(mask,allowed)
    padded=ImageOps.expand(mask,border=1,fill=255); ImageDraw.floodfill(padded,(0,0),128)
    connected=padded.crop((1,1,im.width+1,im.height+1)).point(lambda x:255 if x==128 else 0)
    safe=connected.filter(ImageFilter.MinFilter(9))
    out=Image.composite(Image.new('RGB',im.size,'white'),im,safe)
    out.info.update(im.info)
    r,g,b=ImageChops.difference(out,im).split()
    count=ImageChops.lighter(ImageChops.lighter(r,g),b).point(lambda x:255 if x else 0).histogram()[255]
    return out,count


def encode(im,spec,background_mask):
    s=_profile(spec); count=0
    if s['background']=='#FFFFFF':
        if background_mask is None: raise ValueError('Explicit authorized background mask required (black if no correction allowed)')
        im,count=calibrate_white(im,background_mask)
    options={'dpi':(s['dpi'],s['dpi'])} if s['dpi'] is not None else {}
    if im.info.get('icc_profile'): options['icc_profile']=im.info['icc_profile']
    for quality in ((95,100,90,85,80,75,70,65,60,55,50,45,40) if s['format']=='JPEG' else (None,)):
        buf=io.BytesIO()
        if quality is None: im.save(buf,'PNG',optimize=True,**options)
        else: im.save(buf,'JPEG',quality=quality,subsampling=0,**options)
        data=buf.getvalue()
        if len(data)>s['max_bytes']: continue
        with Image.open(io.BytesIO(data)) as decoded:
            if s['background']=='#FFFFFF' and not all(x==(255,255,255) for x in white_samples(decoded.convert('RGB'))): continue
        return data,quality,count
    raise ValueError('Encoded size or white samples failed; do not waive rule or alter protected regions')


def export(source,destination,crown,chin,center,spec,background_mask=None,*,roll=0,recenter=True,tone_gamma=1):
    s=_profile(spec); src=Path(source).resolve(); dst=Path(destination).resolve()
    if dst==src or dst.exists(): raise ValueError('Keep source and existing files immutable')
    with Image.open(src) as raw:
        im=ImageOps.exif_transpose(raw).convert('RGB')
        roll=validate_roll(roll)
        W,H=s['width'],s['height']
        box=crop_box(im.size,crown,chin,center,s,recenter=recenter,allow_full=not roll)
        check_rotated_crop(im.size,box,roll,(W,H))
        out=rotated_canvas(im,roll).resize((W,H),Image.Resampling.LANCZOS,box=box)
        sx=W/(box[2]-box[0]); sy=H/(box[3]-box[1])
        if not math.isclose(sx,sy,rel_tol=1e-10): raise ValueError('Non-uniform scaling prohibited')
        bg=None
        if background_mask is not None:
            from compare import read_mask
            bg=read_mask(background_mask,im.size)
            if roll:
                bg=bg.filter(ImageFilter.MinFilter(9)).rotate(roll,Image.Resampling.NEAREST,expand=False,fillcolor=0)
            bg=bg.resize((W,H),Image.Resampling.BOX,box=box).point(lambda x:255 if x==255 else 0)
            # Erode after resampling to protect uncertain interpolation boundaries.
            bg=bg.filter(ImageFilter.MinFilter(9))
    out,tone_report=correct_tone(out,tone_gamma)
    data,quality,count=encode(out,s,bg)
    projected_crown=(crown-box[1])*sy; projected_chin=(chin-box[1])*sy
    with Image.open(io.BytesIO(data)) as result:
        report=_inspect(result,len(data),projected_crown,projected_chin,s)
    if not report['numeric_pass']: raise ValueError('Pre-export check failed: '+json.dumps(report['checks']))
    with dst.open('xb') as f: f.write(data)
    return {'roll_degrees_ccw':roll,'recenter':recenter,'projected_center_x':(center-box[0])*sx,'crop_box':box,'scale_x':sx,'scale_y':sy,'quality':quality,'background_pixels_corrected':count,'tone_report':tone_report,'profile':s}


def _inspect(im,n,crown,chin,s):
    im.load(); w,h=im.size; samples=white_samples(im.convert('RGB'))
    checks={'format':im.format==s['format'],'dimensions':(w,h)==(s['width'],s['height']),
            'ratio':w*s['ratio'][1]==h*s['ratio'][0],'bytes':0<n<=s['max_bytes'],'rgb':im.mode==s['mode'],
            'top_margin':None,'head_height':None}
    if s['background']=='#FFFFFF': checks['white_samples']=all(p==(255,255,255) for p in samples)
    if s['dpi'] is not None:
        dpi=im.info.get('dpi'); checks['dpi']=bool(dpi and all(abs(x-s['dpi'])<=.1 for x in dpi))
    if crown is not None and chin is not None:
        if not all(map(math.isfinite,(crown,chin))) or not 0<=crown<chin<=h: raise ValueError('Invalid final landmarks')
        checks.update(top_margin=s['top'][0]<=crown/h<=s['top'][2],head_height=s['head'][0]<=(chin-crown)/h<=s['head'][2])
    return {'format':im.format,'width':w,'height':h,'bytes':n,'mode':im.mode,'dpi':im.info.get('dpi'),
            'background_samples':samples,'tone_stats':tone_stats(im),'top_fraction':None if crown is None else crown/h,
            'head_fraction':None if crown is None or chin is None else (chin-crown)/h,'checks':checks,
            'numeric_pass':all(v is True for v in checks.values()),'profile':s,
            'visual_and_official_acceptance':'not verified by script'}


def inspect(path,crown,chin,spec,*,center=None):
    s=_profile(spec)
    with Image.open(path) as im:
        report=_inspect(im,Path(path).stat().st_size,crown,chin,s)
        if center is not None:
            if type(center) not in (int,float) or not math.isfinite(center) or not 0<=center<=im.width:
                raise ValueError('Invalid final horizontal center')
            report.update(center_x=center,center_offset_px=center-im.width/2,center_offset_fraction=(center-im.width/2)/im.width)
        return report


def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='cmd',required=True)
    c=sub.add_parser('crop'); c.add_argument('source'); c.add_argument('destination'); c.add_argument('--crown',type=float,required=True); c.add_argument('--chin',type=float,required=True); c.add_argument('--center',type=float,required=True); c.add_argument('--background-mask')
    i=sub.add_parser('inspect'); i.add_argument('path'); i.add_argument('--crown',type=float,required=True); i.add_argument('--chin',type=float,required=True); i.add_argument('--center',type=float,required=True)
    for cmd in (c,i): cmd.add_argument('--spec',required=True)
    a=p.parse_args(); s=json.loads(Path(a.spec).read_text())
    result=export(a.source,a.destination,a.crown,a.chin,a.center,s,a.background_mask) if a.cmd=='crop' else inspect(a.path,a.crown,a.chin,s,center=a.center)
    print(json.dumps(result,indent=2))
if __name__=='__main__': main()
