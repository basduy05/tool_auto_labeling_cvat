"""api.routes.mining: legacy-compatible services with explicit shared runtime injection.

No exec or copied module globals: bind(runtime) returns the same public callables.
Cross-service calls resolve through runtime so existing server monkeypatches remain valid.
"""

def bind(_autocvat):

    @_autocvat.app.post("/m31/mining/check_split_leakage")
    async def m31_mining_check_split_leakage(request: _autocvat.Request):
        """Verify Slide 17 Grouped Split & Cross-Split Near-Duplicate Anti-Leakage Gate."""
        from m31_core.embedding_mining import check_grouped_split_leakage

        try:
            body = await request.json()
        except Exception:
            raise _autocvat.HTTPException(status_code=400, detail="Invalid JSON payload.")
        records = body.get("records")
        if not isinstance(records, list) or not records:
            raise _autocvat.HTTPException(status_code=422, detail="Field 'records' must be a non-empty list.")
        res = check_grouped_split_leakage(
            records,
            cosine_thresh=float(body.get("cosine_thresh", 0.93)),
            dhash_hamming_thresh=int(body.get("dhash_hamming_thresh", 4)),
        )
        return {"status": "success", **res}


    return {
        "m31_mining_check_split_leakage": m31_mining_check_split_leakage,
    }
