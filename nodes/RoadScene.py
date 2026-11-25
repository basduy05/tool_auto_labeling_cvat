"""Road-scene model adapters and CVAT geometry conversion."""

import csv
import re
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
import torch
from ultralytics.data.augment import LetterBox


ROAD_ROOT = Path(__file__).resolve().parents[1]
ROAD_WEIGHTS = ROAD_ROOT / "weights"
ROAD_SURFACE_MODEL = "yolopv2.pt"
ROAD_OBJECT_MODEL = "yoloe-26s-seg-pf.pt"
ROAD_OBJECT_NAMES = {
    "road_curb": {"curb", "kerb", "road curb", "road kerb"},
    "crosswalk": {"crosswalk", "pedestrian crossing", "zebra crossing"},
    "traffic_light": {"traffic light", "traffic signal", "stoplight", "pedestrian signal", "flashing beacon"},
    "traffic_sign": {"traffic sign", "road sign", "stop sign", "street sign", "speed limit sign",
                     "parking sign", "warning sign", "yield sign", "one way sign", "highway sign"},
}
ROAD_GEOMETRY = {
    "lane": "polyline", "road_curb": "polyline", "crosswalk": "polygon",
    "drivable": "polygon", "traffic_light": "rectangle", "traffic_sign": "rectangle",
}
FRONT_CAMERAS = {"front", "fisheye_front"}
LONGITUDINAL_CAMERAS = FRONT_CAMERAS | {"fisheye_rear"}
ROAD_TAG_NAMES = ("camera", "timeofday", "weather", "source")
TRAFFIC_CONTROLS = {"traffic_light", "traffic_sign"}
SIGN_GROUP_BY_CLASS = {
    "stop sign": "prohibitory", "speed limit sign": "prohibitory", "yield sign": "prohibitory",
    "warning sign": "warning", "one way sign": "mandatory", "highway sign": "information",
}


@lru_cache(maxsize=1)
def day11_manifest_rows():
    path = ROAD_ROOT / "configs" / "road_day11_tags.csv"
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


@lru_cache(maxsize=1)
def day11_tag_manifest():
    """Exact frame identities from the supplied Road v1.0 lab guide."""
    return {
        stem: {key: row[key] for key in ROAD_TAG_NAMES}
        for row in day11_manifest_rows()
        for stem in (row["stem"].lower(), f'{row["slot"]}_{row["stem"]}'.lower())
    }


def day11_frame_tags(frame_name):
    filename = str(frame_name).replace("\\", "/").rsplit("/", 1)[-1]
    return day11_tag_manifest().get(Path(filename).stem.lower(), {})


def road_tag_suggestions(frame_name, image=None):
    known = day11_frame_tags(frame_name)
    if known:
        return known.copy(), "road_day11"
    if image is not None:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        thumb = cv2.resize(gray, (17, 16), interpolation=cv2.INTER_AREA)
        bits = int.from_bytes(np.packbits(thumb[:, 1:] > thumb[:, :-1]).tobytes(), "big")
        hits = sorted(
            (((bits ^ int(row["image_hash"], 16)).bit_count(), row["stem"], row)
             for row in day11_manifest_rows() if row.get("image_hash")),
            key=lambda hit: (hit[0], hit[1]),
        )
        if len(hits) >= 2 and hits[0][0] <= 5 and hits[1][0] - hits[0][0] >= 14:
            return {name: hits[0][2][name] for name in ROAD_TAG_NAMES}, "road_day11_image"
    return frame_tags(frame_name), None


def frame_tags(frame_name):
    """Use explicit media naming conventions; leave ambiguous tags for review."""
    known = day11_frame_tags(frame_name)
    if known:
        return known.copy()
    name = re.sub(r"[^a-z0-9]+", "_", str(frame_name).lower()).strip("_")
    tags = {}
    fisheye = set(re.findall(r"(?:^|_)fisheye_(front|rear|left|right)(?=_|$)", name))
    fisheye.update(re.findall(r"(?:^|_)(front|rear|left|right)_fisheye(?=_|$)", name))
    if len(fisheye) == 1:
        tags["camera"] = f"fisheye_{fisheye.pop()}"
    elif not fisheye and re.search(r"(?:^|_)(?:cam(?:era)?_front|front_cam(?:era)?)(?=_|$)", name):
        if not re.search(r"front_(?:left|right|fisheye)(?=_|$)", name):
            tags["camera"] = "front"
    else:
        suffix = re.search(r"(?:^|\d_)(fv|rv|mvl|mvr)\.(?:png|jpg|jpeg)$", str(frame_name).lower())
        if suffix:
            tags["camera"] = {"fv": "fisheye_front", "rv": "fisheye_rear",
                              "mvl": "fisheye_left", "mvr": "fisheye_right"}[suffix[1]]

    tokens = set(name.split("_"))
    for key, aliases in (
        ("timeofday", {"day": "day", "daytime": "day", "dusk": "dusk", "twilight": "dusk",
                       "night": "night", "nighttime": "night"}),
        ("weather", {"clear": "clear", "overcast": "overcast", "rain": "rain", "rainy": "rain",
                     "fog": "fog", "foggy": "fog", "snow": "other", "snowy": "other"}),
        ("source", {"real": "real", "simulated": "simulated", "synthetic": "simulated"}),
    ):
        values = {aliases[token] for token in tokens & aliases.keys()}
        if len(values) == 1:
            tags[key] = values.pop()
    return tags


@lru_cache(maxsize=1)
def load_surface_model():
    device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
    model = torch.jit.load(str(ROAD_WEIGHTS / ROAD_SURFACE_MODEL), map_location=device).float().eval()
    return model, device


@lru_cache(maxsize=1)
def load_road_objects():
    from ultralytics import YOLOE

    return YOLOE(str(ROAD_WEIGHTS / ROAD_OBJECT_MODEL))


def predict_surface_masks(image):
    model, device = load_surface_model()
    height, width = image.shape[:2]
    padded = LetterBox(new_shape=(640, 640), auto=True, stride=32)(image=image)
    padded_h, padded_w = padded.shape[:2]
    scale = min(640 / height, 640 / width)
    content_w, content_h = round(width * scale), round(height * scale)
    left = round((padded_w - content_w) / 2 - 0.1)
    top = round((padded_h - content_h) / 2 - 0.1)
    rgb_chw = np.ascontiguousarray(padded[:, :, ::-1].transpose(2, 0, 1))
    tensor = torch.from_numpy(rgb_chw).to(device, dtype=torch.float32).unsqueeze(0) / 255

    with torch.inference_mode():
        _, drivable, lanes = model(tensor)
        drivable = torch.nn.functional.interpolate(drivable, (padded_h, padded_w), mode="bilinear")
        lanes = torch.nn.functional.interpolate(lanes, (padded_h, padded_w), mode="bilinear")

    masks = {"drivable": drivable.argmax(1)[0] > 0, "lane": lanes[0, 0] > 0.5}
    for name, mask in masks.items():
        cropped = mask[top:top + content_h, left:left + content_w].cpu().numpy().astype(np.uint8)
        masks[name] = cv2.resize(cropped, (width, height), interpolation=cv2.INTER_NEAREST)
    return masks


def track_paint_centers(mask, brightness):
    tracks = []
    for row in np.flatnonzero(mask.any(axis=1)):
        columns = np.flatnonzero(mask[row])
        runs = np.split(columns, np.flatnonzero(np.diff(columns) > 1) + 1)
        active = [track for track in tracks if row - track[-1][0] <= 8]
        claimed = set()
        for run in runs:
            center = float(np.median(run))
            owners = [(abs(track[-1][1] - center), index, track)
                      for index, track in enumerate(active)
                      if run[0] - 2 <= track[-1][1] <= run[-1] + 2]
            # A junction in the mask is not evidence that two painted lines meet.
            inside = [track for _, _, track in owners if run[0] <= track[-1][1] <= run[-1]]
            if len(inside) > 1 and np.ptp([track[-1][1] for track in inside]) >= 3:
                continue
            candidates = [candidate for candidate in owners if candidate[1] not in claimed]
            tracked = min(candidates, key=lambda candidate: candidate[0]) if candidates else None
            if tracked is None and owners:
                continue
            if tracked is None:
                track = []
                tracks.append(track)
            else:
                _, index, track = tracked
                claimed.add(index)

            supported = False
            if len(run) >= 4:
                window = run[abs(run - center) <= 9]
                values = brightness[row, window].astype(float)
                peak, baseline = values.max(), np.percentile(values, 25)
                if peak - baseline >= 24:
                    ridge = window[values >= peak - max(12, (peak - baseline) * 0.20)]
                    ridges = np.split(ridge, np.flatnonzero(np.diff(ridge) > 1) + 1)
                    located = np.median(min(ridges, key=lambda part: abs(np.median(part) - center)))
                    center += float(np.clip(located - center, -5, 5))
                    supported = True
            track.append((row, center, supported))
    return tracks


def mask_centerlines(mask, paint=None):
    """Trace one open polyline per sufficiently long connected marking."""
    count, components, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    minimum_length = max(10, int(min(mask.shape) * 0.025))
    for index in range(1, count):
        x, y, width, height, area = stats[index]
        if area < 8 or max(width, height) < minimum_length:
            continue
        crop = components[y:y + height, x:x + width] == index
        horizontal = width > height
        brightness = paint[y:y + height, x:x + width] if paint is not None else None
        if horizontal:
            crop = crop.T
            if brightness is not None:
                brightness = brightness.T
        tracks = (track_paint_centers(crop, brightness) if brightness is not None else
                  [[(row, np.median(np.flatnonzero(crop[row])), False)
                    for row in np.flatnonzero(crop.any(axis=1))]])
        for track in tracks:
            if len(track) < 2 or track[-1][0] - track[0][0] < minimum_length - 1:
                continue
            samples = np.asarray(track, dtype=np.float32)
            supported = np.flatnonzero(samples[:, 2])
            if len(supported) >= max(6, len(samples) * 0.42) and supported[-1] - supported[0] >= 8:
                samples = samples[supported[0]:supported[-1] + 1].copy()
            if brightness is not None and len(samples) >= 5:
                local = np.lib.stride_tricks.sliding_window_view(samples[:, 1], 5)
                center = samples[2:-2, 1]
                center += np.clip(np.median(local, axis=1) - center, -1, 1)
            points = samples[:, :2] if horizontal else samples[:, [1, 0]]
            points = points + np.array([x, y], dtype=np.float32)
            epsilon = 1.0 if paint is not None else max(1.5, min(mask.shape) * 0.003)
            line = cv2.approxPolyDP(points, epsilon, closed=False)
            if len(line) >= 2:
                yield line.reshape(-1).tolist()


def mask_polygons(mask):
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in sorted(contours, key=cv2.contourArea, reverse=True):
        if cv2.contourArea(contour) < 16:
            continue
        polygon = cv2.approxPolyDP(contour, max(1, cv2.arcLength(contour, True) * 0.002), closed=True)
        if len(polygon) >= 3 and cv2.contourArea(polygon) > 0:
            yield polygon.reshape(-1).tolist()


def lane_profiles(lane_mask, camera, paint):
    """Group longitudinal fragments into one profile per painted boundary."""
    lines = [np.asarray(points).reshape(-1, 2) for points in mask_centerlines(lane_mask, paint)]
    extents = np.array([np.ptp(line, axis=0) for line in lines]).reshape(-1, 2)
    across_rows = camera not in LONGITUDINAL_CAMERAS and extents[:, 0].sum() > 1.3 * extents[:, 1].sum()
    axis = 0 if across_rows else 1
    longitudinal, lateral = lane_mask.shape[::-1] if across_rows else lane_mask.shape
    fragments = []
    for line in lines:
        order = np.argsort(line[:, axis])
        along, indexes = np.unique(line[order, axis], return_index=True)
        if np.ptp(along) >= max(8, longitudinal * 0.035):
            fragments.append(np.column_stack((along, line[order[indexes], 1 - axis])))

    fragments.sort(key=lambda line: line[0, 0])
    following, preceding = {}, {}
    tolerance = max(3.0, min(6.0, lateral * 0.005))
    for before_index, previous in enumerate(fragments):
        for after_index in range(before_index + 1, len(fragments)):
            fragment = fragments[after_index]
            gap = fragment[0, 0] - previous[-1, 0]
            if gap > longitudinal * 0.15:
                break
            if gap < max(2, longitudinal * 0.008):
                continue
            slope = (previous[-1, 1] - previous[0, 1]) / np.ptp(previous[:, 0])
            next_slope = (fragment[-1, 1] - fragment[0, 1]) / np.ptp(fragment[:, 0])
            offset = fragment[0, 1] - previous[-1, 1]
            error = max(abs(offset - slope * gap), abs(offset - next_slope * gap))
            if abs(slope - next_slope) <= 0.30 and error <= tolerance + gap * 0.035:
                score = error + gap * 0.04
                following.setdefault(before_index, []).append((score, after_index))
                preceding.setdefault(after_index, []).append((score, before_index))

    def unambiguous(options):
        candidates = sorted(options)
        if candidates and (len(candidates) == 1 or candidates[1][0] - candidates[0][0] > 2):
            return candidates[0][1]
        return None

    links = {}
    for before_index, options in following.items():
        after_index = unambiguous(options)
        if after_index is not None and unambiguous(preceding[after_index]) == before_index:
            links[before_index] = after_index
    linked = set(links.values())
    groups = []
    for index, fragment in enumerate(fragments):
        if index in linked:
            continue
        parts = [fragment]
        while index in links:
            index = links[index]
            parts.append(fragments[index])
        groups.append(parts)
    return groups, across_rows


def trace_at(trace, rows):
    """Interpolate along observed samples and extrapolate using the local endpoint slope."""
    along, across = trace.T
    values = np.interp(rows, along, across)
    for index, neighbor, outside in ((0, 1, rows < along[0]), (-1, -2, rows > along[-1])):
        slope = (across[index] - across[neighbor]) / (along[index] - along[neighbor])
        values[outside] = across[index] + (rows[outside] - along[index]) * np.clip(slope, -2.0, 2.0)
    return values


def marking_color(hsv, lane_mask, parts, across_rows):
    region = np.zeros_like(lane_mask, dtype=np.uint8)
    for part in parts:
        points = part if across_rows else part[:, ::-1]
        cv2.polylines(region, [points.round().astype(np.int32)], False, 1,
                      thickness=max(3, round(min(region.shape) * 0.009)))
    pixels = hsv[(region != 0) & (lane_mask != 0)]
    if len(pixels) < 6:
        return "other"
    pixels = pixels[pixels[:, 2] >= max(90, np.percentile(pixels[:, 2], 60))]
    hue, saturation, value = pixels.T
    if len(pixels) and np.mean((hue >= 13) & (hue <= 39) & (saturation >= 70)) >= 0.45:
        return "yellow"
    if len(pixels) and np.mean((saturation <= 65) & (value >= 155)) >= 0.5:
        return "white"
    return "other"


def road_lanes(image, masks, camera=None, occluders=(), crosswalks=()):
    """Return lane markings with attributes plus independently clipped drivable corridors."""
    lane_mask = masks["lane"]
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    groups, across_rows = lane_profiles(lane_mask, camera, hsv[:, :, 2])
    road = (masks["drivable"].T if across_rows else masks["drivable"]) != 0
    longitudinal, lateral = road.shape
    crossing_mask = np.zeros_like(lane_mask)
    if crosswalks:
        for polygon in crosswalks:
            cv2.fillPoly(crossing_mask, [np.asarray(polygon).reshape(-1, 2).round().astype(np.int32)], 1)

    markings = []
    for parts in groups:
        if crosswalks:
            trace_mask = np.zeros_like(lane_mask)
            lines = [part if across_rows else part[:, ::-1] for part in parts]
            cv2.polylines(trace_mask, [line.round().astype(np.int32) for line in lines], False, 1)
            if np.count_nonzero(trace_mask & crossing_mask) >= 0.65 * np.count_nonzero(trace_mask):
                continue
        blocked = []
        for before, after in zip(parts, parts[1:]):
            samples = np.linspace(before[-1], after[0], 11)[1:-1]
            x, y = (samples if across_rows else samples[:, ::-1]).T
            blocked.append(any(np.count_nonzero((x >= a) & (x <= c) & (y >= b) & (y <= d)) >= 5
                               for a, b, c, d in occluders))
        markings.append((np.concatenate(parts), {
            "style": "dashed" if any(not gap for gap in blocked) else "solid",
            "color": marking_color(hsv, lane_mask, parts, across_rows),
            "kind": "single", "position": "other", "occluded": any(blocked),
        }))

    # Double paint represents one divider for the drivable regions, while each
    # visible stroke keeps its own CVAT polyline and observed endpoints.
    dividers = []
    paired = set()
    for index, (trace, attrs) in enumerate(markings):
        if index in paired:
            continue
        best = None
        for other_index in range(index + 1, len(markings)):
            if other_index in paired:
                continue
            other, other_attrs = markings[other_index]
            if attrs["color"] == "other" or attrs["color"] != other_attrs["color"]:
                continue
            start, stop = max(trace[0, 0], other[0, 0]), min(trace[-1, 0], other[-1, 0])
            if stop - start < max(longitudinal * 0.08, 0.65 * min(np.ptp(trace[:, 0]), np.ptp(other[:, 0]))):
                continue
            rows = np.linspace(start, stop, 16)
            delta = trace_at(trace, rows) - trace_at(other, rows)
            spacing = float(np.median(abs(delta)))
            if (np.all(delta >= 2) or np.all(delta <= -2)) and np.max(abs(delta)) <= max(8, lateral * 0.018):
                if best is None or spacing < best[0]:
                    best = spacing, other_index, other, other_attrs
        if best is not None:
            _, other_index, other, other_attrs = best
            paired.add(other_index)
            samples = np.unique(np.concatenate((trace[:, 0], other[:, 0])))
            attrs["kind"] = "double"
            other_attrs["kind"] = "double"
            dividers.append(np.column_stack((samples, (trace_at(trace, samples) + trace_at(other, samples)) / 2)))
        else:
            dividers.append(trace)

    road_rows = np.flatnonzero(road.any(axis=1))
    if camera in LONGITUDINAL_CAMERAS and len(road_rows):
        reference = float(np.percentile(road_rows, 90))
        left, right = [], []
        for trace, attrs in markings:
            if trace[0, 0] <= reference <= trace[-1, 0] + longitudinal * 0.12:
                cross = trace_at(trace, np.array([reference]))[0] - (lateral - 1) / 2
                if abs(cross) >= lateral * 0.012:
                    (left if cross < 0 else right).append((abs(cross), attrs))
        for side, samples in (("L", left), ("R", right)):
            for rank, (_, attrs) in enumerate(sorted(samples, key=lambda sample: sample[0])[:2], 1):
                attrs["position"] = f"{side}{rank}"

    lanes = []
    for trace, attrs in markings:
        points = trace if across_rows else trace[:, ::-1]
        points = cv2.approxPolyDP(np.asarray(points, dtype=np.float32), 2.9, closed=False).reshape(-1, 2)
        if across_rows:
            # Side views show the vehicle along the lower part of the raw image.
            ego = np.array([image.shape[1] * 0.5, image.shape[0]])
            if np.linalg.norm(points[-1] - ego) < np.linalg.norm(points[0] - ego):
                points = points[::-1]
        else:
            points = points[::-1]
        lanes.append((points.reshape(-1).tolist(), attrs))
    corridors = lane_corridors(road, dividers, camera)
    if across_rows:
        corridors = [(np.asarray(points).reshape(-1, 2)[:, ::-1].reshape(-1).tolist(), attrs)
                     for points, attrs in corridors]
    return lanes, corridors


def lane_corridors(road, boundaries, camera):
    height, width = road.shape
    margin = max(3, round(width * 0.025))
    if width <= 2 * margin:
        return []
    dividers = []
    for trace in boundaries:
        if np.ptp(trace[:, 0]) < height * 0.10:
            continue
        rows = np.arange(int(np.ceil(trace[0, 0])), int(np.floor(trace[-1, 0])) + 1)
        columns = trace_at(trace, rows).round().astype(int)
        columns = np.clip(columns, margin, width - margin - 1)
        inside = road[rows, columns - margin] & road[rows, columns + margin]
        if np.count_nonzero(inside) >= max(6, 0.30 * len(rows)):
            dividers.append(trace)
    if not dividers:
        return []

    extension = round(height * 0.14)
    start = max(0, max(int(trace[0, 0]) for trace in dividers) - extension)
    stop = min(height, min(int(trace[-1, 0]) for trace in dividers) + extension + 1)
    if stop - start < max(8, height * 0.07):
        return []
    rows = np.arange(start, stop)
    cuts = sorted((trace_at(trace, rows) for trace in dividers), key=np.median)
    valid_rows = np.all(np.diff(cuts, axis=0) >= margin, axis=0)
    corridor_ids = np.zeros((height, width), dtype=np.int32)
    columns = np.arange(width)[None, :]
    for cut in cuts:
        corridor_ids[start:stop] += columns >= cut[:, None]
    valid_road = np.zeros_like(road)
    valid_road[start:stop] = road[start:stop] & valid_rows[:, None]
    ego_id = None
    reference_rows = np.flatnonzero(valid_road[:, width // 2])
    if camera in FRONT_CAMERAS and len(reference_rows):
        y = reference_rows[-1]
        if y >= stop - max(3, round((stop - start) * 0.20)):
            if all(abs(cut[y - start] - width // 2) >= margin for cut in cuts):
                ego_id = corridor_ids[y, width // 2]

    corridors = []
    minimum_area = max(24, np.count_nonzero(valid_road) * 0.025)
    for index in range(len(cuts) + 1):
        mask = valid_road & (corridor_ids == index)
        polygon = next(mask_polygons(mask), None) if np.count_nonzero(mask) >= minimum_area else None
        if polygon is not None:
            area_type = None if ego_id is None else ("direct" if ego_id == index else "alternative")
            corridors.append((polygon, {"area_type": area_type}))
    return corridors


def road_vocabulary(model_names, requested_labels):
    aliases = {
        alias: label
        for label, names in ROAD_OBJECT_NAMES.items()
        if label in requested_labels
        for alias in names
    }
    return {
        index: aliases[normalized]
        for index, name in model_names.items()
        if (normalized := name.lower().replace("_", " ").strip()) in aliases
    }


def traffic_windows(width, height):
    """Overlap windows so small signs at internal tile edges are visible elsewhere."""
    if min(width, height) < 480:
        return
    tile_width, tile_height = round(width * 0.62), round(height * 0.62)
    for x in (0, width - tile_width):
        for y in (0, height - tile_height):
            yield x, y, x + tile_width, y + tile_height


def predict_road_objects(image, labels, conf, iou, imgsz):
    model = load_road_objects()
    class_to_label = road_vocabulary(model.names, labels)
    if not class_to_label:
        return [], set()
    objects = []
    controls = {index: name for index, name in class_to_label.items() if name in TRAFFIC_CONTROLS}
    height, width = image.shape[:2]
    full_frame = (0, 0, width, height)
    passes = [(full_frame, min(imgsz, 960), conf, class_to_label)]
    if controls:
        passes.append((full_frame, 1280, max(0.12, conf * 0.8), controls))
        passes.extend((window, 960, max(0.18, conf * 0.85), controls)
                      for window in traffic_windows(width, height))
    for (x1, y1, x2, y2), size, cutoff, class_map in passes:
        with_masks = any(name not in TRAFFIC_CONTROLS for name in class_map.values())
        result = model.predict(source=image[y1:y2, x1:x2], conf=cutoff, iou=iou, imgsz=size,
                               classes=list(class_map), retina_masks=with_masks, verbose=False)[0]
        masks = result.masks.data.cpu().numpy() if with_masks and result.masks is not None else ()
        for index, (class_id, box, score) in enumerate(detection_rows(result)):
            name = class_map.get(class_id)
            if name in TRAFFIC_CONTROLS:
                a, b, c, d = box
                if ((x1 > 0 and a < 2) or (y1 > 0 and b < 2) or
                    (x2 < width and c > x2 - x1 - 2) or (y2 < height and d > y2 - y1 - 2)):
                    continue
                objects.append((name, [a + x1, b + y1, c + x1, d + y1], score,
                                model.names[class_id].lower().replace("_", " ")))
            elif name is not None and index < len(masks):
                geometry = mask_centerlines if ROAD_GEOMETRY[name] == "polyline" else mask_polygons
                objects.extend((name, points, score) for points in geometry(masks[index]))
    return objects, set(class_to_label.values())


def detection_rows(result):
    return zip(result.boxes.cls.int().cpu().tolist(), result.boxes.xyxy.cpu().tolist(),
               result.boxes.conf.cpu().tolist())


def predict_coco_road_objects(image, labels, detector, conf, iou, find_occluders):
    class_to_label = {index: label for index, label in ((9, "traffic_light"), (11, "traffic_sign"))
                      if label in labels}
    occluder_classes = {0, 1, 2, 3, 5, 7} if find_occluders else set()
    result = detector.predict(source=image, conf=max(0.10, conf * 0.65), iou=iou,
                              imgsz=1280 if labels else 960,
                              classes=sorted(class_to_label.keys() | occluder_classes), verbose=False)[0]
    controls, occluders = [], []
    for index, box, score in detection_rows(result):
        if index in class_to_label:
            controls.append((class_to_label[index], box, score, "stop sign" if index == 11 else "traffic light"))
        elif index in occluder_classes and score >= 0.35:
            occluders.append(box)
    return controls, occluders


def traffic_boxes(candidates, width, height):
    """Apply the Road v1.0 size floor and merge boxes proposed at multiple scales."""
    kept = []
    for name, box, score, category in sorted(candidates, key=lambda item: item[2], reverse=True):
        x1, y1, x2, y2 = np.clip(box, 0, [width, height, width, height]).tolist()
        area = (x2 - x1) * (y2 - y1)
        if y2 - y1 < 8 or x2 - x1 < 2:
            continue
        for kept_index, (same_name, (a, b, c, d), best_score, best_category) in enumerate(kept):
            if name != same_name:
                continue
            overlap = max(0, min(x2, c) - max(x1, a)) * max(0, min(y2, d) - max(y1, b))
            other_area = (c - a) * (d - b)
            if overlap / (area + other_area - overlap) >= 0.45 or (
                overlap / min(area, other_area) >= 0.85 and min(area, other_area) >= 0.45 * max(area, other_area)
            ):
                if name == "traffic_sign" and category in SIGN_GROUP_BY_CLASS and best_category not in SIGN_GROUP_BY_CLASS:
                    kept[kept_index] = (same_name, [a, b, c, d], best_score, category)
                break
        else:
            kept.append((name, [x1, y1, x2, y2], score, category))
    return kept


def signal_lens_candidates(crop):
    """Find compact light sources that stand out from their own housing."""
    blue, green, red = cv2.split(crop.astype(np.int16))
    value = crop.max(axis=2)
    height, width = value.shape
    upper_value = np.percentile(value, 95)
    bright_core = max(0, upper_value - 78)
    # A saturated green lamp can illuminate half the casing. Keep its core
    # so the connected-component size check does not reject the visible lamp.
    green_floor = upper_value - 34 if upper_value >= 220 else 105
    colors = {
        "red": (red >= 88) & (red - green >= 28) & (red - blue >= 19) & ((red >= 180) | (green <= 0.73 * red)),
        "yellow": (red >= 152) & (green >= 114) & (green >= 0.67 * red) &
                  (red >= green - 4) & (green - blue >= 30),
        "green": (green >= green_floor) & (
            ((green - red >= 25) & (green - blue >= 10)) |
            ((green >= 210) & (green - red >= 12) & (green - blue >= 3))
        ),
    }
    proposals = []
    for color, mask in colors.items():
        _, components, stats, centers = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
        for index, (x, y, w, h, area) in enumerate(stats[1:], 1):
            if not max(2, value.size * 0.004) <= area <= value.size * 0.30:
                continue
            if min(w, h) / max(w, h) < 0.32 or area / (w * h) < 0.40:
                continue
            cx, cy = centers[index]
            across, span = (cx, width) if height >= width else (cy, height)
            if not 0.11 * span <= across <= 0.89 * span:
                continue
            pad = max(2, min(w, h))
            region = np.s_[max(0, y - pad):min(height, y + h + pad),
                           max(0, x - pad):min(width, x + w + pad)]
            surrounding = value[region][components[region] != index]
            if not surrounding.size:
                continue
            peak = np.percentile(value[components == index], 80)
            contrast = peak - np.median(surrounding)
            if peak >= bright_core and contrast >= (57 if color == "yellow" else 34):
                strength = contrast + 0.25 * peak + min(15, np.sqrt(area) * 2)
                proposals.append((strength, color, across, span, w, h))
    return sorted(proposals, reverse=True)


def traffic_light_view(crop):
    if crop.shape[0] < 3 or crop.shape[1] < 3:
        return "unknown", None
    candidates = signal_lens_candidates(crop)
    if candidates:
        if len(candidates) > 1 and candidates[0][0] - candidates[1][0] < 16:
            return "unknown", None
        _, color, center, span, lens_width, lens_height = candidates[0]
        cross, along = ((lens_width, lens_height) if crop.shape[0] >= crop.shape[1]
                        else (lens_height, lens_width))
        offset = abs(center / span - 0.5)
        if along >= 3 and cross / along <= 0.65 and offset >= 0.15:
            return color, "side"
        if cross >= 2 and along >= 2 and offset <= 0.25 and 0.68 <= cross / along <= 1.65:
            return color, "front"
        return color, None

    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    if gray.shape[1] > gray.shape[0]:
        gray = gray.T.copy()
    length, width = gray.shape
    if width < 12 or length < width * 1.45:
        return "unknown", None

    blurred = cv2.medianBlur(gray, 3)
    circles = cv2.HoughCircles(blurred, cv2.HOUGH_GRADIENT, dp=1, minDist=max(6, width * 0.6),
                               param1=65, param2=max(8, int(width * 0.38)),
                               minRadius=max(2, int(width * 0.14)), maxRadius=max(3, int(width * 0.42)))
    if circles is not None:
        x, y, radius = circles[0].T
        valid = (x >= radius) & (x <= width - radius) & (y >= radius) & (y <= length - radius)
        row, column = np.ogrid[:length, :width]
        apertures = []
        for cx, cy, r in zip(x[valid], y[valid], radius[valid]):
            distance = np.hypot(row - cy, column - cx)
            core = gray[distance <= r * 0.6]
            rim = gray[(distance >= r * 0.78) & (distance <= r * 1.15)]
            if core.size and rim.size and np.median(rim) - np.median(core) >= 15:
                apertures.append(cx)
        if len(apertures) >= 2 and np.ptp(apertures) <= width * 0.17:
            offset = abs(float(np.mean(apertures)) / width - 0.5)
            if offset > 0.21:
                return "unknown", "side"
            if np.percentile(gray, 94) < 190:
                return "off", "front"
            return "unknown", "front"

    # A rear casing has a dark, uninterrupted plate between two visible edges.
    interior = gray[length // 5:4 * length // 5, width // 4:3 * width // 4]
    left = gray[length // 5:4 * length // 5, :max(1, width // 7)]
    right = gray[length // 5:4 * length // 5, -max(1, width // 7):]
    mid = np.median(interior, axis=1)
    edge_contrast = np.minimum(np.median(left, axis=1), np.median(right, axis=1)) - mid
    if (width >= 15 and np.median(interior) <= 100 and
        np.percentile(interior, 90) - np.percentile(interior, 10) <= 25 and
        np.mean(edge_contrast >= 25) >= 0.64):
        return "unknown", "back"
    return "unknown", None


def traffic_attributes(image, name, box, camera, category):
    height, width = image.shape[:2]
    x1, y1, x2, y2 = box
    radius = np.hypot((x1 + x2 - width) / 2, (y1 + y2 - height) / 2)
    edge = camera.startswith("fisheye_") and radius > width * 0.4 if camera else None
    attrs = {"facing": None, "edge_zone": None if edge is None else str(bool(edge)).lower()}
    if name == "traffic_light":
        crop = image[int(y1):int(np.ceil(y2)), int(x1):int(np.ceil(x2))]
        attrs["color"], attrs["facing"] = traffic_light_view(crop)
        attrs["type"] = {"pedestrian signal": "pedestrian", "flashing beacon": "beacon"}.get(category)
    else:
        attrs["group"] = SIGN_GROUP_BY_CLASS.get(category)
    return attrs
