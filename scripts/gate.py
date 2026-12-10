"""Private sequential gate; visual attestations are not identity proof."""
import argparse
import hashlib
import json
import secrets
from pathlib import Path
from photo import export, inspect, validate_spec, validate_roll, rotated_canvas, validate_tone
from compare import compare, audit_model, check_masks, load_original, read_mask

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

def canonical_digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def validate_edit_plan(items):
    if not isinstance(items,list): raise ValueError('Stage 03 plan must be a list, empty only for no-edit')
    seen=set()
    for row in items:
        if not isinstance(row,dict) or set(row)!={'id','item','target'} or any(not isinstance(v,str) or not v.strip() for v in row.values()):
            raise ValueError('Each stage 03 item requires id, item, target')
        if row['id'] in seen: raise ValueError('Duplicate stage 03 item ID')
        seen.add(row['id'])
    return items

def require_edit_review(d):
    review=d.get('edit_review',{})
    if (not review or review.get('candidate_sha')!=d.get('candidate_sha') or review.get('attempt')!=d['attempts']
        or review.get('plan_sha')!=d['edit_plan_sha'] or d.get('edit_review_sha')!=canonical_digest(review)):
        raise ValueError('Current candidate requires complete stage 03 item review')
    return review

def save(p,d): p.write_text(json.dumps(d,indent=2))

def load(state):
    p=private(state); d=json.loads(p.read_text())
    if d.get('gate_version') in (3,4) and d.get('stage') in (0,1) and d.get('attempts')==0:
        # No stage 02 plan or edit exists yet; preserve the validated rule approval.
        d['gate_version']=5
    elif d.get('gate_version')!=5: raise ValueError('Old or unrecognized gate state; restart at stage 01')
    if digest(d['original'])!=d['original_sha']: raise ValueError('Original changed')
    if d['stage']>=1:
        if spec_digest(d['profile'])!=d['profile_sha']: raise ValueError('Locked stage 01 profile changed')
    if d['stage']>=2:
        require_rules_approval(d)
        if d.get('protection_sha')!=canonical_digest(d.get('protected_regions')): raise ValueError('Locked protection scope changed')
        if d.get('edit_plan_sha')!=canonical_digest(validate_edit_plan(d.get('edit_plan'))): raise ValueError('Locked stage 03 checklist changed')
        if 'roll_degrees_ccw' not in d or validate_roll(d['roll_degrees_ccw'])!=d['roll_degrees_ccw']:
            raise ValueError('Missing stage 02 geometry plan')
        if 'tone_gamma' not in d or d.get('roll_sha')!=roll_digest(d['roll_degrees_ccw'],d.get('recenter'),d['tone_gamma']): raise ValueError('Locked stage 02 geometry or tone plan changed; old states require a new task')
    for key in ('editable_mask','background_mask','crop_background_mask','candidate','output'):
        if key in d and digest(d[key])!=d[key+'_sha']: raise ValueError(key+' changed')
    return p,d

def initialize(state,original):
    p=private(state)
    if p.exists(): raise ValueError('State already exists')
    src=private(original)
    save(p,{'gate_version':5,'published':{},'original':str(src),'original_sha':digest(src),'stage':0,'attempts':0,'events':[]})

def bind_masks(p,d,editable,background,*,model_edit):
    e=private(editable) if editable else None
    b=private(background) if background else None
    if not model_edit and d['profile']['background']=='#FFFFFF' and b is None: raise ValueError('Explicit background mask required for no-edit; black if no correction allowed')
    if d['profile']['background']=='visual' and b is not None: raise ValueError('No background calibration authorized by profile')
    if e in (p,private(d['original'])) or b in (p,private(d['original'])) or (e is not None and e==b): raise ValueError('Masks must be separate files')
    size=load_original(d['original']).size
    if e is not None:
        mask=read_mask(e,size)
        if bool(mask.getbbox())!=model_edit: raise ValueError('Stage 03 checklist and authorized mask must agree')
        d.update(editable_mask=str(e),editable_mask_sha=digest(e))
    else:
        d.pop('editable_mask',None); d.pop('editable_mask_sha',None)
    if b is None:
        d.pop('background_mask',None); d.pop('background_mask_sha',None)
    else:
        read_mask(b,size)
        d.update(background_mask=str(b),background_mask_sha=digest(b))

def publish(state,step,evidence):
    """Record actual visible output after completion, never before it."""
    p,d=load(state)
    if step not in ('rules','analysis','edit') or d['stage']!=STEPS.index(step)+1 or d.get('awaiting_confirmation'):
        raise ValueError('Publication must follow the corresponding completed stage')
    if step in d['published']: raise ValueError('Stage already published')
    if not evidence.strip(): raise ValueError('Actual visible stage output evidence required')
    if not any(e['step']==step and e.get('passed') for e in d['events']): raise ValueError('Stage not passed')
    if step=='edit':
        review=require_edit_review(d)
        d['edit_publication_sha']=canonical_digest([d['edit_review_sha'],evidence])
        if not review['passed']: d['awaiting_confirmation']=True
    d['published'][step]=evidence
    if step=='rules':
        d['rules_publication_sha']=rules_publication_digest(d)
    save(p,d); return d

def rules_publication_digest(d):
    return hashlib.sha256(json.dumps([d['rules_revision'],d['profile_sha'],d['rules_evidence'],d['published']['rules']],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def require_rules_publication(d):
    if not d.get('published',{}).get('rules') or d.get('rules_publication_sha')!=rules_publication_digest(d):
        raise ValueError('Publish the current complete stage 01 rule list first')

def require_rules_approval(d):
    require_rules_publication(d)
    approval=d.get('rules_approval',{})
    if approval.get('revision')!=d['rules_revision'] or approval.get('publication_sha')!=d['rules_publication_sha'] or not approval.get('user_reply','').strip():
        raise ValueError('Explicit user approval of the latest stage 01 rules required before stage 02')

def approve_rules(state,revision,user_reply):
    p,d=load(state)
    if d['stage']!=1: raise ValueError('Rules approval only before stage 02')
    require_rules_publication(d)
    if type(revision) is not int or revision!=d['rules_revision']: raise ValueError('Stale rule revision; approve latest displayed rules')
    if not user_reply or not user_reply.strip(): raise ValueError('Actual explicit user approval required')
    if d.get('rules_approval'): raise ValueError('Rules already approved')
    approval={'revision':revision,'publication_sha':d['rules_publication_sha'],'user_reply':user_reply}
    d['rules_approval']=approval
    d['events'].append({'step':'approve-rules',**approval})
    save(p,d); return d

def revise_rules(state,spec,evidence,user_feedback):
    p,d=load(state)
    if d['stage']!=1: raise ValueError('Rules revisions only before stage 02; otherwise restart affected workflow')
    if not evidence.strip() or not user_feedback.strip(): raise ValueError('Full revised rule list and actual user feedback required')
    profile=validate_spec(spec)
    d['rules_revision']+=1
    d.update(profile=profile,profile_sha=spec_digest(profile),rules_evidence=evidence)
    d['published'].pop('rules',None)
    d.pop('rules_publication_sha',None); d.pop('rules_approval',None)
    d['events'].append({'step':'rules','passed':True,'revision':d['rules_revision'],'evidence':evidence,'user_feedback':user_feedback,'profile_sha':d['profile_sha']})
    save(p,d); return d

def check_analysis(state):
    _,d=load(state)
    if d['stage']!=1: raise ValueError('Not at stage 02 entry')
    require_rules_approval(d)
    return {'revision':d['rules_revision'],'publication_sha':d['rules_publication_sha'],'profile':d['profile'],'allowed':True}

def edit_ready(d):
    if d['stage']!=2 or d.get('awaiting_confirmation'): raise ValueError('Edit not allowed at this stage')
    require_rules_approval(d)
    if not all(d.get('published',{}).get(k) for k in ('rules','analysis')): raise ValueError('Stage 01 and 02 must be independently published before edit')
    if d['attempts'] and d.get('approved_attempt')!=d['attempts']+1: raise ValueError('Explicit user confirmation required before retry')
    if d.get('editable_mask'):
        mask=check_masks(d['original'],d['editable_mask'],d.get('background_mask'))
        if bool(mask.getbbox())!=bool(d['edit_plan']): raise ValueError('Stage 03 checklist and authorized mask must agree')
    return bool(d['edit_plan'])

def check_edit(state,*,mode='reference-edit',user_reply=None,retry_plan=None):
    if retry_plan is not None:
        if mode!='reference-edit' or not user_reply or not user_reply.strip():
            raise ValueError('A direct user edit request and retry plan are required')
        approve_retry(state,user_reply,retry_plan)
    p,d=load(state)
    model_edit=edit_ready(d)
    if d.get('edit_permit'): raise ValueError('A one-use edit permit is already outstanding; no second generation')
    if mode not in ('reference-edit','no-edit'): raise ValueError('Text generation forbidden')
    if mode=='no-edit' and model_edit: raise ValueError('No-edit requires empty stage 03 mask')
    if mode=='reference-edit':
        if not model_edit: raise ValueError('No authorized model edits; use no-edit')
        if not d['attempts'] and (not user_reply or not user_reply.strip()):
            raise ValueError('New user continuation after visible stage 02 is required before first model edit')
    token=secrets.token_hex(24)
    d['edit_permit']={'token':token,'attempt':d['attempts']+1,'mode':mode,'user_reply':user_reply}
    d['events'].append({'step':'check-edit','attempt':d['attempts']+1,'mode':mode,'user_reply':user_reply})
    save(p,d); return token

def approve_retry(state,evidence,plan,*,editable_mask=None,background_mask=None):
    p,d=load(state)
    # A direct request to change an already displayed candidate is sufficient.
    if d['stage']!=3 or not d.get('published',{}).get('edit') or not d.get('edit_review'):
        raise ValueError('No displayed stage 03 candidate available for retry')
    if not d['edit_plan']: raise ValueError('No-edit path cannot invoke a model; revise the plan')
    if not evidence.strip() or not plan.strip(): raise ValueError('User confirmation and approved plan required')
    if editable_mask is not None or background_mask is not None:
        bind_masks(p,d,editable_mask or d.get('editable_mask'),background_mask or d.get('background_mask'),model_edit=bool(d['edit_plan']))
    d['events'].append({'step':'approve-retry','evidence':evidence,'plan':plan,'attempt':d['attempts']+1,
                        'editable_mask_sha':d.get('editable_mask_sha'),'background_mask_sha':d.get('background_mask_sha')})
    d['published'].pop('edit',None)
    for key in ('edit_review','edit_review_sha','edit_publication_sha','edit_user_acceptance','pending_review','fidelity_report','candidate','candidate_sha'): d.pop(key,None)
    d.update(awaiting_confirmation=False,approved_attempt=d['attempts']+1,stage=2)
    save(p,d); return d

def review_edit(state,rows,*,publication=None):
    p,d=load(state)
    if publication is not None and not publication.strip(): raise ValueError('Actual visible stage output evidence required')
    if d['stage']!=3 or d.get('awaiting_confirmation') or d.get('edit_review'):
        raise ValueError('Review only the current unreviewed stage 03 candidate')
    if not isinstance(rows,list): raise ValueError('Review must be a list')
    expected={x['id']:x for x in d['edit_plan']}
    seen=set(); checked=[]
    for row in rows:
        if not isinstance(row,dict) or set(row)!={'id','status','observation'} or not isinstance(row['id'],str):
            raise ValueError('Each review row requires id, status, observation')
        if row['id'] not in expected or row['id'] in seen: raise ValueError('Unknown or duplicate stage 03 item ID')
        if row['status'] not in ('pass','fail','unknown') or not isinstance(row['observation'],str) or not row['observation'].strip():
            raise ValueError('Explicit review status and actual observation required')
        seen.add(row['id']); checked.append({**expected[row['id']],**row})
    if seen!=set(expected): raise ValueError('Incomplete stage 03 checklist; every planned item required')
    # These are visual attestations, not machine proof of image semantics.
    review={'attempt':d['attempts'],'candidate_sha':d['candidate_sha'],'plan_sha':d['edit_plan_sha'],
            'rows':checked,'passed':all(x['status']=='pass' for x in checked)}
    d['edit_review']=review; d['edit_review_sha']=canonical_digest(review)
    d['events'].append({'step':'review-edit',**review})
    save(p,d)
    if publication is not None: publish(state,'edit',publication)
    return review

def accept_review(state,step,user_reply,evidence):
    """Accept disclosed subjective issues, never an objective or identity failure."""
    p,d=load(state)
    if not user_reply.strip() or not evidence.strip(): raise ValueError('Actual user continuation and disclosed issues required')
    if not d.get('awaiting_confirmation'): raise ValueError('No review awaiting a decision')
    if step=='edit':
        if d['stage']!=3 or d.get('pending_review') or not d.get('published',{}).get('edit'):
            raise ValueError('No displayed stage 03 review awaiting acceptance')
        review=require_edit_review(d)
        if review['passed'] or d.get('edit_publication_sha')!=canonical_digest([d['edit_review_sha'],d['published']['edit']]):
            raise ValueError('Missing or stale stage 03 review')
        acceptance={'candidate_sha':d['candidate_sha'],'review_sha':d['edit_review_sha'],'user_reply':user_reply,'evidence':evidence}
        d['edit_user_acceptance']=acceptance
    elif step in ('fidelity','visual'):
        pending=d.get('pending_review',{})
        expected=3 if step=='fidelity' else 6
        artifact=d.get('candidate_sha') if step=='fidelity' else d.get('output_sha')
        if d['stage']!=expected or pending.get('step')!=step or not pending.get('visual_only') or pending.get('artifact_sha')!=artifact:
            raise ValueError('Only a disclosed subjective visual issue may be accepted')
        if step=='fidelity':
            report=d.get('fidelity_report',{})
            if report.get('status')!='pass' or report.get('candidate_sha')!=artifact or report.get('protection_sha')!=d['protection_sha']:
                raise ValueError('Objective fidelity audit must pass')
        elif not d.get('numeric_report',{}).get('numeric_pass'):
            raise ValueError('Objective numeric checks must pass')
        d['events'].append({'step':step,'passed':True,'visual_pass':False,'user_accepted':True,'user_reply':user_reply,'evidence':evidence,'original_review':pending})
        d['stage']+=1
        d.pop('pending_review',None)
    else: raise ValueError('Only edit, fidelity and visual reviews support user acceptance')
    d['events'].append({'step':'accept-review','review_step':step,'user_reply':user_reply,'evidence':evidence,'artifact_sha':d.get('output_sha') if step=='visual' else d.get('candidate_sha')})
    d['awaiting_confirmation']=False
    save(p,d); return d

def audit_fidelity(state):
    _,d=load(state)
    if d['stage']!=3 or d.get('awaiting_confirmation'): raise ValueError('No current candidate for stage 04')
    review=require_edit_review(d)
    accepted=d.get('edit_user_acceptance',{})
    user_accepted=(accepted.get('candidate_sha')==d.get('candidate_sha') and accepted.get('review_sha')==d['edit_review_sha'] and bool(accepted.get('user_reply')) and bool(accepted.get('evidence')))
    if (not d.get('published',{}).get('edit') or not (review['passed'] or user_accepted)
        or d.get('edit_publication_sha')!=canonical_digest([d.get('edit_review_sha'),d['published']['edit']])):
        raise ValueError('Stage 03 checklist and published photo required; accept disclosed issues or retry before stage 04')
    if d['edit_plan']:
        report=audit_model(d['original'],d['candidate'],d.get('editable_mask'))
    else:
        report=compare(d['original'],d['candidate'],d['editable_mask'])
    report.update(original_sha=d['original_sha'],candidate_sha=d['candidate_sha'],mask_sha=d.get('editable_mask_sha'),protection_sha=d['protection_sha'])
    return report

def advance(state,step,evidence,*,image=None,mode=None,source=None,passed=False,crown=None,chin=None,center=None,
            spec=None,editable_mask=None,background_mask=None,roll=None,recenter=None,tone_gamma=None,permit=None,edit_plan=None,protected_regions=None,pixel_review=None,visual_only=False):
    p,d=load(state)
    if d.get('awaiting_confirmation'): raise ValueError('Awaiting user decision; accept-review or request an authorized retry')
    if d['stage']>=len(STEPS) or STEPS[d['stage']]!=step: raise ValueError('Wrong stage or already finished')
    if not evidence.strip(): raise ValueError('Evidence required')
    if step!='rules' and spec is not None: raise ValueError('Profile may only be supplied during stage 01')
    if (step!='analysis' and editable_mask is not None) or (step not in ('analysis','crop') and background_mask is not None): raise ValueError('Masks may only be bound during stage 02, approved retry or stage 05 background calibration')
    if protected_regions is not None and step!='analysis': raise ValueError('Protection scope only set during stage 02')
    if pixel_review is not None and step!='fidelity': raise ValueError('Pixel review only valid during stage 04')
    if visual_only and (passed or step not in ('fidelity','visual')): raise ValueError('Visual-only classification applies only to a failed stage 04 or 07 review')
    if (roll is not None or recenter is not None or tone_gamma is not None) and step!='analysis': raise ValueError('Geometry and tone may only be planned in stage 02')
    if step!='analysis' and edit_plan is not None: raise ValueError('Stage 03 plan only set during stage 02')
    if step!='edit' and permit is not None: raise ValueError('Permit only valid for stage 03')
    if step=='rules':
        if not passed: raise ValueError('Rules not confirmed')
        d['profile']=validate_spec(spec); d['profile_sha']=spec_digest(d['profile'])
        d.update(rules_revision=1,rules_evidence=evidence)
    elif step=='analysis':
        require_rules_approval(d)
        if not passed: raise ValueError('Analysis not confirmed')
        items=validate_edit_plan(edit_plan)
        if items and not editable_mask and not (isinstance(protected_regions,str) and protected_regions.strip()): raise ValueError('Explicit protected-region description required for maskless model editing')
        if protected_regions is not None and (not isinstance(protected_regions,str) or not protected_regions.strip()): raise ValueError('Invalid protected-region description')
        if not items and not editable_mask: raise ValueError('No-edit requires an explicit all-black comparison mask')
        bind_masks(p,d,editable_mask,background_mask,model_edit=bool(items))
        protection=protected_regions or ('Protected pixels outside optional mask; all original facial characteristics and geometry' if items else 'All original pixels')
        d.update(protected_regions=protection,protection_sha=canonical_digest(protection))
        d.update(edit_plan=items,edit_plan_sha=canonical_digest(items))
        angle=validate_roll(0 if roll is None else roll)
        center_decision=False if recenter is None else recenter
        gamma=validate_tone(1 if tone_gamma is None else tone_gamma)
        d.update(roll_degrees_ccw=angle,recenter=center_decision,tone_gamma=gamma,roll_sha=roll_digest(angle,center_decision,gamma))
    elif step=='edit':
        edit_ready(d)
        issued=d.get('edit_permit',{})
        if not permit or permit!=issued.get('token') or issued.get('attempt')!=d['attempts']+1 or issued.get('mode')!=mode:
            raise ValueError('Valid one-use check-edit permit required before accepting candidate')
        if mode not in ('reference-edit','no-edit') or not source or digest(source)!=d['original_sha'] or not image:
            raise ValueError('Verified original reference-image edit required; text generation forbidden')
        candidate=private(image)
        if any(e.get('candidate_path')==str(candidate) for e in d['events'] if e.get('step')=='edit'):
            raise ValueError('Each attempt needs its own candidate file')
        if candidate in (private(d['original']),p) or any(candidate==private(d[k]) for k in ('editable_mask','background_mask') if k in d):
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
        d.pop('edit_permit',None)
    elif step=='fidelity':
        # Never accept a model-supplied program report or skip the local audit.
        report=audit_fidelity(state)
        diagnostic=report.get('pixel_diagnostic',{})
        if (passed or visual_only) and report['status']=='pass' and d['edit_plan'] and diagnostic.get('status')!='pass':
            if not isinstance(pixel_review,str) or not pixel_review.strip(): raise ValueError('Explicit visual assessment of unavailable or flagged pixel diagnostic required')
            report['pixel_review']=pixel_review
        d['fidelity_report']=report
        if not passed or report['status']!='pass':
            d['events'].append({'step':step,'passed':False,'visual_pass':bool(passed),'evidence':evidence,'program_report':report})
            # Preserve the current candidate so the user can choose without regenerating.
            d['pending_review']={'step':'fidelity','visual_only':bool(visual_only and report['status']=='pass'),'artifact_sha':d['candidate_sha'],'evidence':evidence}
            d['awaiting_confirmation']=True
            save(p,d); return d
    elif step=='crop':
        report=d.get('fidelity_report',{})
        if report.get('status')!='pass' or report.get('candidate_sha')!=d.get('candidate_sha') or report.get('mask_sha')!=d.get('editable_mask_sha') or report.get('protection_sha')!=d.get('protection_sha'):
            raise ValueError('Stage 04 program audit missing or stale')
        if not passed or not image or None in (crown,chin,center): raise ValueError('Approved candidate landmarks required')
        output=private(image)
        if output in (private(d['original']),private(d['candidate']),p) or output.exists(): raise ValueError('Use a new output file')
        bg=background_mask or d.get('background_mask')
        if background_mask is not None:
            if not d['edit_plan']: raise ValueError('No-edit must use stage 02 locked background mask')
            if d['profile']['background']!='#FFFFFF': raise ValueError('No background calibration authorized')
            bg=private(background_mask)
            if bg in (p,output,private(d['original']),private(d['candidate'])): raise ValueError('Background mask must be separate')
            read_mask(bg,load_original(d['candidate']).size)
            d.update(crop_background_mask=str(bg),crop_background_mask_sha=digest(bg))
        if d['profile']['background']=='#FFFFFF':
            if d['edit_plan'] and not background_mask and load_original(d['original']).size!=load_original(d['candidate']).size: raise ValueError('Candidate canvas changed; re-mark safe background on actual candidate')
            if not bg: raise ValueError('Stage 05 candidate background mask required')
            read_mask(bg,load_original(d['candidate']).size)
        d['transform']=export(d['candidate'],output,crown,chin,center,d['profile'],bg,roll=d['roll_degrees_ccw'],recenter=d['recenter'],tone_gamma=d['tone_gamma'])
        d.update(output=str(output),output_sha=digest(output))
    elif step=='numeric':
        if not passed or None in (crown,chin,center): raise ValueError('Independent final crown, chin and horizontal center required')
        report=inspect(d['output'],crown,chin,d['profile'],center=center)
        if not report['numeric_pass']: raise ValueError('Numeric check failed: '+json.dumps(report['checks']))
        d['numeric_report']=report
    elif step=='visual' and not passed:
        d['pending_review']={'step':'visual','visual_only':bool(visual_only),'artifact_sha':d['output_sha'],'evidence':evidence}
        d['events'].append({'step':'visual','passed':False,'evidence':evidence,'visual_only':bool(visual_only)})
        d['awaiting_confirmation']=True
        save(p,d); return d
    elif not passed: raise ValueError('Failed or unknown check cannot advance')
    event={'step':step,'passed':True,'evidence':evidence}
    if step=='edit': event.update(candidate_path=d['candidate'],candidate_sha=d['candidate_sha'],attempt=d['attempts'])
    d['events'].append(event)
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
    a=sub.add_parser('advance'); a.add_argument('state'); a.add_argument('step',choices=STEPS); a.add_argument('--evidence',required=True); a.add_argument('--pass',dest='passed',action='store_true'); a.add_argument('--image'); a.add_argument('--source'); a.add_argument('--mode'); a.add_argument('--crown',type=float); a.add_argument('--chin',type=float); a.add_argument('--center',type=float); a.add_argument('--spec'); a.add_argument('--editable-mask'); a.add_argument('--background-mask'); a.add_argument('--roll',type=float); a.add_argument('--recenter',action='store_true',default=None); a.add_argument('--tone-gamma',type=float); a.add_argument('--permit'); a.add_argument('--edit-plan'); a.add_argument('--protected-regions'); a.add_argument('--pixel-review'); a.add_argument('--visual-only',action='store_true')
    g=sub.add_parser('preview-geometry'); g.add_argument('state'); g.add_argument('destination')
    k=sub.add_parser('check-edit'); k.add_argument('state'); k.add_argument('--mode',choices=('reference-edit','no-edit'),default='reference-edit'); k.add_argument('--user-reply'); k.add_argument('--retry-plan')
    u=sub.add_parser('publish'); u.add_argument('state'); u.add_argument('step',choices=('rules','analysis','edit')); u.add_argument('--evidence',required=True)
    q=sub.add_parser('approve-rules'); q.add_argument('state'); q.add_argument('--revision',type=int,required=True); q.add_argument('--user-reply',required=True)
    w=sub.add_parser('revise-rules'); w.add_argument('state'); w.add_argument('--spec',required=True); w.add_argument('--evidence',required=True); w.add_argument('--user-feedback',required=True)
    j=sub.add_parser('check-analysis'); j.add_argument('state')
    t=sub.add_parser('review-edit'); t.add_argument('state'); t.add_argument('--checks',required=True); t.add_argument('--publication')
    ac=sub.add_parser('accept-review'); ac.add_argument('state'); ac.add_argument('step',choices=('edit','fidelity','visual')); ac.add_argument('--user-reply',required=True); ac.add_argument('--evidence',required=True)
    f=sub.add_parser('audit-fidelity'); f.add_argument('state')
    r=sub.add_parser('approve-retry'); r.add_argument('state'); r.add_argument('--evidence',required=True); r.add_argument('--plan',required=True); r.add_argument('--editable-mask'); r.add_argument('--background-mask')
    v=p.parse_args()
    if v.cmd=='init': initialize(v.state,v.original)
    elif v.cmd=='check-edit': print(json.dumps({'permit':check_edit(v.state,mode=v.mode,user_reply=v.user_reply,retry_plan=v.retry_plan),'mode':v.mode}))
    elif v.cmd=='publish':
        d=publish(v.state,v.step,v.evidence); print(json.dumps({'published':v.step,'rules_revision':d['rules_revision'],'rules_publication_sha':d['rules_publication_sha']}))
    elif v.cmd=='approve-rules':
        d=approve_rules(v.state,v.revision,v.user_reply); print(json.dumps({'approved_revision':d['rules_revision'],'allowed':True,'profile':d['profile']}))
    elif v.cmd=='revise-rules':
        d=revise_rules(v.state,read_spec_file(v.spec),v.evidence,v.user_feedback); print(json.dumps({'rules_revision':d['rules_revision'],'awaiting_publication_and_approval':True,'profile':d['profile']}))
    elif v.cmd=='check-analysis': print(json.dumps(check_analysis(v.state)))
    elif v.cmd=='preview-geometry': print(json.dumps(preview_geometry(v.state,v.destination),indent=2))
    elif v.cmd=='review-edit': print(json.dumps(review_edit(v.state,json.loads(private(v.checks).read_text()),publication=v.publication),indent=2,ensure_ascii=False))
    elif v.cmd=='accept-review':
        d=accept_review(v.state,v.step,v.user_reply,v.evidence); print(json.dumps({'accepted_review':v.step,'stage':d['stage'],'visual_pass':False,'user_accepted':True}))
    elif v.cmd=='audit-fidelity': print(json.dumps(audit_fidelity(v.state),indent=2))
    elif v.cmd=='approve-retry': approve_retry(v.state,v.evidence,v.plan,editable_mask=v.editable_mask,background_mask=v.background_mask); print('Retry authorized for one attempt')
    else:
        spec=read_spec_file(v.spec) if v.spec else None
        result=advance(v.state,v.step,v.evidence,image=v.image,mode=v.mode,source=v.source,passed=v.passed,crown=v.crown,chin=v.chin,center=v.center,spec=spec,editable_mask=v.editable_mask,background_mask=v.background_mask,roll=v.roll,recenter=v.recenter,tone_gamma=v.tone_gamma,permit=v.permit,edit_plan=json.loads(private(v.edit_plan).read_text()) if v.edit_plan else None,protected_regions=v.protected_regions,pixel_review=v.pixel_review,visual_only=v.visual_only)
        print(json.dumps(result,indent=2))
        if result.get('awaiting_confirmation'): raise SystemExit(2)
if __name__=='__main__': main()
