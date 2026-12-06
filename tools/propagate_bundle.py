"""Đồng bộ web_client/devtools_snippet.js (nguồn duy nhất) sang mọi bundle rồi xác minh bằng SHA-256.

Đích:
  - extension/bundle.js
  - AutoCVAT_Extension/bundle.js
  - AutoCVAT_Extension.zip -> bundle.js (chỉ thay đúng member này, ở gốc zip hoặc trong thư mục AutoCVAT_Extension/)
  - web_client/autocvat_widget.user.js (giữ nguyên header ==UserScript==)

Bản cũ chỉ ghi 2/4 đích và ghi ở chế độ text (đổi kiểu xuống dòng theo hệ điều hành).
Bản này sao chép từng byte, rồi đọc lại tất cả đích để so hash; lệch là thoát mã 1.
Chế độ --check chuẩn hóa LF để kiểm tra nhất quán trên các hệ điều hành.

Canonical bundle hash = SHA-256 của snippet sau khi chuẩn hóa xuống dòng về LF
(trùng nội dung blob git, không phụ thuộc core.autocrlf). Ghi vào web_client/bundle_manifest.json.

Chạy:  python tools/propagate_bundle.py          (đồng bộ + xác minh)
       python tools/propagate_bundle.py --check  (chỉ xác minh, không ghi)
"""
import hashlib
import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / 'web_client' / 'devtools_snippet.js'
COPIES = [ROOT / 'extension' / 'bundle.js', ROOT / 'AutoCVAT_Extension' / 'bundle.js']
USERSCRIPT = ROOT / 'web_client' / 'autocvat_widget.user.js'
ZIP = ROOT / 'AutoCVAT_Extension.zip'
ZIP_MEMBERS = ('bundle.js', 'AutoCVAT_Extension/bundle.js')
MANIFEST = ROOT / 'web_client' / 'bundle_manifest.json'
HEADER_END = b'// ==/UserScript=='


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(data):
    return sha(data.replace(b'\r\n', b'\n'))


def userscript_parts(data):
    end = data.find(HEADER_END)
    if end < 0:
        raise SystemExit('Không tìm thấy header ==/UserScript== trong ' + str(USERSCRIPT))
    end += len(HEADER_END)
    newline = b'\r\n' if data[end:end + 2] == b'\r\n' else b'\n'
    end += len(newline) * 2  # header + một dòng trống
    return data[:end], data[end:]


def zip_member(archive):
    found = [name for name in archive.namelist() if name in ZIP_MEMBERS]
    if len(found) != 1:
        raise SystemExit('Cần đúng một bundle.js trong ' + ZIP.name + ', tìm thấy: ' + str(found))
    return found[0]


def write_zip_member(body):
    with tempfile.NamedTemporaryFile(delete=False, dir=ROOT, suffix='.zip') as tmp:
        tmp_path = Path(tmp.name)
    try:
        with zipfile.ZipFile(ZIP) as old, zipfile.ZipFile(tmp_path, 'w', zipfile.ZIP_DEFLATED) as new:
            member = zip_member(old)
            prefix = member.rsplit('bundle.js', 1)[0]
            popup_sync = {
                prefix + 'manifest.json': (ROOT / 'AutoCVAT_Extension' / 'manifest.json').read_bytes(),
                prefix + 'popup.html': (ROOT / 'AutoCVAT_Extension' / 'popup.html').read_bytes(),
                prefix + 'popup.js': (ROOT / 'AutoCVAT_Extension' / 'popup.js').read_bytes(),
            }
            for info in old.infolist():
                if info.filename == member:
                    new.writestr(info, body)
                elif info.filename in popup_sync:
                    new.writestr(info, popup_sync[info.filename])
                else:
                    new.writestr(info, old.read(info.filename))
        shutil.move(str(tmp_path), ZIP)
    finally:
        tmp_path.unlink(missing_ok=True)


def collect(source):
    found = {path.relative_to(ROOT).as_posix(): path.read_bytes() for path in COPIES}
    found[USERSCRIPT.relative_to(ROOT).as_posix() + ' (sau header)'] = userscript_parts(USERSCRIPT.read_bytes())[1]
    with zipfile.ZipFile(ZIP) as archive:
        member = zip_member(archive)
        found[ZIP.name + ':' + member] = archive.read(member)
    return found


def check_version_consistency(source_bytes):
    """Cảnh báo nếu VERSION lệch APP_VERSION trong snippet hoặc manifest extension."""
    ver_file = ROOT / 'VERSION'
    if not ver_file.exists():
        return
    expected_ver = ver_file.read_text(encoding='utf-8').strip()
    source_text = source_bytes.decode('utf-8', errors='replace')
    m = re.search(r"APP_VERSION\s*=\s*['\"]([^'\"]+)['\"]", source_text)
    if m and m.group(1) != expected_ver:
        print(f"CẢNH BÁO: VERSION ({expected_ver}) != devtools_snippet.js APP_VERSION ({m.group(1)})")
    for mf_rel in ('extension/manifest.json', 'AutoCVAT_Extension/manifest.json'):
        mf_path = ROOT / mf_rel
        if mf_path.exists():
            mf_ver = json.loads(mf_path.read_text(encoding='utf-8')).get('version')
            if mf_ver != expected_ver:
                print(f"CẢNH BÁO: VERSION ({expected_ver}) != {mf_rel} version ({mf_ver})")


def main():
    check_only = '--check' in sys.argv
    source = SOURCE.read_bytes()
    check_version_consistency(source)
    if not check_only:
        for path in COPIES:
            path.write_bytes(source)
        header, _ = userscript_parts(USERSCRIPT.read_bytes())
        USERSCRIPT.write_bytes(header + source)
        write_zip_member(source)

    hash_bytes = canonical if check_only else sha
    expected = hash_bytes(source)
    targets = collect(source)
    print('Nguồn  ' + expected + '  ' + str(SOURCE.relative_to(ROOT)))
    bad = []
    for name, data in targets.items():
        actual = hash_bytes(data)
        ok = actual == expected
        print(('OK     ' if ok else 'LỆCH   ') + actual + '  ' + name)
        if not ok:
            bad.append(name)
    if bad:
        raise SystemExit('Bundle lệch nguồn: ' + ', '.join(bad) + '. Chạy lại không có --check.')

    manifest = {
        'source': 'web_client/devtools_snippet.js',
        'canonical_sha256_lf': canonical(source),
        'note': 'canonical_sha256_lf = SHA-256 của snippet với xuống dòng LF (trùng blob git). '
                'Lệnh --check chuẩn hóa LF trước khi so sánh các bản bundle.',
        'targets': sorted(targets),
    }
    if not check_only:
        MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    elif MANIFEST.exists() and json.loads(MANIFEST.read_text(encoding='utf-8')).get('canonical_sha256_lf') != manifest['canonical_sha256_lf']:
        raise SystemExit('bundle_manifest.json không khớp snippet hiện tại.')
    print('Canonical bundle hash (LF): ' + manifest['canonical_sha256_lf'])


if __name__ == '__main__':
    main()
