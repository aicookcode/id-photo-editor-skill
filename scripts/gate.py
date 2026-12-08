"""Private sequential gate; visual attestations are not identity proof."""
import argparse
import hashlib
import json
from pathlib import Path
from photo import export, inspect, validate_spec, validate_roll, rotated_canvas, validate_tone
from compare import compare, check_masks, load_original

ROOT=Path(__file__).resolve().parents[1]
STEPS=('rules','analysis','edit','fidelity','crop','numeric','visual','delivery')

def private(path):
    p=Path(path).resolve()
    if p==ROOT or ROOT in p.parents: raise ValueError('Private files must be outside the skill repository')
    return p

def digest(path): return hashlib.sha256(private(path).read_bytes()).hexdigest()

def spec_digest(spec):
    return hashlib.sha256(json.dumps(validate_spec(spec),sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def roll_digest(angle,recenter,tone_gamma=1):
    if type(recenter) is not bool: raise ValueError('Invalid stage 02 centering decision')
    return hashlib.sha256(json.dumps([validate_roll(angle),recenter,validate_tone(tone_gamma)]).encode()).hexdigest()

def save(p,d): p.write_text(json.dumps(d,indent=2))

def load(state):
    p=private(state); d=json.loads(p.read_text())
    if digest(d['original'])!=d['original_sha']: raise ValueError('Original changed')
    if d['stage']>=1:
        if spec_digest(d['profile'])!=d['profile_sha']: raise ValueError('Locked stage 01 profile changed')
    if d['stage']>=2:
        if 'roll_degrees_ccw' not in d or validate_roll(d['roll_degrees_ccw'])!=d['roll_degrees_ccw']:
            raise ValueError('Missing stage 02 geometry plan')
        if 'tone_gamma' not in d or d.get('roll_sha')!=roll_digest(d['roll_degrees_ccw'],d.get('recenter'),d['tone_gamma']): raise ValueError('Locked stage 02 geometry or tone plan changed; old states require a new task')
    for key in ('editable_mask','background_mask','candidate','output'):
        if key in d and digest(d[key])!=d[key+'_sha']: raise ValueError(key+' changed')
    return p,d

def initialize(state,original):
    p=private(state)
    if p.exists(): raise ValueError('State already exists')
    src=private(original)
    save(p,{'original':str(src),'original_sha':digest(src),'stage':0,'attempts':0,'events':[]})

def bind_masks(p,d,editable,background):
    if not editable: raise ValueError('Stage 02 authorized edit mask required')
    e=private(editable); b=private(background) if background else None
    if d['profile']['background']=='#FFFFFF' and b is None: raise ValueError('Explicit background mask required; black if no correction allowed')
    if d['profile']['background']=='visual' and b is not None: raise ValueError('No background calibration authorized by profile')
    if e in (p,private(d['original'])) or b in (p,private(d['original'])): raise ValueError('Masks must be separate files')
    check_masks(d['original'],e,b)
    d.update(editable_mask=str(e),editable_mask_sha=digest(e))
    if b is None:
        d.pop('background_mask',None); d.pop('background_mask_sha',None)
    else: d.update(background_mask=str(b),background_mask_sha=digest(b))

def check_edit(state):
    _,d=load(state)
    if d['stage']!=2 or d.get('awaiting_confirmation'): raise ValueError('Edit not allowed at this stage')
    if d['attempts'] and d.get('approved_attempt')!=d['attempts']+1: raise ValueError('Explicit user confirmation required before retry')
    check_masks(d['original'],d['editable_mask'],d.get('background_mask'))
    return d

def approve_retry(state,evidence,plan,*,editable_mask=None,background_mask=None):
    p,d=load(state)
    if not d.get('awaiting_confirmation') or d['stage']!=3: raise ValueError('No failed fidelity review awaiting confirmation')
    if not evidence.strip() or not plan.strip(): raise ValueError('User confirmation and approved plan required')
    if editable_mask is not None or background_mask is not None:
        bind_masks(p,d,editable_mask or d['editable_mask'],background_mask or d.get('background_mask'))
    d['events'].append({'step':'approve-retry','evidence':evidence,'plan':plan,'attempt':d['attempts']+1,
                        'editable_mask_sha':d['editable_mask_sha'],'background_mask_sha':d.get('background_mask_sha')})
    d.update(awaiting_confirmation=False,approved_attempt=d['attempts']+1,stage=2)
    save(p,d); return d

def audit_fidelity(state):
    _,d=load(state)
    if d['stage']!=3 or d.get('awaiting_confirmation'): raise ValueError('No current candidate for stage 04')
    report=compare(d['original'],d['candidate'],d['editable_mask'])
    report.update(original_sha=d['original_sha'],candidate_sha=d['candidate_sha'],mask_sha=d['editable_mask_sha'])
    return report

def advance(state,step,evidence,*,image=None,mode=None,source=None,passed=False,crown=None,chin=None,center=None,
            spec=None,editable_mask=None,background_mask=None,roll=None,recenter=None,tone_gamma=None):
    p,d=load(state)
    if d.get('awaiting_confirmation'): raise ValueError('Awaiting explicit user confirmation; use approve-retry')
    if d['stage']>=len(STEPS) or STEPS[d['stage']]!=step: raise ValueError('Wrong stage or already finished')
    if not evidence.strip(): raise ValueError('Evidence required')
    if step!='rules' and spec is not None: raise ValueError('Profile may only be supplied during stage 01')
    if step!='analysis' and (editable_mask is not None or background_mask is not None): raise ValueError('Masks may only be bound during stage 02 or approved retry')
    if (roll is not None or recenter is not None or tone_gamma is not None) and step!='analysis': raise ValueError('Geometry and tone may only be planned in stage 02')
    if step=='rules':
        if not passed: raise ValueError('Rules not confirmed')
        d['profile']=validate_spec(spec); d['profile_sha']=spec_digest(d['profile'])
    elif step=='analysis':
        if not passed: raise ValueError('Analysis not confirmed')
        bind_masks(p,d,editable_mask,background_mask)
        angle=validate_roll(0 if roll is None else roll)
        center_decision=False if recenter is None else recenter
        gamma=validate_tone(1 if tone_gamma is None else tone_gamma)
        d.update(roll_degrees_ccw=angle,recenter=center_decision,tone_gamma=gamma,roll_sha=roll_digest(angle,center_decision,gamma))
    elif step=='edit':
        check_edit(state)
        if mode not in ('reference-edit','no-edit') or not source or digest(source)!=d['original_sha'] or not image:
            raise ValueError('Verified original reference-image edit required; text generation forbidden')
        candidate=private(image)
        if candidate in (private(d['original']),p,private(d['editable_mask'])) or ('background_mask' in d and candidate==private(d['background_mask'])):
            raise ValueError('Candidate must be separate')
        if mode=='no-edit':
            mask=check_masks(d['original'],d['editable_mask'],d.get('background_mask'))
            if mask.getbbox(): raise ValueError('No-edit requires empty stage 03 mask')
            if candidate.exists(): raise ValueError('No-edit candidate must be a new file')
            im=load_original(d['original'])
            options={'icc_profile':im.info['icc_profile']} if im.info.get('icc_profile') else {}
            with candidate.open('xb') as f: im.save(f,'PNG',**options)
        d.update(candidate=str(candidate),candidate_sha=digest(candidate),attempts=d['attempts']+1)
        d.pop('approved_attempt',None)
    elif step=='fidelity':
        # Never accept a model-supplied program report or skip the local audit.
        report=audit_fidelity(state)
        d['fidelity_report']=report
        if not passed or report['status']!='pass':
            d['events'].append({'step':step,'passed':False,'visual_pass':bool(passed),'evidence':evidence,'program_report':report})
            d.pop('candidate'); d.pop('candidate_sha'); d['awaiting_confirmation']=True
            save(p,d); return d
    elif step=='crop':
        report=d.get('fidelity_report',{})
        if report.get('status')!='pass' or report.get('candidate_sha')!=d.get('candidate_sha') or report.get('mask_sha')!=d.get('editable_mask_sha'):
            raise ValueError('Stage 04 program audit missing or stale')
        if not passed or not image or None in (crown,chin,center): raise ValueError('Approved candidate landmarks required')
        output=private(image)
        if output in (private(d['original']),private(d['candidate']),p) or output.exists(): raise ValueError('Use a new output file')
        d['transform']=export(d['candidate'],output,crown,chin,center,d['profile'],d.get('background_mask'),roll=d['roll_degrees_ccw'],recenter=d['recenter'],tone_gamma=d['tone_gamma'])
        d.update(output=str(output),output_sha=digest(output))
    elif step=='numeric':
        if not passed or None in (crown,chin,center): raise ValueError('Independent final crown, chin and horizontal center required')
        report=inspect(d['output'],crown,chin,d['profile'],center=center)
        if not report['numeric_pass']: raise ValueError('Numeric check failed: '+json.dumps(report['checks']))
        d['numeric_report']=report
    elif not passed: raise ValueError('Failed or unknown check cannot advance')
    d['events'].append({'step':step,'passed':True,'evidence':evidence})
    d['stage']+=1; save(p,d); return d

def preview_geometry(state,destination):
    p,d=load(state)
    if d['stage']!=4 or d.get('awaiting_confirmation') or d.get('fidelity_report',{}).get('status')!='pass':
        raise ValueError('Stage 04 must pass before geometry preview')
    if not d['roll_degrees_ccw']: raise ValueError('No rotation planned; use the candidate directly')
    out=private(destination)
    if out.exists() or out in (p,private(d['original']),private(d['candidate'])): raise ValueError('Use a separate new preview file')
    im=rotated_canvas(load_original(d['candidate']),d['roll_degrees_ccw'])
    options={'icc_profile':im.info['icc_profile']} if im.info.get('icc_profile') else {}
    with out.open('xb') as f: im.save(f,'PNG',**options)
    return {'preview':str(out),'roll_degrees_ccw':d['roll_degrees_ccw'],'sha':digest(out),'note':'Private measurement preview only; outside-source fill must never appear in export'}


def read_spec_file(path):
    def unique(pairs):
        result={}
        for k,v in pairs:
            if k in result: raise ValueError('Duplicate profile field: '+k)
            result[k]=v
        return result
    return validate_spec(json.loads(private(path).read_text(),object_pairs_hook=unique))


def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='cmd',required=True)
    i=sub.add_parser('init'); i.add_argument('state'); i.add_argument('original')
    a=sub.add_parser('advance'); a.add_argument('state'); a.add_argument('step',choices=STEPS); a.add_argument('--evidence',required=True); a.add_argument('--pass',dest='passed',action='store_true'); a.add_argument('--image'); a.add_argument('--source'); a.add_argument('--mode'); a.add_argument('--crown',type=float); a.add_argument('--chin',type=float); a.add_argument('--center',type=float); a.add_argument('--spec'); a.add_argument('--editable-mask'); a.add_argument('--background-mask'); a.add_argument('--roll',type=float); a.add_argument('--recenter',action='store_true',default=None); a.add_argument('--tone-gamma',type=float)
    g=sub.add_parser('preview-geometry'); g.add_argument('state'); g.add_argument('destination')
    k=sub.add_parser('check-edit'); k.add_argument('state')
    f=sub.add_parser('audit-fidelity'); f.add_argument('state')
    r=sub.add_parser('approve-retry'); r.add_argument('state'); r.add_argument('--evidence',required=True); r.add_argument('--plan',required=True); r.add_argument('--editable-mask'); r.add_argument('--background-mask')
    v=p.parse_args()
    if v.cmd=='init': initialize(v.state,v.original)
    elif v.cmd=='check-edit': check_edit(v.state); print('Edit authorized for one attempt')
    elif v.cmd=='preview-geometry': print(json.dumps(preview_geometry(v.state,v.destination),indent=2))
    elif v.cmd=='audit-fidelity': print(json.dumps(audit_fidelity(v.state),indent=2))
    elif v.cmd=='approve-retry': approve_retry(v.state,v.evidence,v.plan,editable_mask=v.editable_mask,background_mask=v.background_mask); print('Retry authorized for one attempt')
    else:
        spec=read_spec_file(v.spec) if v.spec else None
        result=advance(v.state,v.step,v.evidence,image=v.image,mode=v.mode,source=v.source,passed=v.passed,crown=v.crown,chin=v.chin,center=v.center,spec=spec,editable_mask=v.editable_mask,background_mask=v.background_mask,roll=v.roll,recenter=v.recenter,tone_gamma=v.tone_gamma)
        print(json.dumps(result,indent=2))
        if result.get('awaiting_confirmation'): raise SystemExit(2)
if __name__=='__main__': main()
