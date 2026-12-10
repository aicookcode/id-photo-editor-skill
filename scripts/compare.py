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
        if raw.mode!='RGB': raise ValueError('Only RGB source supported for protected pixel comparison')
        return ImageOps.exif_transpose(raw).copy()


def check_masks(original,editable,background=None):
    size=load_original(original).size; m=read_mask(editable,size)
    if background is not None:
        read_mask(background,size)  # Separate authorization for 05; never widens 03 mask.
    return m


# Conservative implementation limits, not government specifications or proof of identity.
# Use per-pixel maximum absolute RGB channel difference on the protected region.
MODEL_TOLERANCE = {'max_channel_delta':24, 'mean_channel_delta':4.0,
                   'p95_channel_delta':10, 'fraction_over_12':0.01}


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
        count=mask.histogram()[0]
        changed=sum(hist[1:]); allowed=ImageChops.multiply(delta,mask)
        # Multiplication produces extra zeroes in editable pixels. Exclude them
        # from the protected-region distribution and denominator.
        hist[0]-=a.width*a.height-count
        max_delta=protected.getextrema()[1]
        mean_delta=sum(i*n for i,n in enumerate(hist))/count
        cumulative=0
        p95=0
        for i,n in enumerate(hist):
            cumulative+=n
            if cumulative*100>=95*count:
                p95=i; break
        over12=sum(hist[13:]); fraction_over12=over12/count
        is_model_edit=bool(mask.getbbox())
        limits=MODEL_TOLERANCE.copy() if is_model_edit else {
            'max_channel_delta':0, 'mean_channel_delta':0.0,
            'p95_channel_delta':0, 'fraction_over_12':0.0}
        checks={'max_channel_delta':max_delta<=limits['max_channel_delta'],
                'mean_channel_delta':mean_delta<=limits['mean_channel_delta'],
                'p95_channel_delta':p95<=limits['p95_channel_delta'],
                'fraction_over_12':fraction_over12<=limits['fraction_over_12']}
        return {'status':'pass' if all(checks.values()) else 'fail','size':list(a.size),
                'policy':'minor-rgb-variation-v1' if is_model_edit else 'exact-no-edit',
                'protected_pixels':count,'protected_changed_pixels':changed,
                'protected_changed_fraction':changed/count,
                'protected_max_channel_delta':max_delta,
                'protected_mean_max_channel_delta':mean_delta,
                'protected_p95_max_channel_delta':p95,
                'protected_pixels_over_12':over12,
                'protected_fraction_over_12':fraction_over12,
                'protected_difference_bbox':protected.getbbox(),
                'editable_changed_pixels':sum(allowed.histogram()[1:]),
                'limits':limits,'checks':checks,
                'scope':'Decoded RGB pixels outside the authorized mask; numerical screening only, independent visual acceptance also required'}
    except (OSError,ValueError) as exc:
        return {'status':'unknown','reason':str(exc)}



def audit_model(original,candidate,editable=None):
    """Check actual candidate integrity; pixel correspondence is diagnostic only."""
    try:
        a=load_original(original)
        with Image.open(candidate) as raw:
            if raw.format!='PNG' or raw.mode!='RGB':
                raise ValueError('RGB PNG candidate required before stage 05')
            b=ImageOps.exif_transpose(raw).copy()
        if editable is not None:
            read_mask(editable,a.size)
        report={'status':'pass','policy':'reference-model-visual-fidelity',
                'original_size':list(a.size),'candidate_size':list(b.size),
                'same_canvas':a.size==b.size,
                'same_icc':a.info.get('icc_profile')==b.info.get('icc_profile'),
                'aspect_ratio_difference':abs((b.width/b.height)/(a.width/a.height)-1),
                'scope':'Candidate integrity only; independent visual fidelity review required'}
        if editable is None:
            pixel={'status':'unavailable','reason':'No reliable protected-pixel mask; visual region comparison required'}
        elif not report['same_canvas'] or not report['same_icc']:
            pixel={'status':'unavailable','reason':'Different canvas or color profile; exact pixel correspondence not established'}
        else:
            pixel=compare(original,candidate,editable)
        report['pixel_diagnostic']=pixel
        # Retain measured fields for reporting compatibility, not the diagnostic status.
        report.update({k:v for k,v in pixel.items() if k.startswith('protected_') or k in ('editable_changed_pixels','limits','checks')})
        return report
    except (OSError,ValueError) as exc:
        return {'status':'fail','reason':str(exc)}

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('original'); p.add_argument('candidate'); p.add_argument('editable_mask'); a=p.parse_args()
    print(json.dumps(compare(a.original,a.candidate,a.editable_mask),indent=2))
if __name__=='__main__': main()
