"""Workflow Lot 1 : stage_extraction (LLM mocké) + commit_commande_externe.

Vérifie qu'un screenshot (mocké) → 1 Document `commande_externe` + N Items
recherchables, FK cohérent via document_item, et que photo_inherit duplique
le fichier dans data/files/items/<id>/."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from .fixtures.sample_aliexpress_response import ALIEXPRESS_RESPONSE


@pytest.fixture
def fake_image(tmp_path):
    p = tmp_path / "fake_aliexpress.png"
    # PNG 1×1 px valide minimum
    p.write_bytes(
        bytes.fromhex(
            "89504E470D0A1A0A0000000D49484452000000010000000108060000001F15C4"
            "890000000A49444154789C6300010000000500010D0A2DB40000000049454E44"
            "AE426082"
        )
    )
    return p


def test_stage_then_commit_creates_items(monkeypatch, fake_image):
    from backend import db
    from backend.ingest import commande_externe
    from backend.models import (
        CommitCommandeExternePayload, DocumentFieldsPayload, ItemPayload,
    )

    db.init_db()

    async def fake_run_all_routes(*args, **kwargs):
        return {
            "openrouter_gemini": {
                "ok": True,
                "response_json": ALIEXPRESS_RESPONSE,
                "raw_text": "{...}",
                "error": None,
                "duration_ms": 1234,
            }
        }
    monkeypatch.setattr(commande_externe, "run_all_routes", fake_run_all_routes)

    # Place le fichier dans FILES_DIR pour permettre le photo_inherit
    from backend import config
    target_rel = "documents/2026/05/test.png"
    target_abs = config.FILES_DIR / target_rel
    target_abs.parent.mkdir(parents=True, exist_ok=True)
    target_abs.write_bytes(fake_image.read_bytes())

    staged = asyncio.run(commande_externe.stage_extraction(
        file_path=target_abs, doc_type_hint="commande_externe", rel_path=target_rel
    ))
    assert staged["document_id"] > 0
    assert staged["items_candidats"], "items_candidats doit contenir l'item AliExpress"

    payload = CommitCommandeExternePayload(
        document=DocumentFieldsPayload(
            type="commande_externe",
            date_doc="2025-02-03",
            ht_total=18.29, tva_total=3.90, ttc_total=23.43, devise="EUR",
            raw_text=ALIEXPRESS_RESPONSE["raw_text_resume"],
            extracted_fields=ALIEXPRESS_RESPONSE,
        ),
        items=[ItemPayload(
            designation="AR Clavier FR Gray Frame",
            qty=1, cout_unitaire_ht=18.29,
            plateforme="aliexpress",
            numero_commande_externe="3049058586603743",
            type="informatique",
            texte_extrait=ALIEXPRESS_RESPONSE["raw_text_resume"],
            etat="commandé",
            photo_inherit=True,
        )],
    )
    result = commande_externe.commit_commande_externe(staged["document_id"], payload)

    assert result.document_id == staged["document_id"]
    assert len(result.item_ids) == 1

    # vérifications BDD
    doc = db.document_get(result.document_id)
    assert doc["validated"] == 1
    assert doc["type"] == "commande_externe"
    assert abs(doc["ttc_total"] - 23.43) < 0.001

    items_for_doc = db.items_for_document(result.document_id)
    assert {i["id"] for i in items_for_doc} == set(result.item_ids)

    item = db.item_get(result.item_ids[0])
    assert item["plateforme"] == "aliexpress"
    assert item["numero_commande_externe"] == "3049058586603743"
    assert item["etat"] == "commandé"

    # photo_inherit a copié le fichier
    photos = db.item_photos(item["id"])
    assert len(photos) == 1
    photo_path = config.FILES_DIR / photos[0]["path"]
    assert photo_path.exists()


def test_fts_finds_committed_item(monkeypatch, fake_image):
    """Après commit, l'item doit être retrouvable par FTS sur son texte_extrait."""
    from backend import config, db
    from backend.ingest import commande_externe
    from backend.models import (
        CommitCommandeExternePayload, DocumentFieldsPayload, ItemPayload,
    )

    db.init_db()

    async def fake(*a, **k):
        return {"openrouter_gemini": {
            "ok": True, "response_json": ALIEXPRESS_RESPONSE,
            "raw_text": "{}", "error": None, "duration_ms": 100,
        }}
    monkeypatch.setattr(commande_externe, "run_all_routes", fake)

    target_rel = "documents/2026/05/test2.png"
    target_abs = config.FILES_DIR / target_rel
    target_abs.parent.mkdir(parents=True, exist_ok=True)
    target_abs.write_bytes(fake_image.read_bytes())

    staged = asyncio.run(commande_externe.stage_extraction(
        target_abs, "commande_externe", target_rel
    ))
    payload = CommitCommandeExternePayload(
        document=DocumentFieldsPayload(type="commande_externe", extracted_fields=ALIEXPRESS_RESPONSE),
        items=[ItemPayload(
            designation="AR Clavier FR Gray",
            texte_extrait="REF-XYZ-2024 CDRTD Parts AliExpress 3049058586603743",
            plateforme="aliexpress",
            numero_commande_externe="3049058586603743",
        )],
    )
    commande_externe.commit_commande_externe(staged["document_id"], payload)

    hits = db.search_items("XYZ-2024")
    assert len(hits) >= 1
    hits2 = db.search_items("3049058586603743")
    assert len(hits2) >= 1
