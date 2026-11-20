import unittest
import numpy as np
import cv2
import os
import glob
from server import execute_model_inference, mask_to_cvat_rle


class TestSegmentationMasks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Tạo ảnh test có hình tròn trắng trên nền đen
        cls.img = np.zeros((480, 640, 3), dtype=np.uint8)
        cv2.circle(cls.img, (320, 240), 80, (255, 255, 255), -1)
        
        # Nếu có ảnh test giao thông thực tế, dùng ảnh thực tế
        test_imgs = glob.glob(r'C:\Users\basduy05\Downloads\VINAI\lab\lab-day9\K5-L23-2A202603192-NguyenBaDuy-Day09-AutoQC-Pipeline-Lab\data\test\images\*.jpg')
        if test_imgs and os.path.exists(test_imgs[0]):
            cls.real_img = cv2.imread(test_imgs[0])
        else:
            cls.real_img = cls.img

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
