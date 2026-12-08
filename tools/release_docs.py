"""Keep README release details and the downloadable extension name in sync."""

import argparse
import json
import re
import shutil
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
START = "<!-- autocvat-release:start -->"
END = "<!-- autocvat-release:end -->"


def archive_name(version):
    return f"AutoCVAT_Extension_v{version}.zip"


def render_readme(version, original):
    before, start, rest = original.partition(START)
    old_block, end, after = rest.partition(END)
    if not start or not end or original.count(START) != 1 or original.count(END) != 1:
        raise SystemExit("README.md must have exactly one AutoCVAT release block.")

    newline = "\r\n" if old_block.startswith("\r\n") else "\n"
    content = f"**Phiên bản hiện tại** `v{version}` · **Gói tải từ Actions** `{archive_name(version)}`"
    return before + start + newline + content + newline + end + after


def write_extension_zip(extension, archive, *, portable=False):
    archive.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
        for path in sorted(extension.rglob("*")):
            if path.is_file():
                name = path.relative_to(extension).as_posix()
                info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = 0o644 << 16
                data = b"{}\n" if portable and name == "project_config.json" else path.read_bytes()
                bundle.writestr(info, data)


def package_extension(version, output):
    output.mkdir(parents=True, exist_ok=True)
    archive = output / archive_name(version)
    write_extension_zip(ROOT / "extension", archive, portable=True)
    shutil.copyfile(README, output / README.name)
    print(archive)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Fail if README.md is out of date")
    mode.add_argument("--package", type=Path, help="Write the versioned ZIP and README to a directory")
    args = parser.parse_args()

    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise SystemExit("VERSION must use the X.Y.Z format.")

    original = README.read_bytes().decode("utf-8")
    expected = render_readme(version, original)
    if args.check or args.package is not None:
        if original != expected:
            raise SystemExit("README.md is out of date. Run python tools/release_docs.py and commit the change.")
        manifest = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))
        if manifest.get("version") != version:
            raise SystemExit("extension/manifest.json does not match VERSION.")
        if args.package is not None:
            package_extension(version, args.package)
    elif original != expected:
        README.write_bytes(expected.encode("utf-8"))


if __name__ == "__main__":
    main()
