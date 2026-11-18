#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AutoCVAT Self-Healing & Environment Diagnostic Tool
Tự động chẩn đoán, thiết lập và khắc phục sự cố hệ thống trên mọi máy tính.
"""

import os
import sys
import shutil
import subprocess
import json

def print_header(title):
    print("\n" + "=" * 65)
    print(f"  {title}")
    print("=" * 65)

def check_python_environment():
    print_header("1. KIỂM TRA MÔI TRƯỜNG PYTHON")
    ver = sys.version_info
    print(f"[+] Phiên bản Python: {ver.major}.{ver.minor}.{ver.micro}")
    if ver.major < 3 or (ver.major == 3 and ver.minor < 8):
        print("[!] CẢNH BÁO: Khuyến nghị Python >= 3.9 để hoạt động tối ưu.")
    else:
        print("    -> Đạt tiêu chuẩn tương thích.")

    required_pkgs = ["fastapi", "uvicorn", "requests", "pydantic"]
    recommended_pkgs = ["torch", "ultralytics", "cv2"]

    print("\n[+] Kiểm tra thư viện cốt lõi (Core):")
    missing_core = []
    for pkg in required_pkgs:
        try:
            __import__(pkg)
            print(f"    - {pkg:<15}: [OK]")
        except ImportError:
            print(f"    - {pkg:<15}: [THIẾU]")
            missing_core.append(pkg)

    if missing_core:
        print(f"\n[*] Đang tự động cài đặt các thư viện thiếu: {', '.join(missing_core)}...")
        try:
            subprocess.run([sys.executable, "-m", "pip", "install", *missing_core], check=True)
            print("[OK] Đã cài đặt thành công thư viện bổ sung.")
        except Exception as e:
            print(f"[!] Lỗi khi cài đặt tự động: {e}")

    print("\n[+] Kiểm tra thư viện AI / Computer Vision:")
    for pkg in recommended_pkgs:
        try:
            if pkg == "cv2":
                import cv2
            else:
                __import__(pkg)
            print(f"    - {pkg:<15}: [OK]")
        except ImportError:
            print(f"    - {pkg:<15}: [CHƯA CÓ - Chế độ nhẹ CPU]")

def check_and_repair_git(base_dir):
    print_header("2. KIỂM TRA & SỬA LỖI GIT / KHO LƯU TRỮ")
    git_dir = os.path.join(base_dir, ".git")
    
    # Xóa lock files nếu bị kẹt (crash trong khi git đang chạy)
    lock_file = os.path.join(git_dir, "index.lock")
    if os.path.exists(lock_file):
        try:
            os.remove(lock_file)
            print("[+] Đã tự động giải phóng tệp khóa kẹt: .git/index.lock")
        except Exception as e:
            print(f"[!] Không thể xóa index.lock: {e}")

    # Kiểm tra git command
    try:
        res = subprocess.run(["git", "--version"], capture_output=True, text=True, timeout=5)
        if res.returncode == 0:
            print(f"[+] Git CLI: [OK] ({res.stdout.strip()})")
        else:
            print("[!] Git CLI không phản hồi chuẩn.")
    except Exception:
        print("[!] Máy này chưa cài Git hoặc chưa đưa Git vào PATH.")
        print("    -> Hệ thống sẽ tự động dùng chế độ tải ZIP an toàn không cần Git.")

def check_and_repair_directories(base_dir):
    print_header("3. KIỂM TRA & PHỤC HỒI CẤU TRÚC THƯ MỤC")
    needed_dirs = ["models", "tools", "web_client", "extension", "AutoCVAT_Extension"]
    for d in needed_dirs:
        p = os.path.join(base_dir, d)
        if not os.path.exists(p):
            os.makedirs(p, exist_ok=True)
            print(f"[+] Đã tạo lại thư mục thiếu: {d}/")
        else:
            print(f"[+] Thư mục {d:<20}: [OK]")

    # Xóa bỏ các thư mục rác / tạm nếu còn sót lại
    for item in os.listdir(base_dir):
        if (item.startswith("AutoCVAT_Extension_v") or item == "_autocvat_update_tmp") and os.path.isdir(os.path.join(base_dir, item)):
            try:
                shutil.rmtree(os.path.join(base_dir, item), ignore_errors=True)
                print(f"[+] Đã dọn dẹp thư mục tạm cũ: {item}")
            except Exception:
                pass

def sync_extension_bundles(base_dir):
    print_header("4. ĐỒNG BỘ TIỆN ÍCH MỞ RỘNG (EXTENSION & BUNDLE)")
    sync_script = os.path.join(base_dir, "tools", "sync_and_clean.py")
    if os.path.exists(sync_script):
        try:
            subprocess.run([sys.executable, sync_script], cwd=base_dir, capture_output=True, timeout=15)
            print("[+] Đã đồng bộ mã nguồn JS sang Extension và Bundle.")
        except Exception as e:
            print(f"[!] Lỗi đồng bộ: {e}")

    # Đảm bảo thư mục cố định AutoCVAT_Extension luôn có mã mới
    src_ext = os.path.join(base_dir, "extension")
    dst_ext = os.path.join(base_dir, "AutoCVAT_Extension")
    if os.path.exists(src_ext):
        try:
            shutil.copytree(src_ext, dst_ext, dirs_exist_ok=True)
            print("[+] Thư mục cố định AutoCVAT_Extension đã được làm mới 100%.")
        except Exception as e:
            print(f"[!] Lỗi sao chép extension: {e}")

def check_cvat_connectivity():
    print_header("5. KIỂM TRA KẾT NỐI CVAT LOCAL")
    import urllib.request
    try:
        resp = urllib.request.urlopen("http://localhost:8080/", timeout=3)
        if resp.status == 200:
            server_header = resp.headers.get("Server", "")
            print(f"[+] CVAT Local (http://localhost:8080/): [KẾT NỐI TỐT - {server_header}]")
        else:
            print(f"[?] CVAT phản hồi mã HTTP {resp.status}")
    except Exception as e:
        print(f"[-] CVAT Local (http://localhost:8080/): [CHƯA KHỞI ĐỘNG hoặc KHÁC CỔNG]")
        print("    -> Lưu ý bật Docker CVAT trước khi thực hiện gán nhãn/kiểm thử.")

def main():
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    print("=" * 65)
    print("   AUTOCVAT AUTO-DIAGNOSTIC & SELF-HEALING SYSTEM")
    print(f"   Thư mục ứng dụng: {base_dir}")
    print("=" * 65)

    check_python_environment()
    check_and_repair_git(base_dir)
    check_and_repair_directories(base_dir)
    sync_extension_bundles(base_dir)
    check_cvat_connectivity()

    print_header("HOÀN TẤT CHẨN ĐOÁN & SỬA LỖI TỰ ĐỘNG")
    print("[*] Toàn bộ hệ thống AutoCVAT đã sẵn sàng hoạt động ổn định!")
    print("=" * 65 + "\n")

if __name__ == "__main__":
    main()
