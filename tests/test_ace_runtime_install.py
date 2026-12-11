"""Runtime handoff uses an explicit allowlist, verified bytes and preserves local files."""
import copy
import hashlib
import json
from pathlib import Path
import zipfile

import pytest

from tools import ace_web_runtime as R


@pytest.fixture
def runtime(tmp_path):
    source=tmp_path/'source';(source/'configs').mkdir(parents=True)
    for rel in R.PATHS:
        p=source/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(('fixture '+rel).encode())
    secret=source/'runs/ace_datasets/private.json';secret.parent.mkdir(parents=True);secret.write_text('private')
    output=tmp_path/'runtime.zip';manifest=R.pack(source,output)
    dest=tmp_path/'destination';dest.mkdir()
    return source,dest,output,manifest


def test_pack_includes_only_runtime_and_install_is_repeatable(runtime):
    source,dest,archive,manifest=runtime
    assert R.manifest_for(source)==manifest
    with zipfile.ZipFile(archive) as z:assert set(z.namelist())==set(R.PATHS)
    R.install(dest,archive,manifest)
    assert R.installed(dest,manifest)
    R.install(dest,archive,manifest)
    assert not (dest/'runs/ace_datasets').exists()
    assert not any('token' in p or 'gt' in Path(p).parts for p in R.PATHS)


def test_conflicting_local_model_is_preserved_and_nothing_else_is_written(runtime):
    _,dest,archive,manifest=runtime
    model=dest/R.PATHS[-2];model.parent.mkdir(parents=True);model.write_bytes(b'friend model')
    with pytest.raises(ValueError,match='Preserving a different local file'):
        R.install(dest,archive,manifest)
    assert model.read_bytes()==b'friend model'
    assert len([p for p in dest.rglob('*') if p.is_file()])==1


def test_space_recovers_missing_files_and_model_pointers(runtime, monkeypatch):
    source, dest, _, manifest = runtime
    model = dest / 'runs/ace_generators/bdd100k_yolo11s.pt'
    model.parent.mkdir(parents=True)
    model.write_bytes(b'version https://git-lfs.github.com/spec/v1\n')
    calls = []

    def download(*, repo_id, repo_type, filename):
        assert repo_id == 'owner/space' and repo_type == 'space'
        calls.append(filename)
        return str(source / filename)

    monkeypatch.setattr('huggingface_hub.hf_hub_download', download)
    R.install_from_space(dest, 'owner/space', manifest)
    assert R.installed(dest, manifest)
    assert set(calls) == set(R.PATHS)

    calls.clear()
    R.install_from_space(dest, 'owner/space', manifest)
    assert not calls


def test_space_rejects_download_with_matching_size_and_bad_hash(runtime, monkeypatch):
    source, dest, _, manifest = runtime
    rel = R.PATHS[0]
    file = source / rel
    file.write_bytes(b'X' * file.stat().st_size)
    monkeypatch.setattr('huggingface_hub.hf_hub_download', lambda **kwargs: str(file))

    with pytest.raises(ValueError, match='failed verification'):
        R.install_from_space(dest, 'owner/space', manifest)
    assert not (dest / rel).exists()


def test_wrong_zip_hash_does_not_create_files(runtime):
    _,dest,archive,manifest=runtime
    archive.write_bytes(archive.read_bytes()+b'changed')
    with pytest.raises(ValueError,match='SHA-256/size mismatch'):R.install(dest,archive,manifest)
    assert not list(dest.iterdir())


def test_extra_or_duplicate_paths_are_rejected_before_any_write(runtime,tmp_path):
    _,dest,archive,manifest=runtime
    forged=tmp_path/'extra.zip'
    with zipfile.ZipFile(archive) as src,zipfile.ZipFile(forged,'w') as z:
        for name in src.namelist():z.writestr(name,src.read(name))
        z.writestr('../outside.txt','bad')
    manifest=copy.deepcopy(manifest);manifest['archive_bytes']=forged.stat().st_size;manifest['archive_sha256']=R.sha(forged)
    with pytest.raises(ValueError,match='Unexpected paths'):R.install(dest,forged,manifest)
    assert not list(dest.iterdir()) and not (tmp_path/'outside.txt').exists()


def test_corrupt_inner_entry_is_rejected_even_if_zip_hash_matches(runtime,tmp_path):
    _,dest,archive,manifest=runtime
    forged=tmp_path/'inner.zip'
    with zipfile.ZipFile(archive) as src,zipfile.ZipFile(forged,'w') as z:
        for name in src.namelist():
            data=src.read(name);z.writestr(name,b'X'+data[1:] if name==R.PATHS[-1] else data)
    manifest=copy.deepcopy(manifest);manifest['archive_bytes']=forged.stat().st_size;manifest['archive_sha256']=R.sha(forged)
    with pytest.raises(ValueError,match='entry hash mismatch'):R.install(dest,forged,manifest)
    assert not list(dest.iterdir())


def test_redirect_never_leaks_github_auth_to_asset_host():
    import urllib.request
    req=urllib.request.Request('https://api.github.com/asset',headers={'Authorization':'Bearer fixture'})
    redirect=R.SafeRedirect().redirect_request(req,None,302,'',{},'https://release-assets.githubusercontent.com/file')
    assert redirect.get_header('Authorization') is None
    with pytest.raises(ValueError,match='non-HTTPS'):
        R.SafeRedirect().redirect_request(req,None,302,'',{},'http://elsewhere.invalid')
