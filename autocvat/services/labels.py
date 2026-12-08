"""BBox label resolution: explicit IDs, exact normalized names, then exact aliases."""


def bind(_autocvat):
    def normalize_text_key(text: str) -> str:
        if not text:
            return ''
        value = _autocvat.unicodedata.normalize('NFKD', str(text))
        value = ''.join(c for c in value if not _autocvat.unicodedata.combining(c))
        value = value.replace('đ', 'd').replace('Đ', 'd')
        return ''.join(c.lower() for c in value if c.isalnum())

    def box_iou(first, second) -> float:
        intersection = max(0.0, min(first[2], second[2]) - max(first[0], second[0])) * max(0.0, min(first[3], second[3]) - max(first[1], second[1]))
        first_area = max(0.0, first[2]-first[0]) * max(0.0, first[3]-first[1])
        second_area = max(0.0, second[2]-second[0]) * max(0.0, second[3]-second[1])
        union = first_area + second_area - intersection
        return intersection / union if union > 0 else 0.0

    def resolve_cvat_label_id(detected_name: str, cls_id: int, parsed_mapping: _autocvat.Dict[int, int],
                              name_to_cvat_id: _autocvat.Dict[str, int], is_coco: bool = True) -> _autocvat.Optional[int]:
        # An explicit user mapping is authoritative for every detector family.
        if cls_id in parsed_mapping:
            return parsed_mapping[cls_id]
        if not name_to_cvat_id:
            return cls_id + 1 if not parsed_mapping else None
        detected = normalize_text_key(detected_name)
        if not detected:
            return None
        exact = {cid for name, cid in name_to_cvat_id.items() if normalize_text_key(name) == detected}
        if exact:
            return next(iter(exact)) if len(exact) == 1 else None
        candidates = set()
        for canonical, aliases in _autocvat.SYNONYM_GROUPS.items():
            names = {normalize_text_key(name) for name in [canonical, *aliases]}
            if detected in names:
                candidates.update(cid for name, cid in name_to_cvat_id.items() if normalize_text_key(name) in names)
        # Never use substring guesses, vehicle substitutions or ambiguous aliases.
        return next(iter(candidates)) if len(candidates) == 1 else None

    return {'normalize_text_key': normalize_text_key, 'box_iou': box_iou,
            'resolve_cvat_label_id': resolve_cvat_label_id}
