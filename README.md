# paperasse

Outil paperasse multi-vertical pour TPE/PME/associations. Ingestion documents (factures, devis, commandes externes, photos), suivi des items qui voyagent (composants, matos, projets), gestion des dossiers (interventions, abonnements), tiers (clients/fournisseurs unifiés), devis émis avec impression.

**État** : POC, mono-instance, pas de login. Bind `127.0.0.1` par défaut.

## Stack

- **Backend** : FastAPI + SQLite (WAL, FTS5) + httpx async
- **Frontend** : 1 fichier HTML, Alpine.js + Tailwind CDN, zéro build, hash-routing
- **Vision LLM** : OpenRouter (gemini-flash-lite par défaut) + LM Studio local optionnel (Qwen 3.6 35B-A3B avec sampling thinking-general)
- **Stockage fichiers** : `data/files/`

## Schéma DB (10 tables + FTS5)

`tiers`, `dossier`, `item`, `item_photo`, `document`, `document_run`, `communication`, `dossier_item`, `document_item`, `abonnement` + 2 FTS5 (`item_fts`, `doc_fts`) + 6 triggers de synchro.

## Installation

```bash
python -m venv .venv
.venv\Scripts\activate           # Windows (PowerShell : .venv\Scripts\Activate.ps1)
pip install -e ".[dev]"
copy .env.example .env           # puis remplir OPENROUTER_API_KEY
```

## Lancer

```bash
run.bat
# ou : uvicorn backend.main:app --reload --host 127.0.0.1 --port 8001
```

UI : http://127.0.0.1:8001

## Fonctionnalités livrées

### Lot 1 — ingestion screenshot
- Drag-drop / Ctrl+V d'un screenshot (PNG/JPG/WebP) d'une commande en ligne.
- Extraction IA multi-route en parallèle (OpenRouter + LM Studio local optionnel).
- Éditeur split-screen image gauche / table multi-route droite, click-cell pour piocher, divergence highlight, coherence HT+TVA=TTC live.
- Commit → 1 Document `commande_externe` + N Items créés, photos héritées en option.
- Page Item detail avec photo, fiche éditable, documents liés.
- FTS5 plein-texte sur `item.texte_extrait` et `document.raw_text`.

### Lot 2 — Tiers + Dossier
- CRUD **Tiers** (clients/fournisseurs unifiés via `role`, type particulier/entreprise/marketplace).
- **Auto-création Tiers** au commit Document (find-or-create case-insensitive). Mapping role par doc_type : `commande_externe/facture_recue/devis_recu → fournisseur`, `facture_emise/devis_emis → client`. Promotion auto à `both` si conflit.
- CRUD **Dossier** d'intervention rattaché à un client, statut workflow (`ouvert → devis_envoye → accepte → facture → paye → cloture`).
- Page Dossier-detail avec picker FTS items pour rattacher des items consommés (qty + coût HT pré-rempli).

### Lot 3 — Devis émis
- Bouton « Générer devis pré-rempli » sur la page Dossier → crée un Document `devis_emis` avec 1 ligne par item consommé (cost price ; user ajuste la marge ensuite).
- Numérotation auto `DEV-{YYYY}-{NNNN}` (fonction générique `next_numero(prefix, annee)` réutilisable pour `FAC-` plus tard).
- Éditeur Document : table lignes éditable (description, qty, PU HT, taux TVA), recalcul live des totaux + `tva_par_taux`.
- **Impression** HTML A4 standalone (`/api/documents/{id}/print`) avec `window.print()` au load.
- Bouton « Marquer envoyé » → `validated=1` + dossier passe en `devis_envoye`.

## Scripts

```bash
# Rétro-applique l'auto-création Tiers aux Documents validés sans tiers_id
python -m scripts.backfill_tiers
```

## Tests

```bash
pytest
# 31 tests : schéma DB, FTS, extractors, ingest commande_externe, tiers,
# dossier, devis (pré-remplissage + numérotation + recalc + print HTML),
# auto-création Tiers au commit.
```

## Structure

```
backend/
├── main.py                   FastAPI app + CORS + lifespan + mount /api/*, /files/*, /static/*
├── config.py                 env, ROUTES, OWNER_HINTS, DOC_TYPES, PLATEFORMES
├── db.py                     schema 10 tables + FTS5 + 6 triggers + helpers CRUD
├── extractors.py             call_route + run_all_routes async (OpenRouter / LM Studio)
├── prompts/base.py           system_prompt unifié multi-doc + _DOC_TYPE_FRAGMENTS
├── sampling.py               presets sourcés par modèle (Qwen 3.6 thinking-general, HF docs)
├── coherence.py              HT+TVA=TTC, régime/devise checks
├── models.py                 Pydantic IO
├── ingest/
│   ├── commande_externe.py   stage_extraction + commit (auto-créa Tiers via _resolve_tiers_id)
│   └── devis.py              create_devis_from_dossier + update_document_with_recalc
└── routers/
    ├── documents.py          POST /upload, GET /{id}, /extract, /commit-*, PATCH, GET /print
    ├── items.py              GET, PATCH, /photos
    ├── tiers.py              CRUD tiers
    ├── dossiers.py           CRUD dossiers + items link/unlink + POST /devis
    └── search.py             FTS5 multi-kind

frontend/index.html           Alpine.js + Tailwind, 6 vues (#/inbox, #/items, #/items/<id>,
                              #/tiers, #/tiers/<id>, #/dossiers, #/dossiers/<id>,
                              #/documents/<id>/edit, #/search)

scripts/
├── backfill_tiers.py         re-applique l'auto-création Tiers aux Documents existants

tests/                        31 tests (Lot 1 + Lot 2/3)
data/
├── app.db                    SQLite WAL
└── files/
    ├── documents/<yyyy>/<mm>/<uuid>.<ext>
    └── items/<item_id>/<uuid>.<ext>
```

## Prochains lots envisagés

- Lot 4 : Factures émises et reçues via le même éditeur Document (toggle direction).
- Lot 5 : Communications (mail / WhatsApp / appel) + timeline Dossier.
- Lot 6 : Abonnements + cron rappel + draft à `prochaine_echeance`.
- Lot 7 : Export CSV + FEC pour comptable.
- Phase 2 : ingestion mail IMAP, OCR PDF (MinerU), consensus multi-route, multi-tenant.
