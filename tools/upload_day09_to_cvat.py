#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Script upload dữ liệu thô cần thiết của Lab Day 09 lên CVAT Local.
Tuân thủ tuyệt đối: KHÔNG động vào data/gold_val (để không lộ đáp án đề bài).
Chỉ tải ảnh thô và nhãn thô từ data/raw để phục vụ kiểm thử AutoQC.
"""

import os
import sys
import json
import time
import requests
from PIL import Image

CVAT_BASE = "http://localhost:8080"
TOKEN = "079bc5bacb31db877c2a1882baa4de81c81db885"
HEADERS = {"Authorization": f"Token {TOKEN}"}

LAB_DIR = r"C:\Users\basduy05\Downloads\VINAI\lab\lab-day9\K5-L23-2A202603192-NguyenBaDuy-Day09-AutoQC-Pipeline-Lab"
RAW_IMG_DIR = os.path.join(LAB_DIR, "data", "raw", "images")
RAW_LBL_DIR = os.path.join(LAB_DIR, "data", "raw", "labels")
LABELS_JSON_PATH = os.path.join(LAB_DIR, "cvat", "labels.json")

CLASS_MAP = {
    0: "car",
    1: "person",
    2: "truck",
    3: "bus"
}

def main():
    print("=" * 65)
    print("   NẠP DỮ LIỆU LAB DAY 09 LÊN CVAT LOCAL (CHỈ DỮ LIỆU THÔ RAW)")
    print("=" * 65)

    if not os.path.exists(LABELS_JSON_PATH):
        print(f"[!] Không tìm thấy file {LABELS_JSON_PATH}")
        sys.exit(1)

    with open(LABELS_JSON_PATH, "r", encoding="utf-8") as f:
        labels_spec = json.load(f)

    # 1. Tạo Project trên CVAT Local
    project_name = "Day09-AutoQC-2A202603192"
    print(f"\n[1/5] Kiểm tra / Tạo Project: {project_name}...")
    
    resp = requests.get(f"{CVAT_BASE}/api/projects?search={project_name}", headers=HEADERS)
    resp.raise_for_status()
    res_data = resp.json()
    
    project_id = None
    if res_data.get("count", 0) > 0:
        project_id = res_data["results"][0]["id"]
        print(f"    -> Project đã tồn tại (ID: {project_id}).")
    else:
        create_payload = {
            "name": project_name,
            "labels": labels_spec
        }
        p_resp = requests.post(f"{CVAT_BASE}/api/projects", json=create_payload, headers=HEADERS)
        p_resp.raise_for_status()
        project_id = p_resp.json()["id"]
        print(f"    -> Đã tạo mới Project thành công (ID: {project_id}).")

    # Lấy danh sách label IDs trong project để map khi nạp annotations
    labels_resp = requests.get(f"{CVAT_BASE}/api/labels?project_id={project_id}", headers=HEADERS).json()
    label_id_map = {}
    attr_id_map = {}
    for lbl in labels_resp.get("results", []):
        lbl_name = lbl["name"]
        label_id_map[lbl_name] = lbl["id"]
        for attr in lbl.get("attributes", []):
            if attr["name"] == "can_review":
                attr_id_map[lbl_name] = attr["id"]

    print(f"    -> Nhãn đã nạp: {label_id_map}")

    # 2. Chọn tập 25 ảnh thô tiêu biểu từ data/raw/images
    print("\n[2/5] Lọc tập 25 ảnh thô từ data/raw/images...")
    review_queue_path = os.path.join(LAB_DIR, "submission", "reports", "05_review_queue.csv")
    selected_img_stems = []
    if os.path.exists(review_queue_path):
        import csv
        with open(review_queue_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                stem = row["image"]
                if os.path.exists(os.path.join(RAW_IMG_DIR, f"{stem}.jpg")):
                    if stem not in selected_img_stems:
                        selected_img_stems.append(stem)
                if len(selected_img_stems) >= 20:
                    break

    for f in sorted(os.listdir(RAW_IMG_DIR)):
        if f.endswith(".jpg"):
            stem = f[:-4]
            if stem not in selected_img_stems:
                selected_img_stems.append(stem)
        if len(selected_img_stems) >= 25:
            break

    print(f"    -> Đã chọn {len(selected_img_stems)} ảnh: {', '.join(selected_img_stems[:8])}...")

    # 3. Tạo Task trên CVAT
    task_name = "Day09_AutoQC_Raw_Evaluation"
    print(f"\n[3/5] Tạo Task: {task_name}...")
    
    t_search = requests.get(f"{CVAT_BASE}/api/tasks?search={task_name}&project_id={project_id}", headers=HEADERS).json()
    task_id = None
    if t_search.get("count", 0) > 0:
        task_id = t_search["results"][0]["id"]
        print(f"    -> Task đã tồn tại (ID: {task_id}).")
    else:
        task_payload = {
            "name": task_name,
            "project_id": project_id
        }
        t_resp = requests.post(f"{CVAT_BASE}/api/tasks", json=task_payload, headers=HEADERS)
        t_resp.raise_for_status()
        task_id = t_resp.json()["id"]
        print(f"    -> Đã tạo Task (ID: {task_id}). Đang upload ảnh...")

        # Upload files với format client_files[i]
        files_dict = {}
        file_handles = []
        for idx, stem in enumerate(selected_img_stems):
            p = os.path.join(RAW_IMG_DIR, f"{stem}.jpg")
            h = open(p, "rb")
            file_handles.append(h)
            files_dict[f"client_files[{idx}]"] = (f"{stem}.jpg", h, "image/jpeg")

        data_payload = {
            "image_quality": 80,
            "chunk_size": 10
        }
        upload_resp = requests.post(f"{CVAT_BASE}/api/tasks/{task_id}/data/", data=data_payload, files=files_dict, headers=HEADERS)
        for h in file_handles:
            h.close()
        upload_resp.raise_for_status()
        print("    -> Đã gửi dữ liệu ảnh lên server. Đang đợi CVAT phân mảnh...")

        # Chờ task xử lý xong dữ liệu
        for i in range(40):
            time.sleep(1.5)
            status_resp = requests.get(f"{CVAT_BASE}/api/tasks/{task_id}/status", headers=HEADERS).json()
            st = status_resp.get("state", "")
            if st == "Finished":
                print("    -> CVAT đã hoàn tất phân mảnh dữ liệu!")
                break
            elif st == "Failed":
                print(f"[!] CVAT xử lý ảnh thất bại: {status_resp.get('message')}")
                sys.exit(1)

    # 4. Lấy Job ID và nạp nhãn thô vào Task
    print("\n[4/5] Lấy thông tin Job và nạp nhãn thô gốc...")
    jobs_resp = requests.get(f"{CVAT_BASE}/api/jobs?task_id={task_id}", headers=HEADERS).json()
    if not jobs_resp.get("results"):
        print("[!] Không tìm thấy job trong task!")
        sys.exit(1)

    job_id = jobs_resp["results"][0]["id"]
    job_url = f"{CVAT_BASE}/tasks/{task_id}/jobs/{job_id}"
    print(f"    -> Job ID: {job_id}")
    print(f"    -> Đường dẫn Job: {job_url}")

    # Chuyển đổi nhãn từ txt sang format annotations của CVAT
    shapes = []
    for frame_idx, stem in enumerate(selected_img_stems):
        img_p = os.path.join(RAW_IMG_DIR, f"{stem}.jpg")
        lbl_p = os.path.join(RAW_LBL_DIR, f"{stem}.txt")

        if not os.path.exists(img_p) or not os.path.exists(lbl_p):
            continue

        with Image.open(img_p) as im:
            w, h = im.size

        with open(lbl_p, "r", encoding="utf-8") as lf:
            lines = [l.strip() for l in lf.readlines() if l.strip()]

        for line in lines:
            parts = line.split()
            if len(parts) != 5:
                continue
            cls_id = int(parts[0])
            xc, yc, bw, bh = float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4])

            cls_name = CLASS_MAP.get(cls_id, "car")
            if cls_name not in label_id_map:
                continue

            lbl_id = label_id_map[cls_name]
            attr_id = attr_id_map.get(cls_name)

            xtl = round((xc - bw / 2.0) * w, 2)
            ytl = round((yc - bh / 2.0) * h, 2)
            xbr = round((xc + bw / 2.0) * w, 2)
            ybr = round((yc + bh / 2.0) * h, 2)

            attributes = []
            if attr_id:
                attributes.append({
                    "spec_id": attr_id,
                    "value": "false"
                })

            shapes.append({
                "type": "rectangle",
                "frame": frame_idx,
                "label_id": lbl_id,
                "points": [xtl, ytl, xbr, ybr],
                "occluded": False,
                "attributes": attributes
            })

    print(f"    -> Chuẩn bị nạp {len(shapes)} shapes thô vào Job {job_id}...")
    anno_payload = {
        "shapes": shapes,
        "tracks": [],
        "tags": []
    }
    anno_resp = requests.patch(f"{CVAT_BASE}/api/jobs/{job_id}/annotations?action=create", json=anno_payload, headers=HEADERS)
    if anno_resp.status_code in [200, 201]:
        print(f"    -> Đã nạp thành công {len(shapes)} đối tượng nhãn thô vào Job {job_id}!")
    else:
        print(f"    -> Phản hồi: {anno_resp.status_code} ({anno_resp.text[:120]})")

    # 5. Đóng gói tệp zip YOLO 1.1 dự phòng
    print("\n[5/5] Đóng gói bộ zip YOLO 1.1 kiểm thử độc lập...")
    import zipfile
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    zip_out = os.path.join(base_dir, "Day09_Raw_Test_YOLO11.zip")
    with zipfile.ZipFile(zip_out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("obj.names", "\n".join(["car", "person", "truck", "bus"]) + "\n")
        obj_data = "classes = 4\ntrain = data/train.txt\nnames = data/obj.names\nbackup = backup/\n"
        zf.writestr("obj.data", obj_data)
        train_lines = [f"data/obj_train_data/{stem}.jpg" for stem in selected_img_stems]
        zf.writestr("train.txt", "\n".join(train_lines) + "\n")
        for stem in selected_img_stems:
            img_p = os.path.join(RAW_IMG_DIR, f"{stem}.jpg")
            lbl_p = os.path.join(RAW_LBL_DIR, f"{stem}.txt")
            if os.path.exists(img_p):
                zf.write(img_p, f"obj_train_data/{stem}.jpg")
            if os.path.exists(lbl_p):
                zf.write(lbl_p, f"obj_train_data/{stem}.txt")

    print(f"    -> Đã tạo file zip kiểm thử: {zip_out}")
    print(f"       Dung lượng: {round(os.path.getsize(zip_out) / 1024, 1)} KB")

    print("\n" + "=" * 65)
    print("   HOÀN TẤT NẠP DỮ LIỆU LAB DAY 09 LÊN CVAT LOCAL!")
    print(f"   -> Link mở trực tiếp: {job_url}")
    print("=" * 65)

if __name__ == "__main__":
    main()
