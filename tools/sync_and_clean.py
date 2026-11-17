import os
import re
import shutil
import subprocess
import zipfile

# 1. Đọc version đầy đủ hiện tại từ file VERSION
ver_file = 'VERSION'
version = '2.8.12'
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

zip_name = f'AutoCVAT_Extension_v{version}.zip'

# 4. Xóa bất kỳ tệp zip hoặc thư mục giải nén nào không phải bản full version hiện tại
for f in os.listdir('.'):
    if f.startswith('AutoCVAT_Extension_v') and f.endswith('.zip') and f != zip_name:
        try:
            os.remove(f)
            print(f"  [Xóa] Đã dọn dẹp tệp zip cũ: {f}")
        except Exception:
            pass
    elif f.startswith('AutoCVAT_Extension_v') and os.path.isdir(f):
        try:
            shutil.rmtree(f, ignore_errors=True)
            print(f"  [Xóa] Đã dọn dẹp thư mục giải nén tạm: {f}")
        except Exception:
            pass

# 5. Đóng gói Extension zip mới
with zipfile.ZipFile(zip_name, 'w', zipfile.ZIP_DEFLATED) as zipf:
    for root, dirs, files in os.walk('extension'):
        for file in files:
            file_path = os.path.join(root, file)
            arcname = os.path.relpath(file_path, 'extension')
            zipf.write(file_path, arcname)

print(f"  [OK] Hoàn tất đồng bộ và đóng gói: {zip_name} ({os.path.getsize(zip_name)} bytes)")
