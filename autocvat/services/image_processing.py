"""services.image_processing: legacy-compatible services with explicit shared runtime injection.

No exec or copied module globals: bind(runtime) returns the same public callables.
Cross-service calls resolve through runtime so existing server monkeypatches remain valid.
"""

def bind(_autocvat):

    def decode_image_bytes(image_bytes: bytes) -> _autocvat.np.ndarray:
        nparr = _autocvat.np.frombuffer(image_bytes, _autocvat.np.uint8)
        img = _autocvat.cv2.imdecode(nparr, _autocvat.cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("Failed to decode image buffer with OpenCV.")
        return img


    def decode_base64_image(base64_str: str) -> _autocvat.np.ndarray:
        if "," in base64_str:
            base64_str = base64_str.split(",")[1]
        image_bytes = _autocvat.base64.b64decode(base64_str)
        return _autocvat.decode_image_bytes(image_bytes)


    def merge_adjacent_truck_parts(detections: _autocvat.List[_autocvat.Dict[str, _autocvat.Any]]) -> _autocvat.List[_autocvat.Dict[str, _autocvat.Any]]:
        """
        Hợp nhất 2 box kề nhau tạo nên 1 xe tải hoàn chỉnh (đầu cabin + rơ-moóc thùng hàng).
        Khắc phục triệt để lỗi đầu kéo và thùng hàng bị tách thành 2 box riêng lẻ.
        """
        if len(detections) < 2:
            return detections

        merged = []
        used = set()
        n = len(detections)

        for i in range(n):
            if i in used:
                continue
            d1 = detections[i]
            b1 = d1["box"]
            c1 = (d1.get("detected_name") or d1.get("label_name") or "").lower()
            is_v1 = any(k in c1 for k in ["truck", "tai", "car", "van"])

            merged_partner = None
            for j in range(i + 1, n):
                if j in used:
                    continue
                d2 = detections[j]
                b2 = d2["box"]
                c2 = (d2.get("detected_name") or d2.get("label_name") or "").lower()
                is_v2 = any(k in c2 for k in ["truck", "tai", "car", "van"])

                # Phải có ít nhất 1 trong 2 box có chữ truck/tải
                if not ("truck" in c1 or "truck" in c2 or "tai" in c1 or "tai" in c2):
                    continue
                if not (is_v1 and is_v2):
                    continue

                h1 = b1[3] - b1[1]
                h2 = b2[3] - b2[1]
                min_h = min(h1, h2)
                max_h = max(h1, h2)

                if max_h > 2.5 * min_h or min_h <= 0:
                    continue

                # Độ trùng lặp trục dọc (vertical overlap) >= 55%
                v_overlap = max(0.0, min(b1[3], b2[3]) - max(b1[1], b2[1]))
                if (v_overlap / min_h) < 0.55:
                    continue

                # Khoảng cách trục ngang: 2 box kề nhau hoặc hơi chồng nhẹ
                left_box, right_box = (b1, b2) if b1[0] <= b2[0] else (b2, b1)
                h_gap = right_box[0] - left_box[2]

                if -40.0 <= h_gap <= 35.0:
                    merged_partner = j
                    break

            if merged_partner is not None:
                d2 = detections[merged_partner]
                b2 = d2["box"]
                used.add(i)
                used.add(merged_partner)

                new_box = [
                    round(min(b1[0], b2[0]), 1),
                    round(min(b1[1], b2[1]), 1),
                    round(max(b1[2], b2[2]), 1),
                    round(max(b1[3], b2[3]), 1)
                ]

                chosen_d = d1 if ("truck" in c1 or "tai" in c1) else d2
                merged_item = dict(chosen_d)
                merged_item["box"] = new_box
                merged_item["conf"] = max(d1.get("conf", 0.5), d2.get("conf", 0.5))
                merged_item["detected_name"] = "truck"
                merged.append(merged_item)
            else:
                merged.append(d1)
                used.add(i)

        return merged


    def suppress_contained_and_duplicate_vehicles(
        raw_detections: _autocvat.List[_autocvat.Dict[str, _autocvat.Any]],
        iou_thresh: float = 0.50,
        contain_thresh: float = 0.40
    ) -> _autocvat.List[_autocvat.Dict[str, _autocvat.Any]]:
        """
        Khử triệt để lỗi '1 xe tải thành 3 box' (cabin, rơ-mooc, xe nguyên chiếc) và
        sự chồng lấn giữa các lớp xe (car/truck/van).
        """
        if not raw_detections:
            return []

        # Bước 1: Hợp nhất cabin + thùng hàng kề nhau nếu có
        staged_detections = _autocvat.merge_adjacent_truck_parts(raw_detections)

        vehicle_classes = {"car", "truck", "bus", "van", "oto", "automobile", "tai"}
        suppressed = set()
        n = len(staged_detections)

        for i in range(n):
            if i in suppressed:
                continue
            d1 = staged_detections[i]
            b1 = d1["box"]
            c1 = (d1.get("detected_name") or d1.get("label_name") or "").lower()
            area1 = (b1[2] - b1[0]) * (b1[3] - b1[1])
            if area1 <= 0:
                suppressed.add(i)
                continue

            for j in range(n):
                if i == j or j in suppressed:
                    continue
                d2 = staged_detections[j]
                b2 = d2["box"]
                c2 = (d2.get("detected_name") or d2.get("label_name") or "").lower()
                area2 = (b2[2] - b2[0]) * (b2[3] - b2[1])
                if area2 <= 0:
                    suppressed.add(j)
                    continue

                # Tính giao điểm
                ix1, iy1 = max(b1[0], b2[0]), max(b1[1], b2[1])
                ix2, iy2 = min(b1[2], b2[2]), min(b1[3], b2[3])
                inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
                if inter <= 0:
                    continue

                iou = inter / (area1 + area2 - inter)
                contain1_in_2 = inter / area1
                contain2_in_1 = inter / area2

                is_v1 = any(k in c1 for k in vehicle_classes)
                is_v2 = any(k in c2 for k in vehicle_classes)

                # Trường hợp 1: Cả hai đều thuộc nhóm xe (car, truck, bus, van)
                if is_v1 and is_v2:
                    # Nếu d2 lồng bên trong d1 (> 40% diện tích d2 nằm trong d1) và d1 lớn hơn -> d2 là bộ phận (cabin/thùng)
                    if contain2_in_1 >= contain_thresh and area1 > area2:
                        suppressed.add(j)
                        # Nếu d1 là car mà d2 là truck -> nâng cấp d1 lên truck
                        if "truck" in c2 and "car" in c1:
                            d1["detected_name"] = "truck"
                            d1["label_name"] = d2.get("label_name") or "truck"
                            d1["cvat_label_id"] = d2.get("cvat_label_id", d1.get("cvat_label_id"))
                    elif contain1_in_2 >= contain_thresh and area2 > area1:
                        suppressed.add(i)
                        if "truck" in c1 and "car" in c2:
                            d2["detected_name"] = "truck"
                            d2["label_name"] = d1.get("label_name") or "truck"
                            d2["cvat_label_id"] = d1.get("cvat_label_id", d2.get("cvat_label_id"))
                        break
                    # Cùng class và IoU cao -> giữ box có độ tin cậy cao hơn
                    elif c1 == c2 and iou >= iou_thresh:
                        if d1["conf"] >= d2["conf"]:
                            suppressed.add(j)
                        else:
                            suppressed.add(i)
                            break
                    # Khác class (ví dụ car vs truck trên cùng vị trí) -> ưu tiên TRUCK trên giao lộ
                    elif ("truck" in c1 or "tai" in c1) and "car" in c2 and (iou >= 0.25 or contain2_in_1 >= 0.35):
                        suppressed.add(j)
                    elif ("truck" in c2 or "tai" in c2) and "car" in c1 and (iou >= 0.25 or contain1_in_2 >= 0.35):
                        suppressed.add(i)
                        break
                    elif ("bus" in c1) and "car" in c2 and (iou >= 0.25 or contain2_in_1 >= 0.35):
                        suppressed.add(j)
                    elif ("bus" in c2) and "car" in c1 and (iou >= 0.25 or contain1_in_2 >= 0.35):
                        suppressed.add(i)
                        break
                # Trường hợp 2: Cùng class chung
                elif c1 == c2 and iou >= iou_thresh:
                    if d1["conf"] >= d2["conf"]:
                        suppressed.add(j)
                    else:
                        suppressed.add(i)
                        break

        return [staged_detections[i] for i in range(n) if i not in suppressed]


    def calculate_attributes(
        raw_detections: _autocvat.List[_autocvat.Dict[str, _autocvat.Any]],
        img_w: int,
        img_h: int,
        border_margin: float = 14.0,
        occ_t1: float = 0.05,
        occ_t2: float = 0.35
    ) -> _autocvat.List[_autocvat.Dict[str, _autocvat.Any]]:
        """
        Tính toán tự động và chuẩn xác các thuộc tính CVAT theo hình học phối cảnh:
        - truncated: 'yes' nếu chạm viền ảnh hoặc bị cắt cụt ở biên ảnh, 'no' nếu nằm trọn trong ảnh
        - occluded_level: '0' (không bị che), '1' (che nhẹ), '2' (che nặng) theo nguyên lý:
          Vật thể ở TIỀN CẢNH (tiếp xúc mặt đường y2 thấp hơn / lớn hơn) che vật thể ở HẬU CẢNH.
          Vật ở phía sau KHÔNG THỂ che vật ở phía trước.
        - occluded: boolean (True/False)
        - can_review: 'true' nếu độ tin cậy thấp hoặc nghi ngờ
        """
        n = len(raw_detections)
        adaptive_margin = max(border_margin, min(img_w, img_h) * 0.018)

        for i in range(n):
            d = raw_detections[i]
            b = d["box"]
            x1, y1, x2, y2 = b
            box_w = x2 - x1
            box_h = y2 - y1
            cname = (d.get("detected_name") or d.get("label_name") or "").lower()

            # 1. Truncated check (Chạm viền ảnh hoặc bị cắt cụt hình học ở mép ảnh)
            is_touching_edge = (
                x1 <= adaptive_margin or
                y1 <= (adaptive_margin * 0.8) or
                x2 >= (img_w - adaptive_margin) or
                y2 >= (img_h - adaptive_margin)
            )

            # Kiểm tra cắt cụt hình học (Aspect Ratio Cutoff) cho phương tiện ở sát mép
            is_geometric_cutoff = False
            if any(k in cname for k in ["car", "truck", "bus", "van", "oto", "tai"]):
                # Ô tô / xe tải thông thường có chiều rộng xấp xỉ hoặc lớn hơn chiều cao khi nhìn từ sau/trước
                # Nếu sát mép trái/phải (<= 28px) mà chiều rộng chỉ bằng < 65% chiều cao -> rõ ràng bị cắt mất nửa thân
                if (x1 <= 28.0 or x2 >= (img_w - 28.0)) and (box_w < 0.65 * box_h):
                    is_geometric_cutoff = True
                # Nếu chạm đáy ảnh sát camera (<= 25px) -> bánh xe bị cắt khỏi khung hình
                elif y2 >= (img_h - 25.0):
                    is_geometric_cutoff = True

            is_trunc = is_touching_edge or is_geometric_cutoff
            d["truncated"] = "yes" if is_trunc else "no"

            # 2. Occlusion check theo Hình Học Phối Cảnh (Perspective Depth Occlusion)
            area = box_w * box_h
            total_overlap = 0.0

            for j in range(n):
                if i == j:
                    continue
                b2 = raw_detections[j]["box"]
                y2_j = b2[3]
                y2_i = y2

                # NGUYÊN LÝ PHỐI CẢNH QUAN TRỌNG:
                # Trong ảnh giao thông, vật j chỉ có thể che vật i nếu vật j ở GẦN CAMERA HƠN (hoặc ngang hàng)
                # Tức là toạ độ chân tiếp đất y2 của j phải lớn hơn y2 của i (hoặc xấp xỉ trong khoảng 5px).
                # Nếu y2 của j nhỏ hơn y2 của i đáng kể -> vật j ở PHÍA SAU vật i, KHÔNG THỂ CHE vật i!
                if y2_j < (y2_i - 5.0):
                    continue

                ix1, iy1 = max(x1, b2[0]), max(y1, b2[1])
                ix2, iy2 = min(x2, b2[2]), min(y2, b2[3])
                inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
                total_overlap += inter

            # Tỉ lệ che phủ đối với diện tích của chính vật thể i
            ratio = min(1.0, total_overlap / area) if area > 0 else 0.0
            d["overlap_ratio"] = round(ratio, 3)

            if ratio < occ_t1:
                d["occluded_level"] = "0"
                d["occluded"] = False
            elif ratio <= occ_t2:
                d["occluded_level"] = "1"
                d["occluded"] = True
            else:
                d["occluded_level"] = "2"
                d["occluded"] = True

            # 3. Review flag (đánh dấu cần kiểm duyệt nếu độ tin cậy thấp hoặc bị che nặng sát viền)
            conf = d.get("conf", 1.0)
            d["can_review"] = "true" if (conf < 0.38 or (is_trunc and d["occluded_level"] == "2")) else "false"

        return raw_detections


    return {
        "decode_image_bytes": decode_image_bytes,
        "decode_base64_image": decode_base64_image,
        "merge_adjacent_truck_parts": merge_adjacent_truck_parts,
        "suppress_contained_and_duplicate_vehicles": suppress_contained_and_duplicate_vehicles,
        "calculate_attributes": calculate_attributes,
    }
