# -*- coding: utf-8 -*-
"""
ODCS v3.2 DATA CONTRACT & PANDERA SCHEMA ENGINE
Module chuyên trách quản trị chất lượng dữ liệu theo chuẩn Open Data Contract Standard v3.2.0
và kiểm định ràng buộc cấu trúc (Schema & Rules) bằng Pandera.

Author: Team A-005 (Nguyen Ba Duy)
Version: 2.13.0
VinUniversity AI20K - Module 04
"""

import os
import yaml
import json
from typing import Dict, Any, List, Optional, Tuple
import pandas as pd

# Thử import Pandera; nếu có thì dùng full declarative schema, nếu không dùng fallback validator
try:
    try:
        import pandera.pandas as pa
        from pandera.pandas import Column, Check, DataFrameSchema
    except ImportError:
        import pandera as pa
        from pandera import Column, Check, DataFrameSchema
    HAS_PANDERA = True
except ImportError:
    HAS_PANDERA = False


DEFAULT_CONTRACT_DAY10 = """
version: "3.2.0"
info:
  title: "VinAI AI20K Day 10 - Standard Quality Contract"
  version: "1.0.0"
  description: "Hợp đồng dữ liệu chuẩn công nghiệp ràng buộc giữa Data Ops và AI Training Team"
  owner: "Nguyen Ba Duy (Team A-005)"
  environment: "Production / Lab Day 10"

dataset:
  name: "universal_annotation_dataset"
  format: "cvat_shapes"

schema:
  classes:
    - name: "face"
      type: "rectangle"
      required: false
      constraints:
        min_width: 15
        min_height: 15
        max_aspect_ratio: 3.5
    - name: "person"
      type: "rectangle"
      required: false
      constraints:
        min_width: 20
        min_height: 30
    - name: "phone"
      type: "rectangle"
      required: false
    - name: "seatbelt"
      type: "polygon"
      required: false

quality_sla:
  max_error_rate_pct: 5.0          # Lỗi hình học tối đa cho phép 5%
  max_warning_rate_pct: 10.0       # Tỷ lệ warning (Hold threshold) tối đa 10%
  allow_out_of_bounds: false       # Cấm box tràn viền canvas
  allow_duplicate_points: false    # Cấm điểm skeleton trùng nhau (tránh CVAT 400)
  min_mean_iou: 0.70               # IoU tối thiểu đối với Golden Dataset (70%)
  min_map50_pct: 70.0              # mAP@50 tối thiểu (70%)
  min_f1_pct: 70.0                 # F1-score tối thiểu (70%)

quality_gate_policy:
  on_violation: "HOLD"             # Tự động chuyển sang HOLD nếu vi phạm SLA
  auto_heal_eligible: true         # Cho phép AutoCVAT tự chữa lành an toàn
"""

DEFAULT_CONTRACT_DMS = """
version: "3.2.0"
info:
  title: "VinAI Driver Monitoring System (DMS) Contract"
  version: "1.2.0"
  description: "Hợp đồng kiểm định độ an toàn và chất lượng nhãn cho hệ thống camera cabin xe thông minh"
  owner: "Nguyen Ba Duy (Team A-005)"
  environment: "Automotive Safety (ASIL-B)"

dataset:
  name: "dms_driver_cabin_dataset"
  format: "cvat_shapes"

schema:
  classes:
    - name: "face"
      type: "rectangle"
      required: true
      constraints:
        min_width: 20
        min_height: 20
        max_aspect_ratio: 2.8
    - name: "phone"
      type: "rectangle"
      required: false
      constraints:
        min_width: 12
        min_height: 12
    - name: "seatbelt"
      type: "polygon"
      required: false

quality_sla:
  max_error_rate_pct: 3.0          # Tiêu chuẩn an toàn xe hơi: Lỗi < 3%
  max_warning_rate_pct: 8.0
  allow_out_of_bounds: false
  allow_duplicate_points: false
  min_mean_iou: 0.75               # IoU tối thiểu 75%
  min_map50_pct: 80.0              # mAP@50 tối thiểu 80%
  min_f1_pct: 80.0

quality_gate_policy:
  on_violation: "REWORK"
  auto_heal_eligible: true
"""

DEFAULT_CONTRACT_STRICT = """
version: "3.2.0"
info:
  title: "Mission-Critical Production Contract"
  version: "2.0.0"
  description: "Hợp đồng nghiệm thu dữ liệu nghiêm ngặt trước khi release lên môi trường Production"
  owner: "Nguyen Ba Duy (Team A-005)"
  environment: "Production Release"

dataset:
  name: "production_release_dataset"
  format: "cvat_shapes"

quality_sla:
  max_error_rate_pct: 1.0          # Lỗi tối đa 1.0%
  max_warning_rate_pct: 5.0
  allow_out_of_bounds: false
  allow_duplicate_points: false
  min_mean_iou: 0.85
  min_map50_pct: 85.0
  min_f1_pct: 85.0

quality_gate_policy:
  on_violation: "REWORK"
  auto_heal_eligible: true
"""

DEFAULT_CONTRACT_JOB33_TRAFFIC = """
version: "3.2.0"
info:
  title: "VinAI Day 09 Traffic Surveillance Data Contract (Job 33)"
  version: "1.0.0"
  description: "Hợp đồng kiểm định chất lượng gán nhãn cho tập dữ liệu giám sát giao thông (car, person, truck, bus)"
  owner: "Nguyen Ba Duy (Team A-005)"
  environment: "Production / Lab Day 09"
  dataset_ref: "cvat:tasks/35/jobs/33"

dataset:
  name: "traffic_surveillance_raw_dataset"
  format: "cvat_shapes"
  total_frames: 25
  dynamic_resolution: true

schema:
  classes:
    - name: "car"
      type: "rectangle"
      required: true
      constraints:
        min_width: 15.0
        min_height: 12.0
        min_aspect_ratio: 0.35
        max_aspect_ratio: 4.2
        min_area: 180.0
    - name: "person"
      type: "rectangle"
      required: true
      constraints:
        min_width: 8.0
        min_height: 15.0
        min_aspect_ratio: 0.15
        max_aspect_ratio: 2.5
        min_area: 120.0
    - name: "truck"
      type: "rectangle"
      required: false
      constraints:
        min_width: 20.0
        min_height: 20.0
        min_aspect_ratio: 0.4
        max_aspect_ratio: 3.8
        min_area: 400.0
    - name: "bus"
      type: "rectangle"
      required: false
      constraints:
        min_width: 25.0
        min_height: 20.0
        min_aspect_ratio: 0.5
        max_aspect_ratio: 4.0
        min_area: 500.0

quality_sla:
  max_error_rate_pct: 3.0          # Ngưỡng lỗi hình học tối đa cho phép 3.0%
  max_warning_rate_pct: 10.0       # Tỷ lệ warning (Hold threshold) tối đa 10.0%
  allow_out_of_bounds: false       # Nghiêm cấm box vượt quá biên canvas của từng frame
  allow_degenerate_boxes: false    # Nghiêm cấm box diện tích = 0 hoặc w=0, h=0
  allow_inverted_coords: false     # Nghiêm cấm toạ độ ngược x1 > x2 hoặc y1 > y2
  max_duplicate_iou: 0.95          # Nghiêm cấm trùng lặp hình học IoU >= 95%
  min_mean_iou: 0.70               # IoU tối thiểu đối với Golden Dataset (70%)
  min_map50_pct: 70.0              # mAP@50 tối thiểu (70%)
  min_f1_pct: 70.0                 # F1-score tối thiểu (70%)

quality_gate_policy:
  on_violation: "REWORK"           # Chặn xuất bản nếu còn lỗi ERROR
  auto_heal_eligible: true         # Cho phép kích hoạt Self-Healing để nắn viền và loại bỏ lỗi suy biến
"""

PRESET_CONTRACTS = {
    "job33_traffic": {
        "id": "job33_traffic",
        "name": "VinAI Day 09 - Traffic Surveillance Contract (Job 33 Khuyên dùng)",
        "badge": "Traffic ODCS",
        "description": "Chuẩn nghiệm thu dữ liệu giao thông thực tế Job 33: car, person, truck, bus (Lỗi < 3%, Warning < 10%, IoU > 70%)",
        "yaml": DEFAULT_CONTRACT_JOB33_TRAFFIC.strip()
    },
    "day10_standard": {
        "id": "day10_standard",
        "name": "VinAI Day 10 - Standard Quality Contract",
        "badge": "ODCS v3.2",
        "description": "Chuẩn nghiệm thu bài lab VinUniversity AI20K Module 04 (Lỗi < 5%, Warning < 10%, mAP > 70%)",
        "yaml": DEFAULT_CONTRACT_DAY10.strip()
    },
    "dms_face_pose": {
        "id": "dms_face_pose",
        "name": "VinAI DMS Driver Monitoring Contract (ASIL-B)",
        "badge": "Automotive Safety",
        "description": "Chuẩn an toàn xe hơi VinAI: Ràng buộc face, phone, seatbelt (Lỗi < 3%, mAP > 80%)",
        "yaml": DEFAULT_CONTRACT_DMS.strip()
    },
    "strict_production": {
        "id": "strict_production",
        "name": "Mission-Critical Production Release Contract",
        "badge": "Strict Production",
        "description": "Tiêu chuẩn khắt khe nhất để nghiệm thu dataset trước khi release model (Lỗi < 1%, mAP > 85%)",
        "yaml": DEFAULT_CONTRACT_STRICT.strip()
    }
}


class DataContractEngine:
    """
    Hạt nhân nạp, phân tích và áp dụng Open Data Contract Standard (ODCS v3.2)
    kết hợp động cơ thẩm định Pandera.
    """

    def __init__(self, contract_yaml_or_dict: Optional[Any] = None, preset_id: str = "day10_standard"):
        self.preset_id = preset_id
        if contract_yaml_or_dict:
            self.contract = self._parse_contract(contract_yaml_or_dict)
        else:
            preset = PRESET_CONTRACTS.get(preset_id, PRESET_CONTRACTS["day10_standard"])
            self.contract = yaml.safe_load(preset["yaml"])

    def _parse_contract(self, raw_data: Any) -> Dict[str, Any]:
        """Chuyển đổi chuỗi YAML hoặc Dict thành cấu trúc contract hợp lệ."""
        if isinstance(raw_data, dict):
            return raw_data
        if isinstance(raw_data, str):
            try:
                parsed = yaml.safe_load(raw_data)
                if isinstance(parsed, dict):
                    return parsed
            except Exception as e:
                raise ValueError(f"Không thể phân tích cú pháp YAML của Data Contract: {e}")
        raise ValueError("Dữ liệu Data Contract không hợp lệ (cần YAML string hoặc Dict).")

    @property
    def info(self) -> Dict[str, Any]:
        return self.contract.get("info", {})

    @property
    def quality_sla(self) -> Dict[str, Any]:
        return self.contract.get("quality_sla", {
            "max_error_rate_pct": 5.0,
            "max_warning_rate_pct": 10.0,
            "allow_out_of_bounds": False,
            "allow_duplicate_points": False,
            "min_mean_iou": 0.70,
            "min_map50_pct": 70.0,
            "min_f1_pct": 70.0
        })

    @property
    def quality_gate_policy(self) -> Dict[str, Any]:
        return self.contract.get("quality_gate_policy", {
            "on_violation": "HOLD",
            "auto_heal_eligible": True
        })

    @property
    def class_constraints(self) -> Dict[str, Dict[str, Any]]:
        classes = self.contract.get("schema", {}).get("classes", [])
        return {c.get("name", "").lower(): c.get("constraints", {}) for c in classes if "name" in c}

    def validate_shapes_with_pandera(
        self,
        shapes_data: List[Dict[str, Any]],
        image_width: int = 1920,
        image_height: int = 1080,
        frame_dimensions: Optional[Dict[str, Dict[str, int]]] = None
    ) -> Tuple[bool, List[Dict[str, Any]], Dict[str, Any]]:
        """
        Sử dụng Pandera để validate danh sách shapes trích xuất từ CVAT:
        - Ràng buộc hình học (Pandera Schema & Rules)
        - Độ phân giải động theo từng frame (frame_dimensions)
        - Kiểm định suy biến degenerate (w < 2px hoặc h < 2px)
        - Phát hiện toạ độ ngược x1 > x2, y1 > y2
        - Ràng buộc tràn viền theo kích thước thật từng frame
        - Trả về: (is_compliant, violations_list, summary_stats)
        """
        if not shapes_data:
            return True, [], {"total": 0, "errors": 0, "warnings": 0}

        # Chuyển đổi shapes sang DataFrame phẳng
        records = []
        for s in shapes_data:
            pts = s.get("points", [])
            stype = s.get("type", "rectangle")
            lbl = str(s.get("label_name", s.get("label", "unknown"))).lower()
            fid = s.get("frame", 0)
            sid = s.get("id", 0)

            fid_str = str(fid)
            f_w = image_width
            f_h = image_height
            if frame_dimensions and fid_str in frame_dimensions:
                f_w = int(frame_dimensions[fid_str].get("width", image_width))
                f_h = int(frame_dimensions[fid_str].get("height", image_height))

            x1, y1, x2, y2 = 0.0, 0.0, 0.0, 0.0
            w, h = 0.0, 0.0
            duplicate_points = False
            inverted_coords = False

            if stype == "rectangle" and len(pts) >= 4:
                rx1, ry1, rx2, ry2 = pts[0], pts[1], pts[2], pts[3]
                if rx1 > rx2 or ry1 > ry2:
                    inverted_coords = True
                x1, y1 = min(rx1, rx2), min(ry1, ry2)
                x2, y2 = max(rx1, rx2), max(ry1, ry2)
                w = abs(rx2 - rx1)
                h = abs(ry2 - ry1)
            elif stype in ["points", "polygon", "polyline", "skeleton"]:
                xs = pts[0::2]
                ys = pts[1::2]
                if xs and ys:
                    x1, y1 = min(xs), min(ys)
                    x2, y2 = max(xs), max(ys)
                    w = x2 - x1
                    h = y2 - y1
                # Kiểm tra điểm trùng lặp
                seen = set()
                for i in range(0, len(pts), 2):
                    if i + 1 < len(pts):
                        p = (round(pts[i], 2), round(pts[i+1], 2))
                        if p in seen:
                            duplicate_points = True
                            break
                        seen.add(p)

            aspect_ratio = round(w / h, 3) if h > 0 else 0.0
            out_of_bounds = (x1 < 0 or y1 < 0 or x2 > f_w or y2 > f_h)
            is_degenerate = (w < 2.0 or h < 2.0)

            records.append({
                "shape_id": sid,
                "frame": fid,
                "label": lbl,
                "type": stype,
                "x1": float(x1),
                "y1": float(y1),
                "x2": float(x2),
                "y2": float(y2),
                "width": float(w),
                "height": float(h),
                "area": float(w * h),
                "aspect_ratio": aspect_ratio,
                "frame_w": f_w,
                "frame_h": f_h,
                "out_of_bounds": bool(out_of_bounds),
                "is_degenerate": bool(is_degenerate),
                "inverted_coords": bool(inverted_coords),
                "duplicate_points": bool(duplicate_points)
            })

        df = pd.DataFrame(records)
        violations = []

        # 1. Thẩm định qua Pandera Schema (nếu cài đặt)
        if HAS_PANDERA:
            try:
                # Xây dựng schema động
                schema = DataFrameSchema({
                    "width": Column(float, Check.ge(2.0), nullable=False),
                    "height": Column(float, Check.ge(2.0), nullable=False),
                    "x1": Column(float, Check.ge(-50.0)),
                    "y1": Column(float, Check.ge(-50.0)),
                })
                schema.validate(df, lazy=True)
            except pa.errors.SchemaErrors as err:
                for failure in err.failure_cases.to_dict(orient="records"):
                    violations.append({
                        "rule": "PANDERA_SCHEMA_CHECK",
                        "severity": "ERROR",
                        "description": f"Vi phạm kiểm định Pandera: {failure.get('check')}",
                        "details": failure
                    })

        # 2. Thẩm định các điều khoản trong Data Contract SLA
        sla = self.quality_sla
        allow_oob = sla.get("allow_out_of_bounds", False)
        allow_dup = sla.get("allow_duplicate_points", False)
        allow_degen = sla.get("allow_degenerate_boxes", False)
        allow_inv = sla.get("allow_inverted_coords", False)
        constraints_map = self.class_constraints

        for idx, row in df.iterrows():
            lbl = row["label"]
            fid = int(row["frame"])
            sid = row["shape_id"]
            fw = row["frame_w"]
            fh = row["frame_h"]

            # Kiểm tra hình suy biến w < 2px hoặc h < 2px
            if not allow_degen and row["is_degenerate"]:
                violations.append({
                    "frame": fid,
                    "shape_id": sid,
                    "label": lbl,
                    "severity": "ERROR",
                    "rule": "ODCS_SLA_DEGENERATE_BOX",
                    "message": f"Đối tượng '{lbl}' (ID: {sid}) tại frame {fid} suy biến hình học (w={row['width']:.1f}px, h={row['height']:.1f}px < 2px). Lỗi nghiêm trọng!"
                })

            # Kiểm tra toạ độ ngược
            if not allow_inv and row["inverted_coords"]:
                violations.append({
                    "frame": fid,
                    "shape_id": sid,
                    "label": lbl,
                    "severity": "WARNING",
                    "rule": "ODCS_SLA_INVERTED_COORDINATES",
                    "message": f"Đối tượng '{lbl}' (ID: {sid}) tại frame {fid} có toạ độ ngược x1 > x2 hoặc y1 > y2."
                })

            # Kiểm tra tràn viền theo kích thước thật từng frame
            if not allow_oob and row["out_of_bounds"]:
                violations.append({
                    "frame": fid,
                    "shape_id": sid,
                    "label": lbl,
                    "severity": "ERROR",
                    "rule": "ODCS_SLA_OUT_OF_BOUNDS",
                    "message": f"Đối tượng '{lbl}' (ID: {sid}) tại frame {fid} tràn ra ngoài viền canvas ({row['x1']:.1f}, {row['y1']:.1f}, {row['x2']:.1f}, {row['y2']:.1f} so với khổ {fw}x{fh})"
                })

            # Kiểm tra trùng điểm skeleton
            if not allow_dup and row["duplicate_points"]:
                violations.append({
                    "frame": fid,
                    "shape_id": sid,
                    "label": lbl,
                    "severity": "ERROR",
                    "rule": "ODCS_SLA_DUPLICATE_POINTS",
                    "message": f"Đối tượng '{lbl}' tại frame {fid} chứa các điểm trùng toạ độ (nguy cơ lỗi CVAT 400)"
                })

            # Kiểm tra kích thước và aspect ratio theo từng class trong hợp đồng
            c_rule = constraints_map.get(lbl, {})
            min_w = c_rule.get("min_width")
            min_h = c_rule.get("min_height")
            min_ar = c_rule.get("min_aspect_ratio")
            max_ar = c_rule.get("max_aspect_ratio")
            min_area = c_rule.get("min_area")

            if min_w and row["width"] < min_w and not row["is_degenerate"]:
                violations.append({
                    "frame": fid,
                    "shape_id": sid,
                    "label": lbl,
                    "severity": "WARNING",
                    "rule": "ODCS_CLASS_MIN_WIDTH",
                    "message": f"Chiều rộng '{lbl}' ({row['width']:.1f}px) nhỏ hơn mức tối thiểu trong hợp đồng ({min_w}px)"
                })

            if min_h and row["height"] < min_h and not row["is_degenerate"]:
                violations.append({
                    "frame": fid,
                    "shape_id": sid,
                    "label": lbl,
                    "severity": "WARNING",
                    "rule": "ODCS_CLASS_MIN_HEIGHT",
                    "message": f"Chiều cao '{lbl}' ({row['height']:.1f}px) nhỏ hơn mức tối thiểu trong hợp đồng ({min_h}px)"
                })

            if min_ar and row["aspect_ratio"] < min_ar and row["aspect_ratio"] > 0:
                violations.append({
                    "frame": fid,
                    "shape_id": sid,
                    "label": lbl,
                    "severity": "WARNING",
                    "rule": "ODCS_CLASS_MIN_ASPECT_RATIO",
                    "message": f"Tỷ lệ khung hình '{lbl}' ({row['aspect_ratio']:.2f}) nhỏ hơn giới hạn hợp đồng ({min_ar})"
                })

            if max_ar and row["aspect_ratio"] > max_ar:
                violations.append({
                    "frame": fid,
                    "shape_id": sid,
                    "label": lbl,
                    "severity": "WARNING",
                    "rule": "ODCS_CLASS_MAX_ASPECT_RATIO",
                    "message": f"Tỷ lệ khung hình '{lbl}' ({row['aspect_ratio']:.2f}) vượt quá giới hạn hợp đồng ({max_ar})"
                })

            if min_area and row["area"] < min_area and not row["is_degenerate"]:
                violations.append({
                    "frame": fid,
                    "shape_id": sid,
                    "label": lbl,
                    "severity": "WARNING",
                    "rule": "ODCS_CLASS_MIN_AREA",
                    "message": f"Diện tích '{lbl}' ({row['area']:.1f}px²) nhỏ hơn mức tối thiểu hợp đồng ({min_area}px²)"
                })

        # Thống kê tổng hợp & Dữ liệu biểu đồ (Visual Charts Data)
        total_shapes = len(df)
        err_count = sum(1 for v in violations if v.get("severity") == "ERROR")
        warn_count = sum(1 for v in violations if v.get("severity") == "WARNING")
        err_rate_pct = round((err_count / total_shapes * 100), 2) if total_shapes > 0 else 0.0
        warn_rate_pct = round((warn_count / total_shapes * 100), 2) if total_shapes > 0 else 0.0

        # Phân phối lớp (Class Distribution)
        class_counts = df["label"].value_counts().to_dict() if not df.empty else {}
        class_dist_list = [
            {"label": k, "count": int(v), "pct": round(v / total_shapes * 100, 1)}
            for k, v in class_counts.items()
        ]

        # Phân phối theo Frame (Frame Breakdown)
        frame_error_map = {}
        for v in violations:
            f = int(v.get("frame", 0))
            if f not in frame_error_map:
                frame_error_map[f] = {"errors": 0, "warnings": 0}
            if v.get("severity") == "ERROR":
                frame_error_map[f]["errors"] += 1
            else:
                frame_error_map[f]["warnings"] += 1

        is_compliant = (err_rate_pct <= sla.get("max_error_rate_pct", 3.0)) and (warn_rate_pct <= sla.get("max_warning_rate_pct", 10.0))

        summary = {
            "total_objects": total_shapes,
            "total_violations": len(violations),
            "errors": err_count,
            "warnings": warn_count,
            "error_rate_pct": err_rate_pct,
            "warning_rate_pct": warn_rate_pct,
            "max_allowed_error_pct": sla.get("max_error_rate_pct", 3.0),
            "max_allowed_warn_pct": sla.get("max_warning_rate_pct", 10.0),
            "class_distribution": class_dist_list,
            "frame_error_map": frame_error_map,
            "engine": "Pandera + ODCS v3.2" if HAS_PANDERA else "Built-in Schema + ODCS v3.2"
        }

        return is_compliant, violations, summary

        return is_compliant, violations, summary

    def evaluate_quality_gate(
        self,
        audit_summary: Dict[str, Any],
        golden_metrics: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Đưa ra phán quyết Cửa Chặn (Quality Gate Decision) dựa trên Data Contract SLA.
        """
        sla = self.quality_sla
        policy = self.quality_gate_policy

        err_rate = audit_summary.get("error_rate_pct", 0.0)
        warn_rate = audit_summary.get("warning_rate_pct", audit_summary.get("residual_warn_ratio_pct", 0.0))
        max_err = sla.get("max_error_rate_pct", 5.0)
        max_warn = sla.get("max_warning_rate_pct", 10.0)

        checks = [
            {
                "name": "Tỷ lệ lỗi hình học (Error Rate)",
                "target": f"<= {max_err}%",
                "actual": f"{err_rate}%",
                "passed": bool(err_rate <= max_err)
            },
            {
                "name": "Tỷ lệ cảnh báo vi phạm (Warning Rate)",
                "target": f"<= {max_warn}%",
                "actual": f"{warn_rate}%",
                "passed": bool(warn_rate <= max_warn)
            }
        ]

        # Kiểm tra thêm Golden Dataset nếu có
        if golden_metrics:
            map50 = golden_metrics.get("map50_pct", 0.0)
            iou = golden_metrics.get("mean_iou_pct", 0.0)
            min_map = sla.get("min_map50_pct", 70.0)
            min_iou = sla.get("min_mean_iou", 0.70) * 100.0
            map50_is_num = isinstance(map50, (int, float))
            iou_is_num = isinstance(iou, (int, float))

            checks.append({
                "name": "Độ chính xác mAP@50",
                "target": f">= {min_map}%",
                "actual": f"{map50}%" if map50_is_num else "N/A",
                "passed": bool(map50 >= min_map) if map50_is_num else False
            })
            checks.append({
                "name": "Chỉ số tương đồng trung bình (Mean IoU)",
                "target": f">= {min_iou:.1f}%",
                "actual": f"{iou}%" if iou_is_num else "N/A",
                "passed": bool(iou >= min_iou) if iou_is_num else False
            })

        all_passed = all(c["passed"] for c in checks)
        failed_count = sum(1 for c in checks if not c["passed"])

        if all_passed:
            gate_status = "RELEASE"
            exit_code = 0
            badge_color = "#16a34a"
            explanation = f"Chúc mừng! Dữ liệu tuân thủ 100% hợp đồng '{self.info.get('title', 'Data Contract')}'. Đạt chuẩn nghiệm thu bàn giao."
        elif failed_count == 1 and err_rate <= max_err:
            gate_status = policy.get("on_violation", "HOLD")
            exit_code = 10
            badge_color = "#f59e0b"
            explanation = f"Tạm giữ (HOLD)! Dữ liệu vi phạm một số điều khoản cảnh báo trong hợp đồng '{self.info.get('title')}'. Cần tự chữa lành hoặc duyệt bổ sung."
        else:
            gate_status = "REWORK"
            exit_code = 20
            badge_color = "#ef4444"
            explanation = f"Từ chối nghiệm thu (REWORK)! Dữ liệu vi phạm nghiêm trọng SLA hợp đồng '{self.info.get('title')}'. Không đủ điều kiện để release vào mô hình."

        return {
            "contract_title": self.info.get("title", "ODCS v3.2 Data Contract"),
            "contract_version": self.info.get("version", "1.0.0"),
            "contract_owner": self.info.get("owner", "Team A-005"),
            "status": "COMPLIANT" if all_passed else "VIOLATION",
            "gate_status": gate_status,
            "exit_code": exit_code,
            "badge_color": badge_color,
            "explanation": explanation,
            "sla_checks": checks,
            "auto_heal_eligible": policy.get("auto_heal_eligible", True)
        }
