"""commit_commande_externe doit auto-créer/lier le Tiers depuis extracted_fields."""
from __future__ import annotations

import asyncio


def _commit_with_tiers_nom(monkeypatch, nom_to_extract: str, doc_type: str = "commande_externe"):
    from backend import db, config
    from backend.ingest import commande_externe
    from backend.models import (
        CommitCommandeExternePayload,
        DocumentFieldsPayload,
        ItemPayload,
    )

    db.init_db()

    extracted = {
        "doc_type_detected": doc_type,
        "tiers": {"nom": nom_to_extract, "type": "marketplace", "pays": "CN"},
        "items_candidats": [{"designation": "X", "qty": 1}],
        "totaux": {"ht": 10.0, "tva": 2.0, "ttc": 12.0, "devise": "EUR"},
        "raw_text_resume": "test",
    }

    async def fake(*a, **k):
        return {"openrouter_gemini": {
            "ok": True, "response_json": extracted,
            "raw_text": "{}", "error": None, "duration_ms": 100,
        }}
    monkeypatch.setattr(commande_externe, "run_all_routes", fake)

    img_rel = "documents/2026/05/test.png"
    img_abs = config.FILES_DIR / img_rel
    img_abs.parent.mkdir(parents=True, exist_ok=True)
    img_abs.write_bytes(b"\x89PNG\r\n\x1a\n")  # marker minimal

    staged = asyncio.run(commande_externe.stage_extraction(img_abs, doc_type, img_rel))
    payload = CommitCommandeExternePayload(
        document=DocumentFieldsPayload(type=doc_type, extracted_fields=extracted),
        items=[ItemPayload(designation="X", qty=1, photo_inherit=False)],
    )
    return commande_externe.commit_commande_externe(staged["document_id"], payload)


def test_commit_creates_tiers_fournisseur(monkeypatch):
    from backend import db
    result = _commit_with_tiers_nom(monkeypatch, "AliExpress")
    doc = db.document_get(result.document_id)
    assert doc["tiers_id"] is not None
    tiers = db.tiers_get(doc["tiers_id"])
    assert tiers["nom"] == "AliExpress"
    assert tiers["role"] == "fournisseur"  # commande_externe → fournisseur
    assert tiers["type"] == "marketplace"


def test_second_commit_reuses_tiers(monkeypatch):
    from backend import db
    r1 = _commit_with_tiers_nom(monkeypatch, "AliExpress")
    r2 = _commit_with_tiers_nom(monkeypatch, "AliExpress")
    doc1 = db.document_get(r1.document_id)
    doc2 = db.document_get(r2.document_id)
    # Même Tiers réutilisé
    assert doc1["tiers_id"] == doc2["tiers_id"]
    # Et un seul Tiers existe
    fournisseurs = db.tiers_list(role="fournisseur")
    assert len([t for t in fournisseurs if t["nom"] == "AliExpress"]) == 1


def test_commit_facture_emise_creates_client_tiers(monkeypatch):
    from backend import db
    result = _commit_with_tiers_nom(monkeypatch, "Mon Client SARL", doc_type="facture_emise")
    doc = db.document_get(result.document_id)
    tiers = db.tiers_get(doc["tiers_id"])
    assert tiers["role"] == "client"
