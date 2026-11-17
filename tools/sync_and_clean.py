import os
import shutil
import zipfile

with open('server.py', 'r', encoding='utf-8') as f:
    text = f.read()

text = text.replace('Backend Server v2.7', 'Backend Server v2.8.1')

with open('server.py', 'w', encoding='utf-8') as f:
    f.write(text)

if os.path.exists('AutoCVAT_Extension_v2.8'):
    shutil.copy2('extension/bundle.js', 'AutoCVAT_Extension_v2.8/bundle.js')
    shutil.copy2('extension/manifest.json', 'AutoCVAT_Extension_v2.8/manifest.json')
    shutil.copy2('extension/popup.html', 'AutoCVAT_Extension_v2.8/popup.html')

with zipfile.ZipFile('AutoCVAT_Extension_v2.8.zip', 'w', zipfile.ZIP_DEFLATED) as zipf:
    for root, dirs, files in os.walk('extension'):
        for file in files:
            file_path = os.path.join(root, file)
            arcname = os.path.relpath(file_path, 'extension')
            zipf.write(file_path, arcname)

print('Sync completed successfully')
