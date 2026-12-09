"""services.model_service: legacy-compatible services with explicit shared runtime injection.

No exec or copied module globals: bind(runtime) returns the same public callables.
Cross-service calls resolve through runtime so existing server monkeypatches remain valid.
"""

def bind(_autocvat):
    def get_available_models() -> _autocvat.List[str]:
        """Return sorted list of catalog + discovered .pt models (available entries)."""
        return [item["name"] for item in _autocvat.get_model_catalog()]

    def _catalog_names():
        extra = [name for name in _autocvat.detector_registry.file_names() if name not in _autocvat.DEFAULT_MODEL_CATALOG]
        return tuple(_autocvat.DEFAULT_MODEL_CATALOG) + tuple(extra)

    def get_installed_models() -> _autocvat.List[str]:
        """Return sorted list of .pt model weights actually installed on disk."""
        base_dir = _autocvat.Path(_autocvat.os.path.dirname(_autocvat.os.path.abspath(_autocvat.__file__)))
        return [name for name in _autocvat.get_installed_model_names(_catalog_names(), base_dir=base_dir)
                if _autocvat.is_bbox_model_name(name)]

    def get_model_catalog() -> _autocvat.List[_autocvat.Dict[str, _autocvat.Any]]:
        """Return full model catalog distinguishing installed vs not-installed models."""
        base_dir = _autocvat.Path(_autocvat.os.path.dirname(_autocvat.os.path.abspath(_autocvat.__file__)))
        registry = _autocvat.detector_registry.load_registry()
        items = []
        for item in _autocvat.inspect_model_catalog(_catalog_names(), base_dir=base_dir):
            if not _autocvat.is_bbox_model_name(item["name"]):
                continue
            entry = _autocvat.detector_registry.entry_for(item["name"], registry)
            if entry:
                item = {**item, "registry_id": entry["id"], "title": entry.get("title") or entry["id"],
                        "status": entry.get("status", "experimental"), "expected_sha256": entry["sha256"],
                        "default_imgsz": entry["imgsz"], "ace_profile": entry.get("ace_profile"),
                        "sha256_matches": item["sha256"] == entry["sha256"] if item["installed"] else None}
            items.append(item)
        return items

    def get_cached_model_identity(model_name: str) -> _autocvat.Dict[str, _autocvat.Any]:
        """Return last recorded ModelIdentity metadata for model_name if available."""
        return dict(_autocvat.MODEL_IDENTITY_CACHE.get(model_name, {}))

    def load_model_with_identity(
        model_name: str,
        *,
        strict: bool = False,
        expected_sha256: _autocvat.Optional[str] = None,
    ) -> tuple:
        """Resolve and load a BBox detector, returning (model_obj, identity_dict)."""
        _autocvat.require_model_feature(model_name)
        requested_name = model_name
        entry = _autocvat.detector_registry.entry_for(model_name)
        if entry:
            # Registered models load only with the exact registry checkpoint: no fallback, no other hash.
            if expected_sha256 and expected_sha256.strip().lower() != entry["sha256"]:
                raise _autocvat.ModelIdentityMismatchError(
                    f"'{model_name}' is registered with SHA-256 {entry['sha256']}, request asked for {expected_sha256}.")
            model_name, expected_sha256 = entry["file"], entry["sha256"]
        target_path, weights_sha, fallback_used = _autocvat.resolve_weights(
            model_name,
            allow_fallback=False,
            expected_sha256=expected_sha256,
        )
        resolved_name = target_path.name

        cache_key = str(target_path)
        if cache_key not in _autocvat.MODEL_CACHE:
            print(f"[AutoCVAT Server] Loading model: {target_path} (requested='{model_name}', strict={strict}) ...")
            model_obj = _autocvat.YOLO(str(target_path))
            _autocvat.require_model_feature(resolved_name, getattr(model_obj, "task", "detect"))
            _autocvat.MODEL_CACHE[cache_key] = model_obj

        model_obj = _autocvat.MODEL_CACHE[cache_key]
        _autocvat.require_model_feature(resolved_name, getattr(model_obj, "task", "detect"))
        if entry and entry.get("class_names"):
            names = _autocvat.extract_model_class_names(model_obj)
            got = [names.get(str(i)) for i in range(len(names))]
            if got != list(entry["class_names"]):
                raise _autocvat.ModelIdentityMismatchError(
                    f"'{model_name}' class names {got} differ from the registry {entry['class_names']}.")
        _autocvat.MODEL_CACHE[model_name] = model_obj
        identity = {
            "model_requested": requested_name,
            "model_resolved": resolved_name,
            "resolved_path": str(target_path),
            "weights_sha256": weights_sha,
            "fallback_used": fallback_used,
            "task": getattr(model_obj, "task", None),
            "class_names": _autocvat.extract_model_class_names(model_obj),
            "class_names_source": "model_weights_metadata",
            "registry_id": entry["id"] if entry else None,
            "default_imgsz": entry["imgsz"] if entry else _autocvat.detector_registry.LEGACY_DEFAULT_IMGSZ,
        }
        _autocvat.MODEL_IDENTITY_CACHE[model_name] = identity
        _autocvat.MODEL_IDENTITY_CACHE[resolved_name] = identity
        _autocvat.MODEL_IDENTITY_CACHE[requested_name] = identity
        _autocvat.MODEL_CACHE[requested_name] = model_obj
        print(f"[AutoCVAT Server] Model '{model_name}' -> '{resolved_name}' ({weights_sha[:12]}) ready.")
        return model_obj, identity

    def load_model(model_name: str, strict: bool = False, expected_sha256: _autocvat.Optional[str] = None):
        """Loads a YOLO or SAM model, searching local paths first, caching it in memory."""
        model_obj, _ = _autocvat.load_model_with_identity(
            model_name,
            strict=strict,
            expected_sha256=expected_sha256,
        )
        return model_obj

    return {
        "get_available_models": get_available_models,
        "get_installed_models": get_installed_models,
        "get_model_catalog": get_model_catalog,
        "get_cached_model_identity": get_cached_model_identity,
        "load_model_with_identity": load_model_with_identity,
        "load_model": load_model,
    }
