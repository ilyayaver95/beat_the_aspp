"""
api/py/[...path].py
===================
Vercel entrypoint for the portfolio API. The implementation lives in
services/api_app.py; this file exists purely for its NAME.

Vercel's filesystem router maps a function file to the path it sits at.
A plain api/index.py is therefore reachable only at the exact path
/api/index — every sub-path (/api/index/health) misses it and falls
through to the Next.js 404 handler, which is exactly what happened.

The catch-all filename claims the whole /api/py/* space and hands the
ASGI app the ORIGINAL request path, so FastAPI's own routes match with
no rewrite involved. Routing rewrites were tried first and do not work
here: Vercel resolves internal rewrites on the destination path, so the
sub-path is lost before FastAPI ever sees it.
"""

import os
import sys

# repo root: api/py/[...path].py -> api/py -> api -> repo
sys.path.insert(
    0,
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
)

from services.api_app import app  # noqa: E402,F401
