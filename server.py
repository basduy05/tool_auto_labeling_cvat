"""Compatibility entrypoint for AutoCVAT; implementation: autocvat/api/app.py."""
import sys

if __name__ == "__main__":
    from autocvat.api.app import main
    main()
else:
    from autocvat.api import app as _runtime
    sys.modules[__name__] = _runtime
