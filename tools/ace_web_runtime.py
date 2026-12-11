"""Install the exact ACE web runtime after git pull; never replace different local artifacts.

python tools/ace_web_runtime.py
python tools/ace_web_runtime.py --archive path/to/ACE_Web_Runtime_v2.23.2.zip
Maintainer: python tools/ace_web_runtime.py --pack path/to/new.zip
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = 'configs/ace_web_runtime.json'
REPO = 'basduy05/tool_auto_labeling_cvat'
TAG = 'ace-web-v2.23.2'
ASSET = 'ACE_Web_Runtime_v2.23.2.zip'
PATHS = (
    'runs/ace/clc_params.json',
    'runs/ace_v2/effort_policy.json',
    'runs/correction_v1/estimator.json',
    'runs/ace_ops/ops_policy.json',
    'runs/pal_v223_archive/round5/p1/contract_manifest.json',
    'runs/pal_v223_archive/round5/p1/predictions.jsonl',
    'runs/pal_v223_archive/round5/checkpoint/last.pt',
    'runs/ace_generators/bdd100k_yolo11s.pt',
    'runs/ace_live/prenms_validation_round5.json',
)


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def pack(root, output):
    root, output = Path(root), Path(output)
    if output.exists():
        raise ValueError('Archive already exists; choose a new output path.')
    rows = []
    for rel in PATHS:
        p = root / rel
        rows.append({'path':rel, 'bytes':p.stat().st_size, 'sha256':sha(p)})
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for rel in PATHS:
            info = zipfile.ZipInfo(rel, date_time=(2026,12,11,0,0,0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, (root / rel).read_bytes())
    manifest = {'schema_version':'m31.ace.web_runtime.v1', 'repository':REPO, 'release_tag':TAG,
        'asset_name':ASSET, 'archive_sha256':sha(output), 'archive_bytes':output.stat().st_size,
        'files':rows, 'contains_images':False, 'contains_gt':False, 'contains_credentials':False,
        'note':'Frozen runtime dependencies only. No existing datasets, CVAT journals or GT. '
               'YOLO11s source: https://huggingface.co/dronefreak/bdd100k-yolo11s; PAL5 is the group checkpoint.'}
    (root / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf-8', newline='\n')
    return manifest


def manifest_for(root):
    data = json.loads((Path(root) / MANIFEST).read_text(encoding='utf-8'))
    if (data.get('schema_version') != 'm31.ace.web_runtime.v1' or data.get('repository') != REPO or
            {r['path'] for r in data['files']} != set(PATHS) or len(data['files']) != len(PATHS)):
        raise ValueError('Unexpected runtime manifest. Pull the matching code version.')
    return data


def installed(root, manifest):
    return all((Path(root)/r['path']).is_file() and sha(Path(root)/r['path']) == r['sha256'] for r in manifest['files'])


def install_from_space(root, space_id, manifest):
    from huggingface_hub import hf_hub_download

    for row in manifest['files']:
        destination = Path(root) / row['path']
        if destination.is_file() and sha(destination) == row['sha256']:
            continue
        print(f"[AutoCVAT HF] Fetching {row['path']} from {space_id}", flush=True)
        source = Path(hf_hub_download(repo_id=space_id, repo_type='space', filename=row['path']))
        if source.stat().st_size != row['bytes'] or sha(source) != row['sha256']:
            raise ValueError(f"ACE runtime file from {space_id} failed verification: {row['path']}")

        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix='.ace-install-', delete=False) as stream:
            temp = Path(stream.name)
        try:
            shutil.copyfile(source, temp)
            temp.replace(destination)
        finally:
            temp.unlink(missing_ok=True)


def install(root, archive, manifest):
    root, archive = Path(root).resolve(), Path(archive)
    if sha(archive) != manifest['archive_sha256'] or archive.stat().st_size != manifest['archive_bytes']:
        raise ValueError('Runtime ZIP SHA-256/size mismatch. Nothing was installed.')
    with zipfile.ZipFile(archive) as z:
        entries = z.infolist()
        expected = {r['path']:r for r in manifest['files']}
        if len(entries) != len(expected) or {e.filename for e in entries} != set(expected):
            raise ValueError('Unexpected paths or duplicate files in runtime ZIP.')
        # Validate the whole package and all local conflicts BEFORE writing anything.
        for e in entries:
            row = expected[e.filename]
            if e.file_size != row['bytes']:
                raise ValueError('Runtime entry size mismatch: '+e.filename)
            with z.open(e) as stream:
                if hashlib.file_digest(stream,'sha256').hexdigest() != row['sha256']:
                    raise ValueError('Runtime entry hash mismatch: '+e.filename)
            destination = (root / PurePosixPath(e.filename)).resolve()
            if not destination.is_relative_to(root):
                raise ValueError('Runtime path leaves the checkout: '+e.filename)
            if destination.exists() and (not destination.is_file() or sha(destination) != row['sha256']):
                raise ValueError('Preserving a different local file: '+e.filename+
                                 '. Back it up or use a fresh checkout before installing.')
        for e in entries:
            destination = root / e.filename
            if destination.is_file():
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(prefix='.ace-install-', dir=destination.parent)
            os.close(fd)
            temp = Path(name)
            try:
                with z.open(e) as src, temp.open('wb') as dst:
                    shutil.copyfileobj(src, dst)
                temp.replace(destination)
            finally:
                temp.unlink(missing_ok=True)
    if not installed(root, manifest):
        raise ValueError('Runtime verification failed after installation.')


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlparse(newurl).scheme != 'https':
            raise ValueError('Refusing a non-HTTPS download redirect.')
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected and urllib.parse.urlparse(req.full_url).netloc != urllib.parse.urlparse(newurl).netloc:
            redirected.remove_header('Authorization')
        return redirected


def github_token(root):
    token = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
    if token:
        return token
    try:
        result = subprocess.run(['git','-c','credential.interactive=never','credential','fill'], cwd=root,
            input='protocol=https\nhost=github.com\npath='+REPO+'.git\n\n', capture_output=True,
            text=True, timeout=25, env={**os.environ,'GIT_TERMINAL_PROMPT':'0','GCM_INTERACTIVE':'never'})
        fields = dict(line.split('=',1) for line in result.stdout.splitlines() if '=' in line)
        return fields.get('password')
    except (OSError, subprocess.TimeoutExpired):
        return None


def download(root, manifest):
    cache = Path(root) / 'data/local/runtime_downloads'
    cache.mkdir(parents=True, exist_ok=True)
    dest = cache / manifest['asset_name']
    if dest.is_file() and sha(dest) == manifest['archive_sha256']:
        return dest
    token = github_token(root)
    headers = {'User-Agent':'AutoCVAT-ACE-runtime', 'Accept':'application/vnd.github+json',
               'X-GitHub-Api-Version':'2022-11-28'}
    if token:
        headers['Authorization'] = 'Bearer '+token
    opener = urllib.request.build_opener(SafeRedirect())
    url = 'https://api.github.com/repos/'+REPO+'/releases/tags/'+manifest['release_tag']
    with opener.open(urllib.request.Request(url, headers=headers), timeout=60) as response:
        release = json.load(response)
    assets = [a for a in release.get('assets',[]) if a['name'] == manifest['asset_name']]
    if len(assets) != 1 or assets[0]['size'] != manifest['archive_bytes']:
        raise ValueError('Matching runtime asset is not available in the GitHub release.')
    headers['Accept'] = 'application/octet-stream'
    temp = dest.with_suffix('.download')
    try:
        with opener.open(urllib.request.Request(assets[0]['url'], headers=headers), timeout=180) as src, temp.open('wb') as dst:
            size = 0
            while chunk := src.read(1024*1024):
                size += len(chunk)
                if size > manifest['archive_bytes']:
                    raise ValueError('Download exceeds expected runtime size.')
                dst.write(chunk)
        if sha(temp) != manifest['archive_sha256']:
            raise ValueError('Downloaded runtime ZIP hash mismatch.')
        temp.replace(dest)
    finally:
        temp.unlink(missing_ok=True)
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path)
    parser.add_argument('--pack', type=Path)
    args = parser.parse_args()
    try:
        if args.pack:
            data = pack(ROOT, args.pack)
            print('Packed:',args.pack,'SHA256:',data['archive_sha256'])
            return 0
        manifest = manifest_for(ROOT)
        if not installed(ROOT, manifest):
            install(ROOT, args.archive or download(ROOT, manifest), manifest)
        print('PASS: runtime files and both model hashes match. No inference, GT or CVAT writes.')
        return 0
    except urllib.error.HTTPError as exc:
        print(f'GitHub download failed (HTTP {exc.code}). This private repository needs GitHub access.')
        print('Download '+ASSET+' from the repository Releases page, then run:')
        print('python tools/ace_web_runtime.py --archive <path-to-ZIP>')
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, urllib.error.URLError) as exc:
        print('Runtime not installed:',exc)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
