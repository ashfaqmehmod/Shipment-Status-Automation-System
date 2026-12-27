"""Vercel Python ASGI entrypoint exposing FastAPI and serving the built Vite SPA."""

import sys
from pathlib import Path

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

_ROOT_DIR = Path(__file__).resolve().parent.parent
_BACKEND_DIR = _ROOT_DIR / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.main import app  # noqa: E402

# WHY: In Vercel FastAPI mode, all requests enter this ASGI app; serve the Vite build
# copied to `public/` during `buildCommand` so `/` and `/assets/*` load on the same origin.
_SPA_DIR = _ROOT_DIR / "public"
_SPA_ASSETS_DIR = _SPA_DIR / "assets"
if _SPA_ASSETS_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=str(_SPA_ASSETS_DIR)), name="spa_assets")


@app.get("/", include_in_schema=False)
def serve_spa_index() -> FileResponse:
    index_file = _SPA_DIR / "index.html"
    if not index_file.is_file():
        fallback = _ROOT_DIR / "frontend" / "dist" / "index.html"
        index_file = fallback
    return FileResponse(
        str(index_file),
        # WHY: Prevent browsers from caching stale index.html pointing at old hashed /assets/* files after a deploy.
        headers={"Cache-Control": "no-cache, must-revalidate"},
    )
