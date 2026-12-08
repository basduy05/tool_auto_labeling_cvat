import os
import sys
import winreg

def register():
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    vbs_path = os.path.join(base_dir, 'tools', 'windows', 'Start_AutoCVAT_Silent.vbs')
    bat_path = os.path.join(base_dir, 'Start_AutoCVAT_Server.bat')
    
    # Ưu tiên khởi chạy ngầm không cửa sổ đen qua VBScript nếu có
    if os.path.exists(vbs_path):
        target_cmd = f'wscript.exe "{vbs_path}" "%1"'
    elif os.path.exists(bat_path):
        target_cmd = f'"{bat_path}" "%1"'
    else:
        print(f"[ERROR] Không tìm thấy file launcher trong {base_dir}")
        return False

    key_path = r'Software\Classes\autocvat'
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            winreg.SetValue(key, '', winreg.REG_SZ, 'URL:AutoCVAT Server Protocol')
            winreg.SetValueEx(key, 'URL Protocol', 0, winreg.REG_SZ, '')

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path + r'\shell\open\command') as cmd_key:
            winreg.SetValue(cmd_key, '', winreg.REG_SZ, target_cmd)

        print("[SUCCESS] Đã đăng ký thành công giao thức 'autocvat://' vào Windows!")
        print(f"  Trỏ tới: {target_cmd}")
        return True
    except Exception as e:
        print(f"[ERROR] Lỗi khi ghi Registry: {e}")
        return False

if __name__ == '__main__':
    register()
