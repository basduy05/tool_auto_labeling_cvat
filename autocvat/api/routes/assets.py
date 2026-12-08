"""api.routes.assets: legacy-compatible services with explicit shared runtime injection.

No exec or copied module globals: bind(runtime) returns the same public callables.
Cross-service calls resolve through runtime so existing server monkeypatches remain valid.
"""

def bind(_autocvat):
    @_autocvat.app.get("/coco_classes")
    def get_coco_classes():
        return {
            "classes": [{"id": i, "name": name} for i, name in enumerate(_autocvat.COCO_CLASSES)]
        }

    @_autocvat.app.get("/widget.js")
    @_autocvat.app.head("/widget.js")
    def get_widget_script():
        snippet_path = _autocvat.os.path.join(_autocvat.os.path.dirname(_autocvat.__file__), "web_client", "devtools_snippet.js")
        if _autocvat.os.path.exists(snippet_path):
            return _autocvat.FileResponse(
                snippet_path,
                media_type="application/javascript",
                headers={
                    "Cache-Control": "no-cache, no-store, must-revalidate",
                    "Pragma": "no-cache",
                    "Expires": "0"
                }
            )
        raise _autocvat.HTTPException(status_code=404, detail="Widget script not found on server")

    @_autocvat.app.get("/autocvat.user.js")
    @_autocvat.app.get("/widget.user.js")
    def get_userscript():
        user_script_path = _autocvat.os.path.join(_autocvat.os.path.dirname(_autocvat.__file__), "web_client", "autocvat_widget.user.js")
        if _autocvat.os.path.exists(user_script_path):
            return _autocvat.FileResponse(
                user_script_path,
                media_type="application/javascript",
                headers={
                    "Cache-Control": "no-cache, no-store, must-revalidate",
                    "Pragma": "no-cache",
                    "Expires": "0"
                }
            )
        raise _autocvat.HTTPException(status_code=404, detail="Userscript not found on server")

    return {
        "get_coco_classes": get_coco_classes,
        "get_widget_script": get_widget_script,
        "get_userscript": get_userscript,
    }
