import os
import shutil
import zipfile

# Đọc version đầy đủ hiện tại từ file VERSION
ver_file = 'VERSION'
version = '2.8.11'
if os.path.exists(ver_file):
    with open(ver_file, 'r', encoding='utf-8') as f:
        version = f.read().strip()

zip_name = f'AutoCVAT_Extension_v{version}.zip'

# Xóa bất kỳ tệp zip nào không phải bản full version hiện tại
for f in os.listdir('.'):
    if f.startswith('AutoCVAT_Extension_v') and f.endswith('.zip') and f != zip_name:
        try:
            os.remove(f)
            print(f"Đã dọn dẹp tệp zip cũ: {f}")
        except Exception:
            pass

with zipfile.ZipFile(zip_name, 'w', zipfile.ZIP_DEFLATED) as zipf:
    for root, dirs, files in os.walk('extension'):
        for file in files:
            file_path = os.path.join(root, file)
            arcname = os.path.relpath(file_path, 'extension')
            zipf.write(file_path, arcname)

print(f'Sync completed successfully: {zip_name}')
