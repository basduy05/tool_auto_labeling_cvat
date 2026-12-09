"""api.routes.system: legacy-compatible services with explicit shared runtime injection.

No exec or copied module globals: bind(runtime) returns the same public callables.
Cross-service calls resolve through runtime so existing server monkeypatches remain valid.
"""

def bind(_autocvat):
    @_autocvat.app.middleware("http")
    async def add_pna_header(request, call_next):
        if request.method == "OPTIONS":
            response = await call_next(request)
            response.headers["Access-Control-Allow-Private-Network"] = "true"
            return response
        response = await call_next(request)
        response.headers["Access-Control-Allow-Private-Network"] = "true"
        return response

    @_autocvat.app.get("/")
    @_autocvat.app.get("/health")
    @_autocvat.app.get("/status")
    def health_check():
        """Health check endpoint with hardware details and installed vs catalog models."""
        device = "cuda:0" if _autocvat.torch.cuda.is_available() else "cpu"
        device_name = _autocvat.torch.cuda.get_device_name(0) if _autocvat.torch.cuda.is_available() else "CPU"
        base_dir = _autocvat.os.path.dirname(_autocvat.os.path.abspath(_autocvat.__file__))
        installed = _autocvat.get_installed_models()
        available = _autocvat.get_available_models()
        catalog = _autocvat.get_model_catalog()
        return {
            "status": "online",
            "profile": _autocvat.PROFILE_NAME,
            "features": _autocvat.features(_autocvat.PROFILE_NAME),
            "service": f"{_autocvat.app.title} v{_autocvat.app.version}",
            "version": _autocvat.app.version,
            "device": device,
            "device_name": device_name,
            "installed_models": installed,
            "available_models": available,
            "model_catalog": catalog,
            "model_titles": {item["name"]: item["title"] for item in catalog if item.get("title")},
            "loaded_models": [k for k in _autocvat.MODEL_CACHE.keys() if not _autocvat.os.path.isabs(k)],
            "project_dir": _autocvat.os.path.abspath(base_dir)
        }

    @_autocvat.app.post("/shutdown")
    def shutdown_server():
        """Gracefully shutdown the server process."""
        def kill_soon():
            _autocvat.time.sleep(0.5)
            _autocvat.os._exit(0)
        import threading
        threading.Thread(target=kill_soon).start()
        return {"status": "shutting_down", "message": "AutoCVAT Server is shutting down."}

    return {
        "add_pna_header": add_pna_header,
        "health_check": health_check,
        "shutdown_server": shutdown_server,
    }
