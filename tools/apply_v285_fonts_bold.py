import re

with open('web_client/devtools_snippet.js', 'r', encoding='utf-8') as f:
    code = f.read()

# 1. Update panel width to 545px to prevent scrollbar from clipping "Thuộc tính CVAT"
code = code.replace(
    """        #autocvat-panel {
            width: 530px;
            max-width: calc(100vw - 32px);""",
    """        #autocvat-panel {
            width: 545px;
            max-width: calc(100vw - 32px);"""
)

# 2. Add universal font enforcer and bolder base font weights
old_root_css = """        :root {
            --autocvat-font-pixel: 'Handjet', monospace;
            --autocvat-font-body: 'Manrope', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        }

        #autocvat-widget-root {
            position: fixed;
            top: 70px;
            right: 20px;
            z-index: 2147483647;
            font-family: var(--autocvat-font-body);
            color: #000000;
            user-select: none;
            font-size: 11.5px;
        }"""

new_root_css = """        :root {
            --autocvat-font-pixel: 'Handjet', monospace;
            --autocvat-font-body: 'Manrope', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        }

        /* Đồng bộ hóa 100% font chữ Manrope Bold cho toàn bộ các phần tử */
        #autocvat-widget-root,
        #autocvat-widget-root *,
        #autocvat-preview-modal,
        #autocvat-preview-modal *,
        #autocvat-ab-modal,
        #autocvat-ab-modal *,
        #autocvat-global-popover,
        #autocvat-global-popover * {
            font-family: var(--autocvat-font-body);
            font-weight: 600;
        }

        #autocvat-widget-root {
            position: fixed;
            top: 70px;
            right: 20px;
            z-index: 2147483647;
            color: #000000;
            user-select: none;
            font-size: 11.5px;
        }"""

assert old_root_css in code, "old_root_css not found"
code = code.replace(old_root_css, new_root_css, 1)

# 3. Increase bold weight of Handjet elements
code = code.replace(
    """        .autocvat-title {
            font-family: var(--autocvat-font-pixel);
            font-size: 17px;
            letter-spacing: 0.5px;
            font-weight: 400;
            color: #000000;
            display: flex;
            align-items: center;
            gap: 7px;
        }""",
    """        .autocvat-title {
            font-family: var(--autocvat-font-pixel) !important;
            font-size: 21px;
            letter-spacing: 0.5px;
            font-weight: 800 !important;
            color: #000000;
            display: flex;
            align-items: center;
            gap: 7px;
        }"""
)

code = code.replace(
    """        .autocvat-motto-banner {
            background: #000000;
            color: #fbbf24;
            font-family: var(--autocvat-font-pixel);
            font-size: 14.5px;
            letter-spacing: 0.8px;
            font-weight: 400;
            padding: 4px 10px;
            text-align: center;
            border-bottom: 2px solid #000000;
            user-select: none;
        }""",
    """        .autocvat-motto-banner {
            background: #000000;
            color: #fbbf24;
            font-family: var(--autocvat-font-pixel) !important;
            font-size: 16px;
            letter-spacing: 0.8px;
            font-weight: 800 !important;
            padding: 4px 10px;
            text-align: center;
            border-bottom: 2px solid #000000;
            user-select: none;
        }"""
)

code = code.replace(
    """        .autocvat-modal-title {
            font-family: var(--autocvat-font-pixel);
            font-size: 18px;
            letter-spacing: 0.5px;
            font-weight: 400;
            color: #000000;
            display: flex;
            align-items: center;
            gap: 8px;
        }""",
    """        .autocvat-modal-title {
            font-family: var(--autocvat-font-pixel) !important;
            font-size: 20px;
            letter-spacing: 0.5px;
            font-weight: 800 !important;
            color: #000000;
            display: flex;
            align-items: center;
            gap: 8px;
        }"""
)

# 4. Popover styling: Remove fallback and enforce Handjet w:800 for headers & Manrope w:700 for items
old_popover_css = """        #autocvat-global-popover {
            position: fixed;
            z-index: 2147483647;
            background: #ffffff;
            border: 2.5px solid #000000;
            border-radius: 6px;
            box-shadow: 5px 5px 0px #000000;
            max-height: 290px;
            overflow-y: auto;
            width: 250px;
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif;
            display: none;
        }
        .autocvat-popover-group {
            padding: 5px 10px;
            background: #f1f5f9;
            font-family: var(--autocvat-font-pixel);
            font-size: 14px;
            letter-spacing: 0.8px;
            font-weight: 400;
            color: #0f172a;
            border-top: 1.5px solid #000000;
            border-bottom: 1px solid #cbd5e1;
            text-transform: uppercase;
            white-space: nowrap;
        }
        .autocvat-popover-group:first-child {
            border-top: none;
        }
        .autocvat-popover-item {
            padding: 7px 12px;
            font-family: var(--autocvat-font-body);
            font-size: 11.5px;
            font-weight: 500;
            color: #0f172a;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: space-between;
            transition: background 0.1s ease;
            border-bottom: 1px solid #f8fafc;
            white-space: nowrap;
        }"""

new_popover_css = """        #autocvat-global-popover {
            position: fixed;
            z-index: 2147483647;
            background: #ffffff;
            border: 2.5px solid #000000;
            border-radius: 6px;
            box-shadow: 5px 5px 0px #000000;
            max-height: 290px;
            overflow-y: auto;
            width: 260px;
            font-family: var(--autocvat-font-body) !important;
            display: none;
        }
        .autocvat-popover-group {
            padding: 5px 10px;
            background: #f1f5f9;
            font-family: var(--autocvat-font-pixel) !important;
            font-size: 16px;
            letter-spacing: 0.8px;
            font-weight: 800 !important;
            color: #0f172a;
            border-top: 1.5px solid #000000;
            border-bottom: 1px solid #cbd5e1;
            text-transform: uppercase;
            white-space: nowrap;
        }
        .autocvat-popover-group:first-child {
            border-top: none;
        }
        .autocvat-popover-item {
            padding: 7px 12px;
            font-family: var(--autocvat-font-body) !important;
            font-size: 12px;
            font-weight: 700 !important;
            color: #0f172a;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: space-between;
            transition: background 0.1s ease;
            border-bottom: 1px solid #f8fafc;
            white-space: nowrap;
        }"""

assert old_popover_css in code, "old_popover_css not found"
code = code.replace(old_popover_css, new_popover_css, 1)

# 5. Add .autocvat-id-cell CSS class with Handjet w:800
old_table_td = """        .autocvat-table td {
            padding: 6px 10px;
            border-bottom: 1px solid #e2e8f0;
            color: #000000;
            font-weight: 600;
            vertical-align: middle;
        }"""

new_table_td = """        .autocvat-table td {
            padding: 6px 10px;
            border-bottom: 1px solid #e2e8f0;
            color: #000000;
            font-weight: 600;
            vertical-align: middle;
        }

        .autocvat-id-cell {
            font-family: var(--autocvat-font-pixel) !important;
            font-size: 18px !important;
            font-weight: 800 !important;
            color: #334155 !important;
            letter-spacing: 0.5px !important;
        }"""

assert old_table_td in code, "old_table_td not found"
code = code.replace(old_table_td, new_table_td, 1)

# 6. Bolder tab buttons and table headers
code = code.replace(
    """        .autocvat-tab-btn {
            flex: 1;
            padding: 8px 3px;
            border: none;
            border-right: 1.5px solid #000000;
            background: #e2e8f0;
            color: #000000;
            font-weight: 700;
            cursor: pointer;
            font-size: 11px;
            transition: all 0.1s;
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 4px;
            white-space: nowrap !important;
        }""",
    """        .autocvat-tab-btn {
            flex: 1;
            padding: 8px 3px;
            border: none;
            border-right: 1.5px solid #000000;
            background: #e2e8f0;
            color: #000000;
            font-family: var(--autocvat-font-body) !important;
            font-weight: 800 !important;
            cursor: pointer;
            font-size: 11.5px;
            transition: all 0.1s;
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 4px;
            white-space: nowrap !important;
        }"""
)

code = code.replace(
    """        .autocvat-table th {
            background: #e2e8f0;
            padding: 7px 10px;
            text-align: left;
            border-bottom: 2px solid #000000;
            color: #000000;
            font-weight: 800;
            font-size: 11px;
            position: sticky;
            top: 0;
            z-index: 2;
            white-space: nowrap !important;
        }""",
    """        .autocvat-table th {
            background: #e2e8f0;
            padding: 7px 10px;
            text-align: left;
            border-bottom: 2px solid #000000;
            color: #000000;
            font-family: var(--autocvat-font-body) !important;
            font-weight: 800 !important;
            font-size: 11.5px;
            position: sticky;
            top: 0;
            z-index: 2;
            white-space: nowrap !important;
        }"""
)

# 7. Update renderLabelsTable() to apply .autocvat-id-cell to ID column
old_id_td = """                <td style="font-weight: 800; font-size: 10.5px; color: #64748b; text-align: center; width: 50px; white-space: nowrap;">
                    #${l.id}
                </td>"""

new_id_td = """                <td class="autocvat-id-cell" style="text-align: center; width: 50px; white-space: nowrap;">
                    #${l.id}
                </td>"""

assert old_id_td in code, "old_id_td not found"
code = code.replace(old_id_td, new_id_td, 1)

with open('web_client/devtools_snippet.js', 'w', encoding='utf-8') as f:
    f.write(code)

print('Updated devtools_snippet.js with v2.8.5 bold fonts and universal font enforcer!')
