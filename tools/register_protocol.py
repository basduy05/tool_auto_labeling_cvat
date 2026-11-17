import os
import sys
import winreg

def register():
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    bat_path = os.path.join(base_dir, 'Start_AutoCVAT_Server.bat')
    
    if not os.path.exists(bat_path):
        print(f"[ERROR] Không tìm thấy file: {bat_path}")
        return False

    key_path = r'Software\Classes\autocvat'
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            winreg.SetValue(key, '', winreg.REG_SZ, 'URL:AutoCVAT Server Protocol')
            winreg.SetValueEx(key, 'URL Protocol', 0, winreg.REG_SZ, '')

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path + r'\shell\open\command') as cmd_key:
            winreg.SetValue(cmd_key, '', winreg.REG_SZ, f'"{bat_path}" "%1"')

        print("[SUCCESS] Đã đăng ký thành công giao thức 'autocvat://' vào Windows!")
        print(f"  Trỏ tới: {bat_path}")
        return True
    except Exception as e:
        print(f"[ERROR] Lỗi khi ghi Registry: {e}")
        return False

if __name__ == '__main__':
    register()
