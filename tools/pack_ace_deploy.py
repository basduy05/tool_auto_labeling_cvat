"""Package the current web + code + explicit runtime artifacts, never the entire runs/ tree."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]


def package(output):
    if output.exists():raise ValueError('Output already exists; choose a new name')
    files={}
    for folder in ('autocvat','m31_core','m31_audit','m31','nodes','elements','tools'):
        for p in (ROOT/folder).rglob('*.py'):
            if '__pycache__' not in p.parts:files[p.relative_to(ROOT).as_posix()]=p
    for folder in ('deployment','web_client/ace_app','web_client/src/shared','extension/fonts'):
        for p in (ROOT/folder).rglob('*'):
            if p.is_file() and p.suffix in ('.py','.js','.html','.css','.part','.woff2','.json','.txt','.sh','.md'):
                files[p.relative_to(ROOT).as_posix()]=p
    for rel in ('server.py','detector_adapter.py','VERSION'):
        files[rel]=ROOT/rel
    for name in ('ace_profiles.json','annotation_review_v1.json','effort_levels.json','detector_models.json'):
        files['configs/'+name]=ROOT/'configs'/name
    profile=json.loads((ROOT/'configs/ace_profiles.json').read_text(encoding='utf-8'))['profiles'][0]
    # Frozen internal dependencies remain required by Runtime; judges cannot select their old modes.
    artifacts=[profile['clc_params'],profile['policy'],profile['correction_estimator'],profile['ops_policy'],
               profile['bundle_dir']+'/contract_manifest.json',profile['bundle_dir']+'/predictions.jsonl',
               profile['annotation_review']['annotation_detector']['weights'],profile['prelabel_detector']['weights']]
    for rel in artifacts:
        p=ROOT/rel
        if not p.is_file():raise ValueError('Missing runtime artifact: '+rel)
        files[rel]=p
    profile=dict(profile)
    profile['annotation_review']=dict(profile['annotation_review'])
    profile['annotation_review'].pop('reference_detector',None)
    profile.pop('gt_reports',None)
    profile.pop('live_detector',None)
    payloads={rel:p.read_bytes() for rel,p in sorted(files.items())}
    payloads['configs/ace_profiles.json']=(json.dumps({'schema_version':'m31.ace.profiles.v1','profiles':[profile]},ensure_ascii=False,indent=2)+'\n').encode()
    rows=[{'path':rel,'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)} for rel,data in payloads.items()]
    manifest={'schema_version':'m31.ace.deploy_package.v1','files':rows,'contains_gt':False,
              'contains_existing_datasets':False,'contains_credentials':False,
              'note':'Current workspace snapshot, not a Git commit. Shared judge access; no per-user dataset isolation.'}
    output.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(output,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for rel,data in payloads.items():z.writestr('ace-web/'+rel,data)
        z.writestr('ace-web/deployment/package_manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2))
    print(json.dumps({'output':str(output),'files':len(rows),'size_mib':round(output.stat().st_size/1024**2,2),
                      'sha256':hashlib.sha256(output.read_bytes()).hexdigest()},ensure_ascii=False))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    package(args.output.resolve())
