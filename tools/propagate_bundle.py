with open('web_client/devtools_snippet.js', 'r', encoding='utf-8') as f:
    snippet_code = f.read()

# 1. Update extension/bundle.js
with open('extension/bundle.js', 'w', encoding='utf-8') as f:
    f.write(snippet_code)

# 2. Update web_client/autocvat_widget.user.js
with open('web_client/autocvat_widget.user.js', 'r', encoding='utf-8') as f:
    user_script = f.read()

# Extract header from userscript
header_end = user_script.find('// ==/UserScript==')
if header_end != -1:
    header = user_script[:header_end + len('// ==/UserScript==\n\n')]
    new_userscript = header + snippet_code
    with open('web_client/autocvat_widget.user.js', 'w', encoding='utf-8') as f:
        f.write(new_userscript)
    print('Updated autocvat_widget.user.js successfully')

print('Propagated to bundle.js and autocvat_widget.user.js')
