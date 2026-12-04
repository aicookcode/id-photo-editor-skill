"""Private sequential gate; evidence is a reviewer attestation, not identity proof."""
import argparse
import hashlib
import json
from pathlib import Path
from photo import export, inspect

ROOT = Path(__file__).resolve().parents[1]
STEPS = ('rules', 'analysis', 'edit', 'fidelity', 'crop', 'numeric', 'visual', 'delivery')

def private(path):
    p = Path(path).resolve()
    if p == ROOT or ROOT in p.parents:
        raise ValueError('Private files must be outside the skill repository')
    return p

def digest(path):
    return hashlib.sha256(private(path).read_bytes()).hexdigest()

def initialize(state, original):
    p = private(state)
    if p.exists(): raise ValueError('State already exists')
    src = private(original)
    data = {'original': str(src), 'original_sha': digest(src), 'stage': 0, 'attempts': 0, 'events': []}
    p.write_text(json.dumps(data, indent=2))

def check_edit(state):
    d = json.loads(private(state).read_text())
    if digest(d['original']) != d['original_sha']: raise ValueError('Original changed')
    if d['stage'] != 2 or d.get('awaiting_confirmation'):
        raise ValueError('Edit not allowed at this stage')
    if d['attempts'] and d.get('approved_attempt') != d['attempts']+1:
        raise ValueError('Explicit user confirmation required before retry')
    return d

def approve_retry(state, evidence, plan):
    p = private(state); d = json.loads(p.read_text())
    if digest(d['original']) != d['original_sha']: raise ValueError('Original changed')
    if not d.get('awaiting_confirmation') or d['stage'] != 3:
        raise ValueError('No failed fidelity review awaiting confirmation')
    if not evidence.strip() or not plan.strip(): raise ValueError('User confirmation and approved plan required')
    d['events'].append({'step':'approve-retry','evidence':evidence,'plan':plan,'attempt':d['attempts']+1})
    d.update(awaiting_confirmation=False, approved_attempt=d['attempts']+1, stage=2)
    p.write_text(json.dumps(d,indent=2)); return d

def advance(state, step, evidence, *, image=None, mode=None, source=None, passed=False, crown=None, chin=None, center=None):
    p = private(state)
    d = json.loads(p.read_text())
    if digest(d['original']) != d['original_sha']: raise ValueError('Original changed')
    if d.get('awaiting_confirmation'): raise ValueError('Awaiting explicit user confirmation; use approve-retry')
    if d['stage'] >= len(STEPS) or STEPS[d['stage']] != step: raise ValueError('Wrong stage or already finished')
    if not evidence.strip(): raise ValueError('Evidence required')
    for key in ('candidate','output'):
        if key in d and digest(d[key]) != d[key+'_sha']: raise ValueError(key+' changed')
    if step == 'edit':
        check_edit(state)
        if mode != 'reference-edit' or not source or digest(source) != d['original_sha'] or not image:
            raise ValueError('Verified original reference-image edit required; text generation forbidden')
        candidate = private(image)
        if candidate == private(d['original']): raise ValueError('Candidate must be separate')
        d.update(candidate=str(candidate),candidate_sha=digest(candidate),attempts=d['attempts']+1)
        d.pop('approved_attempt',None)
    elif step == 'fidelity' and not passed:
        d['events'].append({'step':step,'passed':False,'evidence':evidence})
        d.pop('candidate'); d.pop('candidate_sha'); d['awaiting_confirmation']=True
        p.write_text(json.dumps(d,indent=2)); return d
    elif step == 'crop':
        if not passed or not image or None in (crown,chin,center): raise ValueError('Approved candidate landmarks required')
        output=private(image)
        if output in (private(d['original']),private(d['candidate']),p) or output.exists(): raise ValueError('Use a new output file')
        d['transform']=export(d['candidate'],output,crown,chin,center)
        d.update(output=str(output),output_sha=digest(output))
    elif step == 'numeric':
        if not passed or None in (crown,chin): raise ValueError('Independent final landmarks required')
        report=inspect(d['output'],crown,chin)
        if not report['numeric_pass']: raise ValueError('Numeric check failed: '+json.dumps(report['checks']))
        d['numeric_report']=report
    elif not passed:
        raise ValueError('Failed or unknown check cannot advance')
    d['events'].append({'step':step,'passed':True,'evidence':evidence})
    d['stage']+=1
    p.write_text(json.dumps(d,indent=2)); return d

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='cmd',required=True)
    i=sub.add_parser('init'); i.add_argument('state'); i.add_argument('original')
    a=sub.add_parser('advance'); a.add_argument('state'); a.add_argument('step',choices=STEPS); a.add_argument('--evidence',required=True); a.add_argument('--pass',dest='passed',action='store_true'); a.add_argument('--image'); a.add_argument('--source'); a.add_argument('--mode'); a.add_argument('--crown',type=float); a.add_argument('--chin',type=float); a.add_argument('--center',type=float)
    k=sub.add_parser('check-edit'); k.add_argument('state')
    r=sub.add_parser('approve-retry'); r.add_argument('state'); r.add_argument('--evidence',required=True); r.add_argument('--plan',required=True)
    v=p.parse_args()
    if v.cmd=='init': initialize(v.state,v.original)
    elif v.cmd=='check-edit': check_edit(v.state); print('Edit authorized for one attempt')
    elif v.cmd=='approve-retry': approve_retry(v.state,v.evidence,v.plan); print('Retry authorized for one attempt')
    else: print(json.dumps(advance(v.state,v.step,v.evidence,image=v.image,mode=v.mode,source=v.source,passed=v.passed,crown=v.crown,chin=v.chin,center=v.center),indent=2))
if __name__=='__main__': main()
