"""services.model_service: legacy-compatible services with explicit shared runtime injection.

No exec or copied module globals: bind(runtime) returns the same public callables.
Cross-service calls resolve through runtime so existing server monkeypatches remain valid.
"""

def bind(_autocvat):
    def get_available_models() -> _autocvat.List[str]:
        """Return sorted list of catalog + discovered .pt models (available entries)."""
        return [item["name"] for item in _autocvat.get_model_catalog()]

    def get_installed_models() -> _autocvat.List[str]:
        """Return sorted list of .pt model weights actually installed on disk."""
        base_dir = _autocvat.Path(_autocvat.os.path.dirname(_autocvat.os.path.abspath(_autocvat.__file__)))
        return [name for name in _autocvat.get_installed_model_names(_autocvat.DEFAULT_MODEL_CATALOG, base_dir=base_dir)
                if _autocvat.is_bbox_model_name(name)]

    def get_model_catalog() -> _autocvat.List[_autocvat.Dict[str, _autocvat.Any]]:
        """Return full model catalog distinguishing installed vs not-installed models."""
        base_dir = _autocvat.Path(_autocvat.os.path.dirname(_autocvat.os.path.abspath(_autocvat.__file__)))
        return [item for item in _autocvat.inspect_model_catalog(_autocvat.DEFAULT_MODEL_CATALOG, base_dir=base_dir)
                if _autocvat.is_bbox_model_name(item["name"])]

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
        _autocvat.MODEL_CACHE[model_name] = model_obj
        identity = {
            "model_requested": model_name,
            "model_resolved": resolved_name,
            "resolved_path": str(target_path),
            "weights_sha256": weights_sha,
            "fallback_used": fallback_used,
            "task": getattr(model_obj, "task", None),
            "class_names": _autocvat.extract_model_class_names(model_obj),
            "class_names_source": "model_weights_metadata",
        }
        _autocvat.MODEL_IDENTITY_CACHE[model_name] = identity
        _autocvat.MODEL_IDENTITY_CACHE[resolved_name] = identity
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
