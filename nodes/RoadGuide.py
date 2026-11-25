"""Fit road annotations constrained by user-supplied image points."""

import cv2
import numpy as np

from nodes import RoadScene


def image_points(raw, shape, limit):
    try:
        points = np.asarray(raw, dtype=np.float32)
    except (TypeError, ValueError) as error:
        raise ValueError("Tọa độ phải là các cặp x, y.") from error
    if points.ndim != 2 or points.shape[1] != 2 or not 2 <= len(points) <= limit:
        raise ValueError(f"Cần từ 2 đến {limit} điểm.")
    height, width = shape[:2]
    if not np.isfinite(points).all() or np.any(points < 0) or np.any(points >= [width, height]):
        raise ValueError("Điểm mốc nằm ngoài ảnh.")
    return points


def fit_section(start, stop, evidence, section):
    delta = stop - start
    distance = np.linalg.norm(delta)
    if distance < 5:
        raise ValueError(f"Hai mốc của đoạn {section} quá gần nhau.")
    steps = max(2, int(np.ceil(distance / 3)))
    centers = np.linspace(start, stop, steps + 1, dtype=np.float32)
    radius = min(16, max(4, round(distance * 0.055)))
    offsets = np.arange(-radius, radius + 1)
    normal = np.array([-delta[1], delta[0]]) / distance
    grid = (centers[:, None] + offsets[None, :, None] * normal).astype(np.float32)
    samples = cv2.remap(evidence, grid[:, :, 0], grid[:, :, 1], cv2.INTER_LINEAR)
    outside = ((grid < 0) | (grid >= [evidence.shape[1], evidence.shape[0]])).any(axis=2)
    cost = 1 - samples + 0.13 * (abs(offsets) / radius) ** 2
    cost[outside] = np.inf
    movement = abs(offsets[:, None] - offsets)
    transition = np.where(movement <= 2, 0.13 * movement ** 2, np.inf)
    scores = np.full(len(offsets), np.inf)
    scores[radius] = 0
    parents = []
    indexes = np.arange(len(offsets))
    for step_cost in cost[1:]:
        routes = scores[:, None] + transition
        parent = routes.argmin(axis=0)
        scores = routes[parent, indexes] + step_cost
        parents.append(parent)
    path = [radius]
    for parent in reversed(parents):
        path.append(parent[path[-1]])
    path.reverse()

    support = samples[range(len(path)), path] >= 0.29
    gaps = np.diff(np.flatnonzero(np.r_[True, support, True])) - 1
    if np.mean(support) < 0.42 or (gaps.max() if len(gaps) else 0) * distance / steps > max(30, min(85, distance * 0.33)):
        raise ValueError(f"Đoạn {section} chưa bám được vạch sơn. Thêm điểm mốc ở chỗ cong hoặc bị che.")
    traced = grid[range(len(path)), path]
    points = cv2.approxPolyDP(traced, 2.3, closed=False).reshape(-1, 2)
    return points, bool(np.any(~support[1:-1]))


def trace_guided_lane(image, lane_mask, raw_anchors):
    anchors = image_points(raw_anchors, image.shape, 16)
    if np.linalg.norm(np.diff(anchors, axis=0), axis=1).sum() > 12000:
        raise ValueError("Vạch quá dài. Chọn các mốc gần hơn.")
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    value = hsv[:, :, 2].astype(np.float32)
    contrast = np.clip((value - cv2.GaussianBlur(value, (0, 0), sigmaX=4)) / 40, 0, 1)
    evidence = (lane_mask != 0).astype(np.float32) * 0.55 + contrast * 0.45
    sections = []
    occlusion = False
    for index, (start, stop) in enumerate(zip(anchors, anchors[1:]), 1):
        points, has_gap = fit_section(start, stop, evidence, index)
        sections.append(points if index == 1 else points[1:])
        occlusion |= has_gap
    trace = np.concatenate(sections)
    return {
        "points": trace.round(2).reshape(-1).tolist(),
        "color": RoadScene.marking_color(hsv, lane_mask, [trace], True),
        "has_gap": occlusion,
    }


def guided_drivable_region(road_mask, left, right, between=()):
    a = image_points(left, road_mask.shape, 256)
    b = image_points(right, road_mask.shape, 256)
    if np.dot(a[-1] - a[0], b[-1] - b[0]) <= 0:
        raise ValueError("Hai vạch phải cùng chiều từ gần xe ra xa.")
    boundary = np.vstack((a, b[::-1]))
    # Reject crossing dividers and crossing end connections before rasterizing.
    starts = boundary
    ends = np.roll(boundary, -1, axis=0)
    for index in range(len(boundary) - 2):
        c = starts[index + 2:]
        d = ends[index + 2:]
        if index == 0:
            c, d = c[:-1], d[:-1]
        p, q = starts[index], ends[index]
        r = q - p
        s = d - c
        cross = lambda u, v: u[..., 0] * v[..., 1] - u[..., 1] * v[..., 0]
        det = cross(r, s)
        valid = abs(det) > 1e-6
        t = cross(c - p, s)[valid] / det[valid]
        k = cross(c - p, r)[valid] / det[valid]
        if np.any((t >= 0) & (t <= 1) & (k >= 0) & (k <= 1)):
            raise ValueError("Hai vạch cắt nhau hoặc chưa bao đúng một làn.")

    proposed = np.zeros_like(road_mask, dtype=np.uint8)
    cv2.fillPoly(proposed, [boundary.round().astype(np.int32)], 1)
    if between:
        interior = cv2.erode(proposed, np.ones((5, 5), dtype=np.uint8))
        other = np.zeros_like(proposed)
        for line in between:
            points = image_points(line, road_mask.shape, 256)
            other.fill(0)
            cv2.polylines(other, [points.round().astype(np.int32)], False, 1)
            if np.count_nonzero(interior & other) >= max(12, np.count_nonzero(other) * 0.20):
                raise ValueError("Có vạch đã giữ nằm giữa cặp này. Chọn hai vạch kề nhau.")
    clipped = proposed & (road_mask != 0)
    if np.count_nonzero(clipped) < max(32, np.count_nonzero(proposed) * 0.35):
        raise ValueError("Vùng giữa hai vạch thiếu bằng chứng là mặt đường.")
    count, components, stats, _ = cv2.connectedComponentsWithStats(clipped.astype(np.uint8))
    region = 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA]) if count > 1 else 0
    if not region or stats[region, cv2.CC_STAT_AREA] < np.count_nonzero(clipped) * 0.80:
        raise ValueError("Vùng mặt đường bị tách đoạn. Chọn hai vạch phủ cùng một làn.")
    points = next(RoadScene.mask_polygons(components == region), None)
    if points is None:
        raise ValueError("Không tạo được polygon hợp lệ giữa hai vạch.")
    return points
