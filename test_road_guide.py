import asyncio
import json
import unittest
from io import BytesIO
from unittest.mock import patch

import cv2
import numpy as np
from fastapi import UploadFile

from nodes.RoadGuide import guided_drivable_region, trace_guided_lane
from nodes.RoadScene import road_tag_suggestions
from server import guide_road_annotation, suggest_road_tags


class RoadGuideTests(unittest.TestCase):
    def setUp(self):
        self.photo = np.full((260, 340, 3), 50, np.uint8)
        self.lane = np.zeros(self.photo.shape[:2], np.uint8)
        curve = np.array([[int(100 + 0.001 * (y - 135) ** 2), y] for y in range(20, 241)])
        cv2.polylines(self.photo, [curve], False, (240, 240, 240), 4)
        cv2.polylines(self.lane, [curve], False, 1, 6)
        self.anchors = [[110, 235], [100, 135], [111, 28]]

    def test_trace_preserves_each_anchor_and_rejects_unsupported_span(self):
        result = trace_guided_lane(self.photo, self.lane, self.anchors)
        points = np.asarray(result["points"]).reshape(-1, 2).tolist()
        self.assertEqual(points[0], self.anchors[0])
        self.assertEqual(points[-1], self.anchors[-1])
        self.assertIn(self.anchors[1], points)
        self.assertLess(len(points), 12)
        self.assertEqual(result["color"], "white")
        with self.assertRaisesRegex(ValueError, "Thêm điểm mốc"):
            trace_guided_lane(np.zeros_like(self.photo), np.zeros_like(self.lane), self.anchors)

    def test_region_clips_to_road_and_rejects_non_neighboring_dividers(self):
        road = np.zeros_like(self.lane)
        road[60:230, 5:330] = 1
        left, right = [[80, 240], [100, 20]], [[240, 240], [180, 20]]
        polygon = np.asarray(guided_drivable_region(road, left, right)).reshape(-1, 2)
        self.assertGreaterEqual(len(polygon), 3)
        self.assertGreaterEqual(polygon[:, 1].min(), 60)
        self.assertLessEqual(polygon[:, 1].max(), 229)
        with self.assertRaisesRegex(ValueError, "kề nhau"):
            guided_drivable_region(road, left, right, [[[150, 218], [145, 70]]])
        with self.assertRaisesRegex(ValueError, "cắt nhau"):
            guided_drivable_region(road, left, [[250, 240], [60, 20]])

    def test_api_accepts_original_frame_and_name_only_tag_lookup(self):
        _, encoded = cv2.imencode(".png", self.photo)
        photo = UploadFile(BytesIO(encoded.tobytes()), filename="frame.png")
        with patch("server.RoadScene.predict_surface_masks", return_value={"lane": self.lane}):
            reply = asyncio.run(guide_road_annotation(photo, json.dumps({"action": "trace", "points": self.anchors})))
        self.assertEqual(reply["points"][:2], self.anchors[0])
        result = asyncio.run(suggest_road_tags("A13_c179d309-b446fda3.jpg", None))
        self.assertEqual(result["tag_proposals"]["weather"], "rain")
        self.assertEqual(result["tag_reference"], "road_day11")
        self.assertEqual(road_tag_suggestions("unknown.jpg", np.zeros_like(self.photo)), ({}, None))


if __name__ == "__main__":
    unittest.main()
