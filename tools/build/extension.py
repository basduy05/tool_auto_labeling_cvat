"""One deterministic source/build pipeline for all AutoCVAT widget distributions."""
import argparse
import hashlib
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "web_client/devtools_snippet.js"
SOURCE_MANIFEST = ROOT / "web_client/sources.json"
COPIES = [ROOT / "extension/bundle.js", ROOT / "AutoCVAT_Extension/bundle.js"]
USERSCRIPT = ROOT / "web_client/autocvat_widget.user.js"
ZIP = ROOT / "releases/AutoCVAT_Extension.zip"
MANIFEST = ROOT / "web_client/bundle_manifest.json"
HEADER_END = b"// ==/UserScript=="
ZIP_MEMBERS = ("bundle.js", "AutoCVAT_Extension/bundle.js")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(data):
    return sha(data.replace(b"\r\n", b"\n"))


def source_parts():
    spec = json.loads(SOURCE_MANIFEST.read_text(encoding="utf-8"))
    if spec["format"] != 1 or spec["source_type"] != "ordered-iife-fragments":
        raise ValueError("Unsupported widget source manifest")
    base = ROOT / "web_client/src"
    result = []
    for name in spec["parts"]:
        path = (base / name).resolve()
        if not path.is_relative_to(base.resolve()):
            raise ValueError("Source path escapes web_client/src")
        result.append(path)
    if not result or len(set(result)) != len(result):
        raise ValueError("Empty or duplicate source parts")
    return result


def build_widget(*, check=False):
    parts = source_parts()
    data = b"".join(path.read_bytes() for path in parts)
    if check:
        if not SOURCE.is_file() or canonical(SOURCE.read_bytes()) != canonical(data):
            raise SystemExit("Generated widget is stale; run python tools/propagate_bundle.py")
    else:
        SOURCE.write_bytes(data)
    return data


def update_source_version(version):
    patterns = [
        (r"\*\s*AutoCVAT v[\d.]+", "* AutoCVAT v" + version),
        (r"const\s+APP_VERSION\s*=\s*['\"][^'\"]+['\"]", "const APP_VERSION = '" + version + "'"),
        (r'(<span[^>]*id="autocvat-header-version"[^>]*>)\s*v?[\d.]+(\s*</span>)',
         r"\g<1>v" + version + r"\g<2>"),
        (r'<span class="autocvat-badge-version">v[\d.]+</span>',
         '<span class="autocvat-badge-version">v' + version + '</span>'),
    ]
    for path in source_parts():
        text = path.read_bytes().decode("utf-8")
        changed = text
        for pattern, replacement in patterns:
            changed = re.sub(pattern, replacement, changed)
        if changed != text:
            path.write_bytes(changed.encode("utf-8"))


def userscript_parts(data):
    end = data.find(HEADER_END)
    if end < 0:
        raise SystemExit("Missing userscript metadata header")
    end += len(HEADER_END)
    newline = b"\r\n" if data[end:end+2] == b"\r\n" else b"\n"
    end += len(newline)*2
    return data[:end], data[end:]


def zip_member(archive):
    found = [name for name in archive.namelist() if name in ZIP_MEMBERS]
    if len(found) != 1:
        raise SystemExit("Expected exactly one widget bundle in ZIP")
    return found[0]


def write_zip_member(body):
    # Keep this public helper for legacy callers, but package from canonical extension sources.
    from tools.release_docs import write_extension_zip
    write_extension_zip(ROOT / "extension", ZIP, portable=True)


def check_version_consistency(source_bytes):
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    match = re.search(rb"APP_VERSION\s*=\s*['\"]([^'\"]+)['\"]", source_bytes)
    if not match or match[1].decode() != version:
        raise SystemExit("Widget APP_VERSION differs from VERSION")
    header, _ = userscript_parts(USERSCRIPT.read_bytes())
    user_version = re.search(rb"// @version\s+([^\r\n]+)", header)
    if not user_version or user_version[1].decode().strip() != version:
        raise SystemExit("Userscript metadata version differs from VERSION")
    for folder in ("extension", "AutoCVAT_Extension"):
        metadata = json.loads((ROOT/folder/"manifest.json").read_text(encoding="utf-8"))
        if metadata["version"] != version:
            raise SystemExit(folder + "/manifest.json differs from VERSION")
        popup = (ROOT/folder/"popup.html").read_text(encoding="utf-8")
        if f'<span class="badge-version">v{version}</span>' not in popup:
            raise SystemExit(folder + "/popup.html differs from VERSION")


def sync_distributions(data):
    source = ROOT / "extension"
    installed = ROOT / "AutoCVAT_Extension"
    source.joinpath("bundle.js").write_bytes(data)
    installed.mkdir(exist_ok=True)
    for path in source.rglob("*"):
        if path.is_file() and path.name != "project_config.json":
            dest = installed / path.relative_to(source)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
    header, _ = userscript_parts(USERSCRIPT.read_bytes())
    version = (ROOT/"VERSION").read_text(encoding="utf-8").strip()
    header = re.sub(rb"// @version[^\r\n]+", ("// @version      "+version).encode(), header)
    USERSCRIPT.write_bytes(header+data)
    write_zip_member(data)


def collect(source):
    targets = {path.relative_to(ROOT).as_posix(): path.read_bytes() for path in COPIES}
    targets[USERSCRIPT.relative_to(ROOT).as_posix()+" (sau header)"] = userscript_parts(USERSCRIPT.read_bytes())[1]
    with zipfile.ZipFile(ZIP) as archive:
        targets[ZIP.name+":"+zip_member(archive)] = archive.read(zip_member(archive))
    return targets


def verify_assets():
    source = ROOT/"extension"
    installed = ROOT/"AutoCVAT_Extension"
    with zipfile.ZipFile(ZIP) as archive:
        prefix = zip_member(archive).removesuffix("bundle.js")
        for path in source.rglob("*"):
            if not path.is_file() or path.name == "project_config.json":
                continue
            name = path.relative_to(source).as_posix()
            other = installed/name
            expected = path.read_bytes()
            def equal(a,b):
                return canonical(a)==canonical(b) if path.suffix in {".js",".html",".json",".txt"} else a==b
            if not other.is_file() or not equal(expected,other.read_bytes()):
                raise SystemExit("Installed extension differs: "+name)
            if not equal(expected,archive.read(prefix+name)):
                raise SystemExit("ZIP extension differs: "+name)
        local = prefix+"project_config.json"
        if local in archive.namelist() and json.loads(archive.read(local)) != {}:
            raise SystemExit("Portable ZIP must not embed project_config.json local paths or keys")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true",help="Verify sources and distributions without writing")
    args=parser.parse_args(argv)
    data=build_widget(check=args.check)
    if not args.check:
        sync_distributions(data)
    check_version_consistency(data)
    for name,value in collect(data).items():
        if canonical(value)!=canonical(data):
            raise SystemExit("Bundle differs from source: "+name)
    verify_assets()
    metadata={"source":"web_client/sources.json","generated_widget":"web_client/devtools_snippet.js",
              "canonical_sha256_lf":canonical(data),
              "targets":sorted(collect(data)),
              "parts":[p.relative_to(ROOT).as_posix()for p in source_parts()]}
    if args.check:
        if not MANIFEST.is_file() or json.loads(MANIFEST.read_text(encoding="utf-8")) != metadata:
            raise SystemExit("bundle_manifest.json is stale")
    else:
        MANIFEST.write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+"\n",encoding="utf-8",newline="\n")
    print("PASS: source fragments, widget, extension assets, userscript, ZIP and versions match")
    print("Canonical bundle hash (LF): "+canonical(data))


if __name__=="__main__":
    main()
