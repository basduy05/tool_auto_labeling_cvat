"""Check deployment file hashes, runtime compatibility and detector identities without inference or GT."""
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def main():
    manifest=json.loads((ROOT/'deployment/package_manifest.json').read_text(encoding='utf-8'))
    for row in manifest['files']:
        path=ROOT/row['path']
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=row['sha256']:
            raise SystemExit('Missing or changed package file: '+row['path'])
    from autocvat.services import ace_review as AR, annotation_reference as R
    rt=AR.runtime_for(ROOT,'bdd10_round5')
    for role in ('annotation_detector','prelabel_detector'):
        info=R.status(rt,role=role)
        if info is None:raise SystemExit('Missing model: '+role)
        print(role,info['name'],info['sha256'])
    print('PASS: package hashes, PAL5 profile and both model identities. No Test/GT opened.')


if __name__=='__main__':
    main()
