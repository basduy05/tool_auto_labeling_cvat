import os
import re
import shutil
import subprocess
import zipfile
import json

# 1. Đọc version đầy đủ hiện tại từ file VERSION
ver_file = 'VERSION'
version = '2.8.14'
if os.path.exists(ver_file):
    with open(ver_file, 'r', encoding='utf-8') as f:
        version = f.read().strip()

# 2. Lấy mã Git Commit SHA mới nhất
commit_sha = ""
try:
    res = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=3)
    if res.returncode == 0:
        commit_sha = res.stdout.strip()
except Exception:
    pass

# 3. Đọc và cập nhật mã nguồn mới nhất từ web_client/devtools_snippet.js
snippet_path = os.path.join('web_client', 'devtools_snippet.js')
if os.path.exists(snippet_path):
    with open(snippet_path, 'r', encoding='utf-8') as f:
        snippet_code = f.read()

    # Cập nhật APP_VERSION nếu cần
    snippet_code = re.sub(r"const APP_VERSION = '[^']+';", f"const APP_VERSION = '{version}';", snippet_code)

    # Cập nhật APP_COMMIT_SHA nếu có
    if commit_sha:
        snippet_code = re.sub(r"const APP_COMMIT_SHA = '[^']*';", f"const APP_COMMIT_SHA = '{commit_sha}';", snippet_code)

    with open(snippet_path, 'w', encoding='utf-8') as f:
        f.write(snippet_code)

    # Đồng bộ sang extension/bundle.js
    bundle_path = os.path.join('extension', 'bundle.js')
    with open(bundle_path, 'w', encoding='utf-8') as f:
        f.write(snippet_code)
    print("  [OK] Đã đồng bộ mã nguồn sang: extension/bundle.js")

    # Đồng bộ sang web_client/autocvat_widget.user.js giữ nguyên UserScript header
    user_script_path = os.path.join('web_client', 'autocvat_widget.user.js')
    if os.path.exists(user_script_path):
        with open(user_script_path, 'r', encoding='utf-8') as f:
            user_script = f.read()
        header_end = user_script.find('// ==/UserScript==')
        if header_end != -1:
            header = user_script[:header_end + len('// ==/UserScript==\n\n')]
            # Cập nhật @version trong Userscript header
            header = re.sub(r"// @version\s+[^\n]+", f"// @version      {version}", header)
            new_userscript = header + snippet_code
            with open(user_script_path, 'w', encoding='utf-8') as f:
                f.write(new_userscript)
            print("  [OK] Đã đồng bộ mã nguồn sang: web_client/autocvat_widget.user.js")

# 3.1 Cập nhật manifest.json và popup.html
manifest_path = os.path.join('extension', 'manifest.json')
if os.path.exists(manifest_path):
    with open(manifest_path, 'r', encoding='utf-8') as f:
        m_content = f.read()
    m_content = re.sub(r'"version":\s*"[^"]+"', f'"version": "{version}"', m_content)
    m_content = re.sub(r'"default_title":\s*"[^"]+"', f'"default_title": "AutoCVAT Assistant v{version} (Team A-005)"', m_content)
    with open(manifest_path, 'w', encoding='utf-8') as f:
        f.write(m_content)
    print("  [OK] Đã đồng bộ version sang: extension/manifest.json")

popup_html_path = os.path.join('extension', 'popup.html')
if os.path.exists(popup_html_path):
    with open(popup_html_path, 'r', encoding='utf-8') as f:
        p_content = f.read()
    p_content = re.sub(r'<span class="badge-version">[^<]+</span>', f'<span class="badge-version">v{version}</span>', p_content)
    with open(popup_html_path, 'w', encoding='utf-8') as f:
        f.write(p_content)
    print("  [OK] Đã đồng bộ version sang: extension/popup.html")

# 3.2 Ghi file cấu hình project_config.json chứa đường dẫn thư mục hiện tại
project_dir = os.path.abspath('.')
cfg_content = json.dumps({"project_dir": project_dir}, indent=2)
os.makedirs('extension', exist_ok=True)
with open(os.path.join('extension', 'project_config.json'), 'w', encoding='utf-8') as f:
    f.write(cfg_content)
print(f"  [OK] Đã ghi project_config.json ({project_dir})")

# 4. Tự động giải nén và đồng bộ vào thư mục CỐ ĐỊNH: AutoCVAT_Extension
fixed_ext_dir = 'AutoCVAT_Extension'
os.makedirs(fixed_ext_dir, exist_ok=True)
if os.path.exists('extension'):
    shutil.copytree('extension', fixed_ext_dir, dirs_exist_ok=True)
    print(f"  [OK] Đã đồng bộ tại chỗ vào thư mục cố định: {fixed_ext_dir}/")

# 5. Dọn dẹp các tệp zip cũ hoặc thư mục giải nén cũ có gắn số version
for f in os.listdir('.'):
    # Xóa file zip có gắn số version cũ (ví dụ AutoCVAT_Extension_v2.8.x.zip)
    if f.startswith('AutoCVAT_Extension_v') and f.endswith('.zip'):
        try:
            os.remove(f)
            print(f"  [Xóa] Đã dọn dẹp tệp zip phiên bản cũ: {f}")
        except Exception:
            pass
    # Xóa thư mục có gắn số version cũ (ví dụ AutoCVAT_Extension_v2.8.x/)
    elif f.startswith('AutoCVAT_Extension_v') and os.path.isdir(f):
        try:
            shutil.rmtree(f, ignore_errors=True)
            print(f"  [Xóa] Đã dọn dẹp thư mục tạm cũ: {f}")
        except Exception:
            pass

# 6. Đóng gói Extension zip với tên cố định duy nhất: AutoCVAT_Extension.zip
zip_name = 'AutoCVAT_Extension.zip'
if os.path.exists(zip_name):
    try:
        os.remove(zip_name)
    except Exception:
        pass

with zipfile.ZipFile(zip_name, 'w', zipfile.ZIP_DEFLATED) as zipf:
    for root, dirs, files in os.walk(fixed_ext_dir):
        for file in files:
            file_path = os.path.join(root, file)
            arcname = os.path.relpath(file_path, fixed_ext_dir)
            zipf.write(file_path, arcname)

print(f"  [OK] Hoàn tất đồng bộ và đóng gói cố định: {zip_name} ({os.path.getsize(zip_name)} bytes)")
