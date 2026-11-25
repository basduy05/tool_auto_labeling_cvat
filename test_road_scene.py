import asyncio
import base64
import json
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np
from fastapi import Request

from nodes.RoadScene import (
    ROAD_GEOMETRY, day11_tag_manifest, frame_tags, mask_centerlines, predict_road_objects, road_lanes,
    road_vocabulary, traffic_attributes, traffic_boxes, traffic_light_view,
)
from server import predict_frame


class RoadSceneTests(unittest.TestCase):
    def test_centerline_keeps_two_markings_separate(self):
        mask = np.zeros((100, 120), dtype=np.uint8)
        cv2.line(mask, (25, 95), (50, 30), 1, 3)
        cv2.line(mask, (95, 95), (70, 30), 1, 3)
        lines = list(mask_centerlines(mask))
        self.assertEqual(len(lines), 2)
        for line in lines:
            self.assertGreaterEqual(len(line), 4)
            self.assertNotEqual(line[:2], line[-2:])

    def test_vocabulary_excludes_unrequested_and_unrelated_classes(self):
        names = {0: "traffic cone", 1: "Traffic_Light", 2: "zebra crossing", 3: "zebra"}
        self.assertEqual(road_vocabulary(names, {"traffic_light"}), {1: "traffic_light"})

    def test_zoom_for_small_controls_maps_boxes_back_and_ignores_cut_boxes(self):
        image = np.zeros((720, 1280, 3), dtype=np.uint8)
        model = Mock(names={0: "traffic light", 1: "stop sign"})
        model.predict.return_value = [None]
        # Full frame twice, then the four overlapping tiles. The last tile
        # contains a sign and a light cut off at its internal left edge.
        passes = [[], [], [], [], [], [(1, [12, 10, 19, 20], 0.6), (0, [0, 20, 6, 30], 0.9)]]
        with (patch("nodes.RoadScene.load_road_objects", return_value=model),
              patch("nodes.RoadScene.detection_rows", side_effect=passes)):
            objects, covered = predict_road_objects(image, {"traffic_light", "traffic_sign"}, .2, .65, 1280)
        self.assertEqual(covered, {"traffic_light", "traffic_sign"})
        self.assertEqual(objects, [("traffic_sign", [498, 284, 505, 294], 0.6, "stop sign")])
        self.assertEqual(model.predict.call_args.kwargs["source"].shape[:2], (446, 794))

    def test_lane_corridors_and_attributes(self):
        image = np.full((320, 480, 3), 50, dtype=np.uint8)
        lane = np.zeros(image.shape[:2], dtype=np.uint8)
        road = np.zeros_like(lane)
        road[45:306, 55:425] = 1
        for start, stop in ((70, 110), (133, 179), (202, 247), (270, 305)):
            cv2.line(image, (155, start), (155, stop), (0, 230, 245), 2)
            cv2.line(lane, (155, start), (155, stop), 1, 2)
        for x in (315, 322):
            cv2.line(image, (x, 60), (x, 305), (245, 245, 245), 2)
            cv2.line(lane, (x, 60), (x, 305), 1, 2)

        masks = {"lane": lane, "drivable": road}
        markings, corridors = road_lanes(image, masks, "front")
        self.assertEqual({attrs["position"]: (attrs["style"], attrs["color"], attrs["kind"])
                          for _, attrs in markings},
                         {"L1": ("dashed", "yellow", "single"), "R1": ("solid", "white", "double"),
                          "R2": ("solid", "white", "double")})
        self.assertEqual([attrs["area_type"] for _, attrs in corridors],
                         ["alternative", "direct", "alternative"])
        polygon_masks = []
        for points, _ in corridors:
            canvas = np.zeros_like(road)
            cv2.fillPoly(canvas, [np.array(points, dtype=np.int32).reshape(-1, 2)], 1)
            polygon_masks.append(canvas)
        self.assertTrue(np.all(np.sum(polygon_masks, axis=0) <= road))
        self.assertTrue(all(points[1] > points[-1] for points, _ in markings))
        rear_markings, _ = road_lanes(image, masks, "fisheye_rear")
        self.assertEqual({attrs["position"] for _, attrs in rear_markings}, {"L1", "R1", "R2"})
        side_markings, side_corridors = road_lanes(image, masks, "fisheye_left")
        self.assertTrue(all(attrs["position"] == "other" for _, attrs in side_markings))
        self.assertTrue(side_corridors and all(attrs["area_type"] is None for _, attrs in side_corridors))
        self.assertEqual(road_lanes(image, {"lane": np.zeros_like(lane), "drivable": road}, "front")[1], [])

    def test_frame_tag_metadata_keeps_unknown_and_ambiguous_values_open(self):
        self.assertEqual(frame_tags("dataset/fisheye_left/rainy_dusk_simulated_027.jpg"), {
            "camera": "fisheye_left", "timeofday": "dusk", "weather": "rain", "source": "simulated",
        })
        self.assertEqual(frame_tags("CAM_FRONT_LEFT_clear_fog/0001.jpg"), {})
        self.assertEqual(frame_tags("0001.jpg"), {})

    def test_lab_frame_tags_lookup_matches_exact_aliases(self):
        self.assertEqual(len(day11_tag_manifest()), 56)
        self.assertTrue(all(len(tags) == 4 for tags in day11_tag_manifest().values()))
        self.assertEqual(frame_tags(r"job35\A13_c179d309-b446fda3.jpg"), {
            "camera": "front", "timeofday": "day", "weather": "rain", "source": "real",
        })
        self.assertEqual(frame_tags("05780_MVL.png"), {
            "camera": "fisheye_left", "timeofday": "day", "weather": "clear", "source": "real",
        })
        self.assertEqual(frame_tags("00000_RV.png"), {"camera": "fisheye_rear"})
        self.assertEqual(frame_tags("A13_unrelated.jpg"), {})

    def test_paint_centers_curve_and_excludes_confirmed_crosswalk(self):
        image = np.zeros((110, 140, 3), dtype=np.uint8)
        mask = np.zeros(image.shape[:2], dtype=np.uint8)
        points = np.array([(x, y) for y in range(20, 101)
                           for x in [int(31 + (y - 20) ** 2 / 210)]], dtype=np.int32)
        cv2.polylines(image, [points], False, (250, 250, 250), 2)
        cv2.polylines(mask, [points + (4, 0)], False, 1, 13)
        masks = {"lane": mask, "drivable": np.ones_like(mask)}
        lanes, _ = road_lanes(image, masks, "fisheye_front")
        self.assertEqual(len(lanes), 1)
        vertices = np.array(lanes[0][0]).reshape(-1, 2)
        self.assertGreater(len(vertices), 2)
        self.assertGreater(vertices[0, 1], vertices[-1, 1])
        self.assertLessEqual(np.max(abs(vertices[:, 0] - (31 + (vertices[:, 1] - 20) ** 2 / 210))), 5)
        lanes, _ = road_lanes(image, masks, "fisheye_front", crosswalks=[[15, 12, 80, 12, 80, 109, 15, 109]])
        self.assertEqual(lanes, [])

    def test_visible_segments_join_across_confirmed_occluder(self):
        image = np.zeros((180, 140, 3), dtype=np.uint8)
        mask = np.zeros(image.shape[:2], dtype=np.uint8)
        for start, stop in ((30, 72), (92, 155)):
            cv2.line(mask, (45, start), (45, stop), 1, 2)
            cv2.line(image, (45, start), (45, stop), (240, 240, 240), 2)
        lanes, _ = road_lanes(image, {"lane": mask, "drivable": np.ones_like(mask)}, "front",
                              occluders=[[35, 69, 68, 95]])
        self.assertEqual(len(lanes), 1)
        self.assertTrue(lanes[0][1]["occluded"])
        self.assertEqual(lanes[0][1]["style"], "solid")

    def test_mask_bridge_does_not_join_two_markings_and_straight_lines_stay_sparse(self):
        frame = np.zeros((180, 140, 3), dtype=np.uint8)
        mask = np.zeros(frame.shape[:2], dtype=np.uint8)
        for x in (43, 97):
            cv2.line(frame, (x, 35), (x, 170), (240, 240, 240), 2)
            cv2.line(mask, (x, 35), (x, 170), 1, 5)
        cv2.line(mask, (43, 97), (97, 97), 1, 3)
        lanes, corridors = road_lanes(frame, {"lane": mask, "drivable": np.ones_like(mask)}, "front")
        self.assertEqual(len(lanes), 2)
        self.assertEqual(len(corridors), 3)
        for (points, _), x in zip(lanes, (43, 97)):
            vertices = np.array(points).reshape(-1, 2)
            self.assertLessEqual(len(vertices), 3)
            self.assertLessEqual(np.max(abs(vertices[:, 0] - x)), 2)
            self.assertGreater(vertices[0, 1], vertices[-1, 1])

    def test_traffic_light_state_uses_lens_evidence_for_color_and_view(self):
        image = np.full((48, 22, 3), 25, dtype=np.uint8)
        front, side, tinted_case, blue_reflection, back, unlit = (image.copy() for _ in range(6))
        cv2.circle(front, (11, 13), 4, (10, 12, 123), -1)
        cv2.ellipse(side, (6, 13), (2, 5), 0, 0, 360, (5, 210, 15), -1)
        cv2.rectangle(tinted_case, (3, 4), (19, 44), (25, 165, 199), -1)
        cv2.circle(blue_reflection, (11, 14), 4, (240, 150, 10), -1)
        back[:, :4] = back[:, -4:] = 165
        for y in (9, 24, 39):
            cv2.circle(unlit, (11, y), 5, (130, 130, 130), 2)
        self.assertEqual(traffic_light_view(front), ("red", "front"))
        self.assertEqual(traffic_light_view(side), ("green", "side"))
        self.assertEqual(traffic_light_view(tinted_case)[0], "unknown")
        self.assertEqual(traffic_light_view(blue_reflection)[0], "unknown")
        self.assertEqual(traffic_light_view(back), ("unknown", "back"))
        self.assertEqual(traffic_light_view(unlit), ("off", "front"))

    def test_traffic_controls_merge_scales_keep_panels_and_flag_fisheye_edge(self):
        proposals = [
            ("traffic_light", [5, 10, 17, 36], .81, ""),
            ("traffic_light", [6, 11, 17, 36], .47, ""),
            ("traffic_light", [15, 20, 19, 27], .99, ""),
            ("traffic_sign", [60, 10, 90, 32], .80, "road sign"),
            ("traffic_sign", [60, 10, 90, 31], .45, "stop sign"),
            ("traffic_sign", [64, 32, 85, 43], .52, "road sign"),
        ]
        kept = traffic_boxes(proposals, 180, 100)
        self.assertEqual(len(kept), 3)
        image = np.zeros((100, 180, 3), dtype=np.uint8)
        cv2.circle(image, (11, 16), 2, (0, 0, 255), -1)
        light = traffic_attributes(image, "traffic_light", kept[0][1], "fisheye_front", "")
        self.assertEqual((light["color"], light["edge_zone"]), ("red", "true"))
        sign = traffic_attributes(image, "traffic_sign", kept[1][1], "front", kept[1][3])
        self.assertEqual(sign["group"], "prohibitory")
        self.assertIsNone(sign["facing"])

    @patch("server.RoadScene.predict_road_objects")
    @patch("server.RoadScene.predict_surface_masks")
    def test_predict_preserves_mixed_cvat_geometry_and_label_ids(self, surface, objects):
        image = np.zeros((100, 120, 3), dtype=np.uint8)
        _, encoded = cv2.imencode(".png", image)
        lane = np.zeros(image.shape[:2], dtype=np.uint8)
        cv2.line(lane, (65, 95), (61, 35), 1, 3)
        road = np.zeros_like(lane)
        cv2.fillPoly(road, [np.array([[20, 99], [54, 36], [67, 36], [101, 99]])], 1)
        surface.return_value = {"lane": lane, "drivable": road}
        objects.return_value = (
            [
                ("road_curb", [10, 90, 24, 65], 0.82),
                ("crosswalk", [25, 75, 35, 65, 65, 65, 75, 75], 0.94),
                ("traffic_light", [52, 18, 60, 42], 0.84),
                ("traffic_sign", [80, 32, 90, 44], 0.77),
            ],
            {"road_curb", "crosswalk", "traffic_light", "traffic_sign"},
        )
        mapping = [
            {"name": name, "type": kind, "cvat_id": 300 + i}
            for i, (name, kind) in enumerate(ROAD_GEOMETRY.items())
        ]
        mapping.extend({"name": name, "type": "tag", "cvat_id": 400 + i}
                       for i, name in enumerate(("camera", "timeofday", "weather", "source")))
        payload = {
            "task": "road", "model_name": "road-scene", "label_mapping": mapping,
            "image_base64": base64.b64encode(encoded).decode(), "frame_number": 19,
            "conf": 0.2, "iou": 0.65, "imgsz": 640,
            "guideline": {"frame_name": "camera_front/day_clear_real_001.jpg"},
        }

        async def receive():
            return {"type": "http.request", "body": json.dumps(payload).encode()}

        with (patch("server.RoadScene.ROAD_WEIGHTS") as weights,
              patch("server.load_model"), patch("server.RoadScene.predict_coco_road_objects", return_value=([], []))):
            (weights / "yoloe-26s-seg-pf.pt").is_file.return_value = True
            result = asyncio.run(predict_frame(Request({"type": "http"}, receive), file=None, guideline=None))

        by_label = {shape["label_name"]: shape for shape in result["shapes"]}
        self.assertEqual(set(by_label), set(ROAD_GEOMETRY))
        self.assertEqual(result["warnings"], [])
        self.assertEqual(result["tag_proposals"], {
            "camera": "front", "timeofday": "day", "weather": "clear", "source": "real",
        })
        for label in mapping[:6]:
            shape = by_label[label["name"]]
            self.assertEqual((shape["label_id"], shape["type"], shape["frame"]),
                             (label["cvat_id"], label["type"], 19))
        self.assertEqual(by_label["traffic_light"]["attribute_values"]["color"], "unknown")
        self.assertIsNone(by_label["traffic_light"]["attribute_values"]["type"])


if __name__ == "__main__":
    unittest.main()
