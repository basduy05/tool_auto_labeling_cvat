#!/usr/bin/env python3
"""
AutoCVAT Version Bumper (Team A-005)
Tự động đồng bộ hóa phiên bản trên toàn bộ 8 vị trí trong dự án:
- VERSION
- server.py
- extension/manifest.json
- extension/popup.html
- web_client/devtools_snippet.js
- extension/bundle.js
- web_client/autocvat_widget.user.js
- AutoCVAT_Extension_vX.Y.zip
- CHANGELOG.md
"""

import sys
import os
import re
import argparse
import datetime
import zipfile
import subprocess

def parse_semver(ver_str):
    m = re.match(r'^(\d+)\.(\d+)\.(\d+)$', ver_str.strip())
    if not m:
        raise ValueError(f"Định dạng phiên bản không hợp lệ: '{ver_str}'. Định dạng chuẩn là X.Y.Z (ví dụ: 2.8.1)")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))

def bump_semver(current_ver, bump_type):
    major, minor, patch = parse_semver(current_ver)
    b = bump_type.lower().strip()
    if b == 'patch':
        return f"{major}.{minor}.{patch + 1}"
    elif b == 'minor':
        return f"{major}.{minor + 1}.0"
    elif b == 'major':
        return f"{major + 1}.0.0"
    else:
        # Giả định người dùng nhập trực tiếp một số phiên bản (ví dụ: 2.9.0)
        parse_semver(b)
        return b

def get_short_version(full_ver):
    major, minor, _ = parse_semver(full_ver)
    return f"{major}.{minor}"

def update_file(path, replacements):
    if not os.path.exists(path):
        print(f"[CẢNH BÁO] Không tìm thấy file: {path}")
        return
    with open(path, 'r', encoding='utf-8') as f:
        content = f.read()

    original = content
    for pattern, repl in replacements:
        if isinstance(pattern, re.Pattern):
            content = pattern.sub(repl, content)
        else:
            content = content.replace(pattern, repl)

    if content != original:
        with open(path, 'w', encoding='utf-8') as f:
            f.write(content)
        print(f"  [OK] Cập nhật thành công: {path}")
    else:
        print(f"  [--] Không có thay đổi trong: {path}")

def rebuild_extension_zip(new_ver, new_ver_short=None):
    zip_name = f"AutoCVAT_Extension_v{new_ver}.zip"
    # Xóa file zip cũ nếu có
    for f in os.listdir('.'):
        if f.startswith('AutoCVAT_Extension_v') and f.endswith('.zip'):
            try:
                os.remove(f)
                print(f"  [Xóa] Tệp zip cũ: {f}")
            except Exception:
                pass

    print(f"  [Zip] Đang đóng gói tệp nén mới: {zip_name} ...")
    with zipfile.ZipFile(zip_name, 'w', zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk('extension'):
            for file in files:
                file_path = os.path.join(root, file)
                # Lưu đường dẫn tương đối trong zip
                arcname = os.path.relpath(file_path, 'extension')
                zf.write(file_path, arcname)

    print(f"  [OK] Đã tạo thành công {zip_name} ({os.path.getsize(zip_name)} bytes)")

    # Đồng thời tạo bản alias ngắn để tương thích ngược nếu cần
    if new_ver_short:
        legacy_zip = f"AutoCVAT_Extension_v{new_ver_short}.zip"
        if legacy_zip != zip_name:
            import shutil
            shutil.copy2(zip_name, legacy_zip)
            print(f"  [OK] Đã tạo bản alias tương thích: {legacy_zip}")

def update_changelog(new_version, message):
    changelog_path = 'CHANGELOG.md'
    if not os.path.exists(changelog_path):
        return

    today = datetime.date.today().strftime('%Y-%m-%d')
    new_entry = f"\n## [{new_version}] - {today}\n\n### Cải Tiến / Sửa Lỗi\n- {message or 'Cập nhật phiên bản và cải thiện hiệu năng hệ thống.'}\n"

    with open(changelog_path, 'r', encoding='utf-8') as f:
        content = f.read()

    # Chèn ngay dưới tiêu đề Changelog
    marker = "## ["
    idx = content.find(marker)
    if idx != -1:
        updated = content[:idx] + new_entry + "\n" + content[idx:]
    else:
        updated = content + new_entry

    with open(changelog_path, 'w', encoding='utf-8') as f:
        f.write(updated)
    print(f"  [OK] Đã cập nhật CHANGELOG.md với phiên bản [{new_version}]")

def main():
    parser = argparse.ArgumentParser(description="AutoCVAT Version Bumper (Team A-005)")
    parser.add_argument("bump", help="Loại nâng phiên bản: 'patch', 'minor', 'major' hoặc chuỗi phiên bản cụ thể (ví dụ: '2.8.1')")
    parser.add_argument("-m", "--message", help="Mô tả tóm tắt thay đổi để ghi vào CHANGELOG", default="")
    args = parser.parse_args()

    # 1. Đọc phiên bản hiện tại
    ver_file = 'VERSION'
    if os.path.exists(ver_file):
        with open(ver_file, 'r', encoding='utf-8') as f:
            current_ver = f.read().strip()
    else:
        current_ver = '2.8.0'

    try:
        new_ver = bump_semver(current_ver, args.bump)
    except Exception as e:
        print(f"[LỖI] {e}")
        sys.exit(1)

    cur_short = get_short_version(current_ver)
    new_short = get_short_version(new_ver)

    print("=" * 60)
    print(f"🚀 AUTOCVAT VERSION BUMP: v{current_ver} -> v{new_ver} (v{new_short})")
    print("=" * 60)

    # 2. Cập nhật VERSION
    with open(ver_file, 'w', encoding='utf-8') as f:
        f.write(new_ver + '\n')
    print(f"  [OK] Cập nhật: {ver_file} ({new_ver})")

    # 3. Cập nhật server.py
    update_file('server.py', [
        (re.compile(r'version="[\d\.]+"'), f'version="{new_ver}"'),
        (re.compile(r'"version":\s*"[\d\.]+"'), f'"version": "{new_ver}"'),
        (re.compile(r'"service":\s*"AutoCVAT Assistant API Server v[\d\.]+"'), f'"service": "AutoCVAT Assistant API Server v{new_short}"')
    ])

    # 4. Cập nhật extension/manifest.json
    update_file('extension/manifest.json', [
        (re.compile(r'"version":\s*"[\d\.]+"'), f'"version": "{new_ver}"'),
        (re.compile(r'"default_title":\s*"AutoCVAT Assistant v[\d\.]+(\s*\([^)]*\))?"'), f'"default_title": "AutoCVAT Assistant v{new_ver} (Team A-005)"')
    ])

    # 5. Cập nhật extension/popup.html
    update_file('extension/popup.html', [
        (re.compile(r'<span class="badge-version">v[\d\.]+</span>'), f'<span class="badge-version">v{new_ver}</span>')
    ])

    # 6. Cập nhật web_client/devtools_snippet.js
    update_file('web_client/devtools_snippet.js', [
        (re.compile(r'\*\s*AutoCVAT v[\d\.]+'), f'* AutoCVAT v{new_ver}'),
        (re.compile(r'<span class="autocvat-badge-version">v[\d\.]+</span>'), f'<span class="autocvat-badge-version">v{new_ver}</span>')
    ])

    # 7. Đồng bộ sang extension/bundle.js
    if os.path.exists('web_client/devtools_snippet.js'):
        with open('web_client/devtools_snippet.js', 'r', encoding='utf-8') as f:
            snippet_code = f.read()
        with open('extension/bundle.js', 'w', encoding='utf-8') as f:
            f.write(snippet_code)
        print("  [OK] Đồng bộ hóa: extension/bundle.js")

        # 8. Cập nhật web_client/autocvat_widget.user.js
        userscript_header = f"""// ==UserScript==
// @name         AutoCVAT Assistant - Team A-005 Crack The Egg
// @namespace    http://tampermonkey.net/
// @version      {new_ver}
// @description  Gán nhãn tự động chuẩn Team A-005 Crack The Egg: Hỗ trợ cvat.edufun.ai & CVAT Online HTTPS, Pose VF17 & Face Landmarks, Zero-Reload in-memory RAM
// @author       AutoCVAT Team A-005
// @match        https://cvat.edufun.ai/*
// @match        https://*.edufun.ai/*
// @match        https://*.cvat.ai/*
// @match        https://cvat.ai/*
// @match        http://localhost:*/*
// @match        http://127.0.0.1:*/*
// @match        *://*/*
// @include      *://*cvat*/*
// @include      *://*/tasks/*/jobs/*
// @grant        none
// @run-at       document-idle
// ==/UserScript==

"""
        with open('web_client/autocvat_widget.user.js', 'w', encoding='utf-8') as f:
            f.write(userscript_header + snippet_code)
        print("  [OK] Cập nhật và đồng bộ: web_client/autocvat_widget.user.js")

    # 9. Đóng gói lại tệp zip extension
    rebuild_extension_zip(new_ver, new_short)

    # 10. Cập nhật CHANGELOG.md
    update_changelog(new_ver, args.message)

    # 11. Kiểm tra cú pháp JavaScript
    print("\n[Kiểm Tra] Đang kiểm tra cú pháp JS...")
    try:
        subprocess.run(['node', '-c', 'web_client/devtools_snippet.js'], check=True)
        subprocess.run(['node', '-c', 'extension/bundle.js'], check=True)
        print("  [PASS] Cú pháp JavaScript hoàn toàn chính xác!")
    except Exception as e:
        print(f"  [LỖI] Cú pháp JS có vấn đề: {e}")

    print("\n" + "=" * 60)
    print("🎉 HOÀN TẤT NÂNG CẤP PHIÊN BẢN THÀNH CÔNG!")
    print("=" * 60)
    print("Các lệnh Git tiếp theo bạn nên chạy:")
    print(f"  git add .")
    print(f'  git commit -m "release: bump version to v{new_ver}"')
    print(f'  git tag -a v{new_ver} -m "Release version {new_ver}"')
    print(f"  git push origin main --tags")
    print("=" * 60)

if __name__ == '__main__':
    main()
