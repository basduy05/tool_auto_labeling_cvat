with open('extension/popup.html', 'r', encoding='utf-8') as f:
    text = f.read()

# Update weights in popup.html
text = text.replace(
    'font-weight: 500;',
    'font-weight: 600;'
)
text = text.replace(
    'font-weight: 600;',
    'font-weight: 700;'
)
text = text.replace(
    'font-weight: 700;',
    'font-weight: 800;'
)

with open('extension/popup.html', 'w', encoding='utf-8') as f:
    f.write(text)

print('Updated extension/popup.html with bold weights successfully')
