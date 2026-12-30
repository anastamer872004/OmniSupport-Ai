"""Single-container ASGI entrypoint serving FastAPI APIs and built Dashboard SPA."""

from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.main import create_app

STATIC_ROOT = Path("/app/static_frontend")
ASSETS_DIR = STATIC_ROOT / "assets"
INDEX_FILE = STATIC_ROOT / "index.html"
RESERVED_PREFIXES = ("api/", "docs", "redoc", "openapi.json", "metrics")

app = create_app()

if ASSETS_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="frontend-assets")


@app.get("/", include_in_schema=False)
async def serve_spa_root() -> FileResponse:
    """Serve the compiled Clinic Manager Dashboard entrypoint."""
    if not INDEX_FILE.is_file():
        raise HTTPException(status_code=404, detail="Frontend bundle not found.")
    return FileResponse(INDEX_FILE)


@app.get("/{full_path:path}", include_in_schema=False)
async def serve_spa_fallback(full_path: str) -> FileResponse:
    """Serve static files or fall back to index.html for client-side routes."""
    if full_path == "api" or full_path.startswith(RESERVED_PREFIXES):
        raise HTTPException(status_code=404, detail="Not Found")

    candidate = (STATIC_ROOT / full_path).resolve()
    if STATIC_ROOT.resolve() in candidate.parents and candidate.is_file():
        return FileResponse(candidate)

    if not INDEX_FILE.is_file():
        raise HTTPException(status_code=404, detail="Frontend bundle not found.")
    return FileResponse(INDEX_FILE)
