#!/usr/bin/env python3
"""Update canonical version sources, then use the shared extension builder.

Old versioned archives are retained. This command never cleans release history.
"""
import argparse
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.build import extension as builder
from tools.release_docs import archive_name, render_readme, write_extension_zip


def parse_semver(ver_str):
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", ver_str.strip())
    if not match:
        raise ValueError("Version must have format X.Y.Z")
    return tuple(map(int, match.groups()))


def bump_semver(current_ver, bump_type):
    major, minor, patch = parse_semver(current_ver)
    value = bump_type.lower().strip()
    if value == "patch":
        return f"{major}.{minor}.{patch + 1}"
    if value == "minor":
        return f"{major}.{minor + 1}.0"
    if value == "major":
        return f"{major + 1}.0.0"
    parse_semver(value)
    return value


def get_short_version(full_ver):
    major, minor, _ = parse_semver(full_ver)
    return f"{major}.{minor}"


def rebuild_extension_zip(new_ver, new_ver_short=None):
    target = ROOT / "releases" / archive_name(new_ver)
    write_extension_zip(ROOT / "extension", target, portable=True)
    return target


def update_changelog(new_version, message):
    path = ROOT / "CHANGELOG.md"
    if not path.is_file():
        return
    content = path.read_text(encoding="utf-8")
    date = datetime.date.today().isoformat()
    entry = f"\n## [{new_version}] - {date}\n\n### Cải Tiến / Sửa Lỗi\n- {message or 'Cập nhật phiên bản.'}\n\n"
    index = content.find("## [")
    index = index if index >= 0 else len(content)
    path.write_text(content[:index] + entry + content[index:], encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bump", help="patch, minor, major, or X.Y.Z")
    parser.add_argument("-m", "--message", default="")
    args = parser.parse_args(argv)
    current = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    version = bump_semver(current, args.bump)
    # Validate inputs and JS before changing version sources.
    builder.main(["--check"])
    subprocess.run(["node", "--check", str(builder.SOURCE)], check=True)
    readme = ROOT / "README.md"
    rendered = render_readme(version, readme.read_bytes().decode("utf-8"))
    (ROOT / "VERSION").write_text(version + "\n", encoding="utf-8")
    manifest_path = ROOT / "extension/manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["version"] = version
    if "action" in manifest and "default_title" in manifest["action"]:
        manifest["action"]["default_title"] = re.sub(r"v[\d.]+", "v" + version, manifest["action"]["default_title"])
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    popup = ROOT / "extension/popup.html"
    html = popup.read_bytes().decode("utf-8")
    html = re.sub(r'(<span class="badge-version">)v[\d.]+(</span>)',
                  r"\g<1>v" + version + r"\g<2>", html)
    popup.write_bytes(html.encode("utf-8"))
    builder.update_source_version(version)
    builder.main([])
    rebuild_extension_zip(version)
    readme.write_bytes(rendered.encode("utf-8"))
    update_changelog(version, args.message)
    print(f"Updated {current} -> {version}; existing archives retained.")


if __name__ == "__main__":
    main()
