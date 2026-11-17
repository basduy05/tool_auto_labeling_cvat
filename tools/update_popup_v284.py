with open('extension/popup.html', 'r', encoding='utf-8') as f:
    text = f.read()

# Replace font links
text = text.replace(
    'family=Readex+Pro:wght@300;400;500;600;700;800&family=VT323&display=swap',
    'family=Handjet:wght@400;500;600;700;800;900&family=Manrope:wght@400;500;600;700;800&display=swap'
)

# Replace font families
text = text.replace(
    'font-family: "Readex Pro", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;',
    'font-family: "Manrope", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;'
)

text = text.replace(
    'font-family: "VT323", monospace;',
    'font-family: "Handjet", monospace;'
)

with open('extension/popup.html', 'w', encoding='utf-8') as f:
    f.write(text)

print('Updated extension/popup.html with Handjet and Manrope successfully')
