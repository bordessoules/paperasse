"""FastAPI app : sert l'UI + monte les routers /api/* et le static /files/*."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from . import config, db
from .routers import documents, dossiers, items, search, tiers


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="paperasse", version="0.1.0", lifespan=lifespan)

# CORS large : le POC est bind 127.0.0.1 par défaut, on ouvre pour pouvoir tester
# depuis le panel Claude preview ou autres origins. Restreindre en prod.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=False,
)

FRONTEND_DIR = config.PROJECT_ROOT / "frontend"


@app.get("/", response_class=HTMLResponse)
def index():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/api/stats")
def api_stats():
    return db.stats()


@app.get("/api/config")
def api_config():
    """Config publique consommée par le front (routes connues, plateformes, doc_types)."""
    return {
        "routes": [r["name"] for r in config.ROUTES],
        "plateformes": config.PLATEFORMES,
        "doc_types": config.DOC_TYPES,
    }


app.include_router(documents.router)
app.include_router(items.router)
app.include_router(search.router)
app.include_router(tiers.router)
app.include_router(dossiers.router)


# Static : frontend assets + uploaded files
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
app.mount("/files", StaticFiles(directory=str(config.FILES_DIR)), name="files")
