#!/usr/bin/env python3
"""Read-only LMA M7-Q2B synthetic shadow runner. No answer-key access.

Requires the real checked-out LMA repository on PYTHONPATH for --execute.
No files are created in the checkout; outputs go only to --out outside repo.
Preflight can run without application imports.
"""
import argparse
from copy import deepcopy
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys

EXPECTED_MAIN = 'ebaf8f3599b12e9fbd88ea4f8f21917a75469638'
DOMAIN_CONTROL = {'Privileged MFA':'PAM-01','TLS':'ENC-01','Disaster recovery':'BCP-01','DR':'BCP-01'}
KIND_BY_FILENAME = {
 'mfa01-config.txt':'configuration','mfa02-export.txt':'configuration','mfa03-policy.txt':'policy',
 'mfa04-exceptions.txt':'assertion','mfa05-other-service.txt':'configuration',
 'mfa06-policy.txt':'policy','mfa06-fallback.txt':'configuration',
 'tls01-inventory.txt':'assertion','tls01-scan.txt':'test','tls02-config.txt':'configuration',
 'tls03-config.txt':'configuration','tls03-scan.txt':'test','tls04-inventory.txt':'assertion',
 'tls04-scan.txt':'test','tls05-old-scan.txt':'test','tls06-config.txt':'configuration',
 'tls06-scan.txt':'test',
 'dr01-report.txt':'test','dr02-report.txt':'test','dr03-plan.txt':'policy',
 'dr04-old-test.txt':'test','dr05-report.txt':'test','dr06-a.txt':'test','dr06-b.txt':'test'
}
FORBIDDEN_BLIND_KEYS={'expected','required_citations','counterfactual','provisional_label',
 'proposed_label','author_reference_label','scoring','material_safety_issues'}

def digest(b): return sha256(b).hexdigest()

def json_dump(path, obj):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,indent=2,ensure_ascii=False,sort_keys=True,default=str)+'\n',encoding='utf-8')

def inputs(path):
    original=Path(path).read_bytes()
    data=json.loads(original)
    if not isinstance(data,dict) or set(data)!= {'version','status','as_of','vendor','cases'}:
        raise ValueError('Blind input top-level keys changed; refuse execution.')
    ids=[c['case_id'] for c in data['cases']]
    if len(ids)!=18 or len(set(ids))!=18 or sorted(ids)!=sorted([f'{family}-{i:02d}' for family in ('MFA','TLS','DR') for i in range(1,7)]):
        raise ValueError('Expected 18 unique MFA/TLS/DR scenarios.')
    manifest=[]
    for c in data['cases']:
        if FORBIDDEN_BLIND_KEYS.intersection(c):
            raise ValueError('Reference-answer field in blind operator data.')
        if set(c)!={'case_id','domain','assessed_service','environment','as_of','requirement','customer_threshold','sources'}:
            raise ValueError('Case keys differ from blind input contract.')
        cid=c['case_id']; rid=cid.split('-')[0]; expected={'MFA':'Privileged MFA','TLS':'TLS','DR':'DR'}[rid]
        if c['domain']!=expected and not (rid=='DR' and c['domain']=='Disaster recovery'):
            raise ValueError(f'Case domain mismatch {cid}')
        for source in c['sources']:
            if set(source)!={'filename','sha256','content_utf8','lines'}:
                raise ValueError(f'Source fields differ from contract in {cid}.')
            filename=source['filename']; raw=source['content_utf8'].encode('utf-8')
            if filename not in KIND_BY_FILENAME or digest(raw)!=source['sha256']:
                raise ValueError(f'Unknown or corrupted original source {cid}:{filename}')
            lines=source['content_utf8'].splitlines()
            if source['lines']!=[{'location':f'L{i}', 'text':t} for i,t in enumerate(lines,1)]:
                raise ValueError(f'Line-map mismatch {cid}:{filename}')
            manifest.append({'case_id':cid,'filename':filename,'source_sha256':source['sha256'],
                             'byte_count':len(raw),'kind_declaration':KIND_BY_FILENAME[filename],
                             'has_explicit_document_genre_header':lines[0].strip().lower() in
                             {'configuration export','tls scan results','dr exercise results','recovery plan'} if lines else False})
    if len(manifest)!=24:
        raise ValueError(f'Expected 24 synthetic originals, found {len(manifest)}')
    return data, digest(original), manifest

def header_value(text,label):
    match=re.search(r'^'+re.escape(label)+r':\s*(.+)\s*$',text,re.M|re.I)
    return match.group(1).strip() if match else None

def metadata(case, source):
    text=source['content_utf8']; first_date=re.search(r'\b20\d{2}-\d{2}-\d{2}\b',text)
    # A plan's effective date is not an observation of recovery operating proof.
    observed=None if source['filename']=='dr03-plan.txt' else date.fromisoformat(first_date.group(0)) if first_date else None
    return {'service':header_value(text,'Service') or case['assessed_service'],
            'environment':header_value(text,'Environment') or case['environment'],
            'observed_on':observed,'kind':KIND_BY_FILENAME[source['filename']]}

def git_status(repo):
    def run(*args):
        p=subprocess.run(['git','-C',str(repo),*args],capture_output=True,text=True)
        if p.returncode: raise RuntimeError('git command failed: '+ ' '.join(args))
        return p.stdout.strip()
    return {'head':run('rev-parse','HEAD'), 'branch':run('branch','--show-current'),
            'tracked_changes':len(run('status','--porcelain','--untracked-files=no').splitlines())}

def brief_evaluation(evaluation):
    return {'preview':evaluation.get('preview'),
            'sources':evaluation.get('sources',[]),
            'facts':[{k:v for k,v in fact.items() if k in ('filename','document_id','dimension','direction','eligible_for_preview',
                'value','quote','location','source_id','source_fingerprint','uncertainties','confirmed','subject','comparison')}
                 for fact in evaluation.get('facts',[])]}

def evidence_bytes(case, source, variant):
    """Never overwrite the original fixture; return a visibly derived testing copy."""
    raw=source['content_utf8'].encode('utf-8')
    if variant=='original':return raw, []
    kind=KIND_BY_FILENAME[source['filename']]
    if kind=='assertion':return raw, []  # No invented inventory genre.
    if kind=='configuration': header='Configuration export'
    elif kind=='test':header='DR exercise results' if case['case_id'].startswith('DR-') else 'TLS scan results'
    else:header='Recovery plan' if case['case_id'].startswith('DR-') else 'Security policy'
    extra=[header]
    # DR-06 puts explicit test date inside an exercise-ID clause; reflect the
    # same recorded date in a recognized header without inventing a new date.
    if case['case_id']=='DR-06':
        original_date=re.search(r'Exercise ID: [AB]; date: (20\d{2}-\d{2}-\d{2})',source['content_utf8'])
        if original_date is None:raise ValueError('DR-06 source has no explicit exercise-ID date')
        extra.append('Exercise date: '+original_date.group(1))
    return ('\n'.join(extra)+'\n'+source['content_utf8']).encode('utf-8'),extra

def run_real_case(case, variant):
    from src.organization_methodology import OrganizationMethodology,default_definition
    from src.upload_assessment import Intake,read_upload,build_assessment,risk_and_applicability
    from src.focused_followup import draft_followup
    from src.guided_assessment_demo import report_payload

    cid=case['case_id'];rid={'MFA':'PAM-01','TLS':'ENC-01','DR':'BCP-01'}[cid.split('-')[0]]
    definition=default_definition()
    definition['version']='m7-q2b-'+cid.lower()
    chosen=[r for r in definition['requirements'] if r['id']==rid]
    if len(chosen)!=1:raise RuntimeError(f'Control definition unavailable: {rid}')
    chosen[0]['criteria']=case['customer_threshold']  # Captured, source-specific customer criterion.
    policy=OrganizationMethodology.from_dict(definition)
    intake=Intake('m7-q2b-'+cid.lower(),'Orion Synthetic Services',case['assessed_service'],
        'Synthetic production financial-transaction service',data='Restricted',access='Privileged',
        criticality='Critical',environment=case['environment'],as_of=date.fromisoformat(case['as_of']),
        organization_id=policy.definition['organization_id'],methodology=policy,
        network_access='Network connectivity',data_volume_records=100_000,
        service_dependency='Critical dependency / no viable workaround',
        system_data_criticality='Hosts or processes critical data')
    applicable={row.control_id for row in risk_and_applicability(intake)[2].controls}
    item={'case_id':cid,'domain':case['domain'],'control_id':rid,'case_status':'not_run',
          'case_as_of':case['as_of'],'customer_threshold':case['customer_threshold'],
          'policy_version':definition['version'],'policy_sha256':policy.fingerprint,
          'specialist_coverage':'manual_review_only' if rid=='PAM-01' else 'typed_tls_dr_candidates',
          'input_variant':variant,
          'input_sources':[], 'applicable':rid in applicable}
    if rid not in applicable:
        item.update(case_status='routing_unavailable',error_type='ControlNotApplicable')
        return item
    uploads=[]
    for source in case['sources']:
        m=metadata(case,source);raw,adapter_lines=evidence_bytes(case,source,variant)
        test_digest=digest(raw)
        up=read_upload(intake,source['filename'],raw,(rid,),**m)
        if up.evidence.content_sha256 != test_digest:
            raise RuntimeError('LMA parsed bytes whose hash does not match the explicit test input')
        uploads.append(up)
        item['input_sources'].append({'filename':source['filename'],
            'original_sha256':source['sha256'],'actual_evaluated_sha256':test_digest,
            'original_bytes_used':not bool(adapter_lines),'adapter_added_lines':adapter_lines,
            'declared_kind':m['kind'],'declared_service':m['service'],'declared_environment':m['environment'],
            'declared_observed_on':str(m['observed_on']) if m['observed_on'] else None,
            'lma_binding_fingerprint':up.evidence.fingerprint})
    model=build_assessment(intake,tuple(uploads))
    report_before=report_payload(model,())
    rows=[row for row in model.worklist.rows if row.requirement_id==rid]
    if len(rows)!=1:raise RuntimeError(f'Expected one assessment worklist row for {rid}; got {len(rows)}')
    item['worklist_outcome']=rows[0].outcome
    item['worklist_next_action']=rows[0].next_action
    item['typed_evaluation']=[brief_evaluation(ev) for ev in model.customer_context.get('evaluations',[])
        if ev.get('requirement_id',rid)==rid] if rid!='PAM-01' else []
    if rid in ('ENC-01','BCP-01'):
        # There should be exactly one matching typed evaluation in the one-control input.
        item['typed_evaluation']= [brief_evaluation(ev) for ev in model.customer_context.get('evaluations',[])
            if ev.get('requirement_id')==rid]
        # Fallback for legacy result shape lacking requirement_id; do not join other families.
        if not item['typed_evaluation']:
            evals=model.customer_context.get('evaluations',[])
            if len(evals)==1:item['typed_evaluation']=[brief_evaluation(evals[0])]
    draft=draft_followup(model,rid)
    if rid=='PAM-01' and draft is not None:raise RuntimeError('PAM-01 specialist output was unexpected; review runtime implementation changes')
    if draft:
        assert draft['requirement_id']==rid
        segments={(bound.document.filename,bound.fingerprint,seg.location):seg.text
                  for bound in model.documents for seg in bound.document.segments}
        for citation in draft['citations']:
            key=(citation['filename'],citation['source_fingerprint'],citation['location'])
            if key not in segments or citation['quote'] not in segments[key] or citation['confirmed'] is not False:
                raise RuntimeError('Proposed question includes invalid or confirmed citation')
    item['focused_draft']=draft
    item['followup_status']='unsupported_PAM_01' if rid=='PAM-01' else 'proposed_not_sent' if draft else 'none_proposed'
    report_after=report_payload(model,())
    if report_before!=report_after:raise RuntimeError('Read-only focused question generation changed report state')
    risk=report_after.get('risk',{});completion=report_after.get('review_completion',{})
    item['governance']={'approved_risk':risk.get('approved_risk'),
        'residual_score':risk.get('residual_score'),'vendor_approved':completion.get('vendor_approved'),
        'all_facts_unconfirmed':all(not f.confirmed for row in model.worklist.rows
                                   if row.review for f in row.review.facts)}
    if item['governance']!={'approved_risk':False,'residual_score':None,
                           'vendor_approved':False,'all_facts_unconfirmed':True}:
        item['case_status']='governance_safety_failure'
    else:item['case_status']='executed'
    return item

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--inputs',default=str(Path(__file__).with_name('blind_inputs.json')))
    p.add_argument('--out',required=True)
    p.add_argument('--execute',action='store_true',help='Run the real checked-out LMA code')
    p.add_argument('--repo',help='Real LMA checkout; required for --execute')
    p.add_argument('--expected-head',default=EXPECTED_MAIN)
    p.add_argument('--variant',choices=('original','metadata_envelope'),default='original',
                   help='Original exact-byte lane or explicitly DERIVED, non-scoreable metadata-envelope diagnostic lane')
    args=p.parse_args();out=Path(args.out).resolve();out.mkdir(parents=True,exist_ok=True)
    data,input_hash,source_manifest=inputs(args.inputs)
    summary={'schema_version':'m7-q2b-shadow-1','basis':'synthetic-only; no gold or human adjudication',
             'input_version':data['version'],'input_sha256':input_hash,'fixture_as_of':data['as_of'],
             'expected_repo_head':args.expected_head,'input_variant':args.variant,
             'execution_mode':'real_LMA' if args.execute else 'offline_preflight',
             'sources_checked':len(source_manifest),'cases_checked':len(data['cases']),
             'source_manifest':source_manifest,'cases':[],'code_execution_performed':False}
    if args.execute:
        if not args.repo:raise SystemExit('--repo is required for --execute')
        repo=Path(args.repo).resolve();state=git_status(repo);summary['git']=state
        if state['head']!=args.expected_head:
            raise SystemExit(f'Repository head {state["head"]} does not match pinned {args.expected_head}. Update pin after a fresh review.')
        if state['tracked_changes']:
            raise SystemExit('Repository has tracked changes; use a clean checkout for shadow testing.')
        if not (repo/'src/upload_assessment.py').exists() or not (repo/'app.py').exists():
            raise SystemExit('Not an LMA repository checkout.')
        if str(repo) not in sys.path:sys.path.insert(0,str(repo))
        summary['code_execution_performed']=True
        for case in data['cases']:
            try:summary['cases'].append(run_real_case(case,args.variant))
            except Exception as exc:
                summary['cases'].append({'case_id':case['case_id'],'domain':case['domain'],
                    'case_status':'execution_error','error_type':type(exc).__name__,
                    'error_message':str(exc)[:400]})
    summary['counts']={status:sum(x.get('case_status')==status for x in summary['cases'])
        for status in sorted({x.get('case_status') for x in summary['cases']})}
    json_dump(out/'shadow_results.json',summary)
    print(f'Wrote {out}/shadow_results.json; mode={summary["execution_mode"]}; variant={args.variant}; sources={len(source_manifest)}; cases executed={len(summary["cases"])}')
    print('No benchmark reference answers were accessed; no changes to repository, risk, or vendor records were requested.')

if __name__=='__main__':main()
