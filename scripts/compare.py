"""Independent local pixel audit before geometry changes. No biometric matching."""
import argparse
import json
from PIL import Image, ImageOps, ImageChops


def read_mask(path,size):
    with Image.open(path) as raw:
        if raw.format!='PNG' or raw.mode!='L' or raw.size!=size or raw.getexif().get(274,1)!=1:
            raise ValueError('Mask must be same-canvas grayscale PNG')
        mask=raw.copy()
    hist=mask.histogram()
    if sum(hist[1:255]) or not hist[0]: raise ValueError('Binary mask required; protected region cannot be empty')
    return mask


def load_original(path):
    with Image.open(path) as raw:
        if raw.mode!='RGB': raise ValueError('Only RGB source supported for strict pixel comparison')
        return ImageOps.exif_transpose(raw).copy()


def check_masks(original,editable,background=None):
    size=load_original(original).size; m=read_mask(editable,size)
    if background is not None:
        read_mask(background,size)  # Separate authorization for 05; never widens 03 mask.
    return m


def compare(original,candidate,editable):
    try:
        a=load_original(original); mask=read_mask(editable,a.size)
        with Image.open(candidate) as raw:
            if raw.format!='PNG' or raw.mode!='RGB': raise ValueError('Lossless RGB PNG candidate required before stage 05')
            b=ImageOps.exif_transpose(raw).copy()
        if a.info.get('icc_profile')!=b.info.get('icc_profile'):
            raise ValueError('Color profile changed; appearance correspondence cannot be confirmed')
        if a.size!=b.size: raise ValueError('Canvas changed before geometry stage; pixel correspondence cannot be established')
        r,g,bl=ImageChops.difference(a,b).split()
        delta=ImageChops.lighter(ImageChops.lighter(r,g),bl)
        protected=ImageChops.multiply(delta,ImageOps.invert(mask)); hist=protected.histogram()
        changed=sum(hist[1:]); allowed=ImageChops.multiply(delta,mask)
        return {'status':'pass' if changed==0 else 'fail','size':list(a.size),
                'protected_pixels':mask.histogram()[0],'protected_changed_pixels':changed,
                'protected_max_channel_delta':protected.getextrema()[1],
                'protected_difference_bbox':protected.getbbox(),
                'editable_changed_pixels':sum(allowed.histogram()[1:]),
                'scope':'Decoded RGB pixels outside the authorized mask; not identity or visual proof'}
    except (OSError,ValueError) as exc:
        return {'status':'unknown','reason':str(exc)}


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('original'); p.add_argument('candidate'); p.add_argument('editable_mask'); a=p.parse_args()
    print(json.dumps(compare(a.original,a.candidate,a.editable_mask),indent=2))
if __name__=='__main__': main()
