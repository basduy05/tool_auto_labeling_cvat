with open('extension/popup.html', 'r', encoding='utf-8') as f:
    text = f.read()

# Add font link
if 'family=VT323' not in text:
    text = text.replace(
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">',
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">\n    <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Readex+Pro:wght@300;400;500;600;700;800&family=VT323&display=swap">'
    )

# Update font families
text = text.replace(
    'font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;',
    'font-family: "Readex Pro", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;'
)

text = text.replace(
    '.brand-name {',
    '.brand-name {\n            font-family: "VT323", monospace;\n            font-size: 19px;\n            letter-spacing: 0.5px;'
)

text = text.replace(
    '.version-badge {',
    '.version-badge {\n            font-family: "VT323", monospace;\n            font-size: 14px;'
)

text = text.replace(
    '.motto-banner {',
    '.motto-banner {\n            font-family: "VT323", monospace;\n            font-size: 14.5px;\n            letter-spacing: 0.5px;'
)

with open('extension/popup.html', 'w', encoding='utf-8') as f:
    f.write(text)

print('Updated extension/popup.html successfully')
