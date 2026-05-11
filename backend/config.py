"""Configuration centrale : env, routes LLM, paths."""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

# OpenRouter
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
MODEL_OPENROUTER_DEFAULT = os.getenv("MODEL_OPENROUTER_DEFAULT", "google/gemini-2.5-flash")

# LM Studio (local, optionnel)
LMSTUDIO_BASE_URL = os.getenv("LMSTUDIO_BASE_URL", "http://localhost:1234/v1")
MODEL_LMSTUDIO = os.getenv("MODEL_LMSTUDIO", "qwen/qwen3.6-35b-a3b")
LMSTUDIO_ENABLED = os.getenv("LMSTUDIO_ENABLED", "true").lower() in ("true", "1", "yes")

# Server
HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8001"))

# Paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "app.db"
FILES_DIR = DATA_DIR / "files"
DOCS_DIR = FILES_DIR / "documents"
ITEMS_DIR = FILES_DIR / "items"
for d in (DATA_DIR, FILES_DIR, DOCS_DIR, ITEMS_DIR):
    d.mkdir(parents=True, exist_ok=True)

# Owner hints — noms qui ne doivent JAMAIS apparaître en nom_tiers (sur un doc reçu)
OWNER_HINTS = [s.strip().lower() for s in os.getenv("OWNER_HINTS", "").split(",") if s.strip()]

# Routes LLM
ROUTES = [
    {
        "name": "openrouter_gemini",
        "model": MODEL_OPENROUTER_DEFAULT,
        "base_url": OPENROUTER_BASE_URL,
        "api_key": OPENROUTER_API_KEY,
    },
]
if LMSTUDIO_ENABLED:
    ROUTES.append({
        "name": "lmstudio_qwen",
        "model": MODEL_LMSTUDIO,
        "base_url": LMSTUDIO_BASE_URL,
        "api_key": "not-needed",
    })

# Types de documents reconnus
DOC_TYPES = [
    "auto",
    "commande_externe",
    "facture_recue",
    "facture_emise",
    "devis_recu",
    "devis_emis",
    "sourcing",
    "photo_objet",
    "ticket",
    "mail",
    "tracking",
    "autre",
]

# Plateformes reconnues (pour items)
PLATEFORMES = ["aliexpress", "amazon", "leboncoin", "ebay", "rakuten", "fnac", "darty", "cdiscount", "manomano", "autre"]
