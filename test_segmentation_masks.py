import asyncio
import base64
import json
import unittest
from pathlib import Path

import cv2
import numpy as np
from fastapi import Request

from server import execute_model_inference, mask_to_cvat_rle, predict_frame, simplify_mask_to_polygon


class TestSegmentationMasks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        image_path = Path(__file__).parent / "documentation" / "example_class_union.jpg"
        cls.real_img = cv2.imread(str(image_path))
        if cls.real_img is None:
            raise RuntimeError(f"Không đọc được ảnh kiểm thử: {image_path}")

    def test_mask_to_cvat_rle(self):
        """Kiểm tra thuật toán nén RLE chuẩn CVAT 2.x/3.x REST API."""
        binary_mask = np.zeros((100, 100), dtype=np.uint8)
        binary_mask[20:50, 30:60] = 1
        box = [30, 20, 59, 49]
        rle = mask_to_cvat_rle(binary_mask, box, img_w=100, img_h=100)
        
        self.assertTrue(len(rle) >= 5, "RLE phải có ít nhất 1 run và 4 toạ độ bounding box")
        self.assertEqual(rle[-4:], [30, 20, 59, 49], "4 giá trị cuối cùng của RLE phải là [xtl, ytl, xbr, ybr]")

    def test_yolo_segmentation_inference(self):
        """Kiểm tra suy luận model yolo11n-seg.pt trả về polygon và mask_rle."""
        mapping = {2: 112, 0: 113, 7: 114, 5: 115}
        name_to_id = {'car': 112, 'person': 113, 'truck': 114, 'bus': 115}
        
        res = execute_model_inference(
            img=self.real_img,
            model_name="yolo11n-seg.pt",
            task="segment",
            conf=0.25,
            iou=0.45,
            imgsz=640,
            parsed_mapping=mapping,
            name_to_cvat_id=name_to_id
        )
        
        shapes = res.get("shapes", [])
        self.assertTrue(len(shapes) > 0, "Mô hình segmentation phải phát hiện được đối tượng trong ảnh thực tế")
        first_shape = shapes[0]
        self.assertEqual(first_shape["type"], "polygon", "Shape trả về từ segmentation phải có type là polygon")
        self.assertTrue(len(first_shape["points"]) >= 6, "Polygon phải có ít nhất 3 đỉnh (6 toạ độ)")
        self.assertTrue("mask_rle" in first_shape, "Shape phải chứa trường mask_rle chuẩn CVAT")
        self.assertTrue(len(first_shape["mask_rle"]) >= 5, "mask_rle phải chứa chuỗi RLE hợp lệ")

    def test_predict_segment_with_saved_detector(self):
        _, image = cv2.imencode(".jpg", self.real_img)
        mapping = [
            {"cvat_id": label, "yolo_cls": cls, "name": name, "enabled": True}
            for label, cls, name in [(112, 2, "car"), (113, 0, "person"), (114, 7, "truck"), (115, 5, "bus")]
        ]
        payload = {
            "task": "segment",
            "model_name": "yolo11n.pt",
            "image_base64": base64.b64encode(image.tobytes()).decode("ascii"),
            "label_mapping": mapping,
            "imgsz": 640,
            "conf": 0.25,
            "iou": 0.65,
            "frame_number": 0,
            "minimize_points": True,
        }

        async def receive():
            return {"type": "http.request", "body": json.dumps(payload).encode("utf-8")}

        request = Request({"type": "http"}, receive)
        result = asyncio.run(predict_frame(request, file=None, guideline=None))
        self.assertEqual(result["model_used"], "yolo11n-seg.pt")
        polygons = [shape for shape in result["shapes"] if shape["type"] == "polygon"]
        self.assertTrue(polygons)
        self.assertTrue(all(len(shape["points"]) >= 6 for shape in polygons))
        self.assertFalse(any(shape["type"] == "rectangle" for shape in result["shapes"]))

    def test_mask_geometry_rejects_empty_mask_and_keeps_small_polygon(self):
        mask = np.zeros((10, 10), dtype=np.uint8)
        self.assertEqual(mask_to_cvat_rle(mask, [0, 0, 9, 9], 10, 10), [])
        mask[2:5, 3:6] = 1
        self.assertEqual(len(simplify_mask_to_polygon(mask, 10, 10, epsilon_factor=1)), 8)

    def test_sam_promptable_segmentation_pipeline(self):
        """Kiểm tra Pipeline Promptable Bounding Box -> SAM sinh Pixel Mask mượt mà."""
        mapping = {2: 112, 0: 113, 7: 114, 5: 115}
        name_to_id = {'car': 112, 'person': 113, 'truck': 114, 'bus': 115}

        res = execute_model_inference(
            img=self.real_img,
            model_name="mobile_sam.pt",
            task="segment",
            conf=0.25,
            iou=0.45,
            imgsz=640,
            parsed_mapping=mapping,
            name_to_cvat_id=name_to_id
        )

        shapes = res.get("shapes", [])
        self.assertTrue(len(shapes) > 0, "MobileSAM pipeline phải tạo ra mask từ đối tượng")
        for s in shapes:
            self.assertEqual(s["type"], "polygon")
            self.assertTrue(len(s["points"]) >= 6)


if __name__ == "__main__":
    unittest.main()
