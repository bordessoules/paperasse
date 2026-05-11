"""Devis : pré-remplissage, numérotation, recalc totaux."""
from __future__ import annotations

import pytest


def _setup_dossier_with_items():
    from backend import db
    db.init_db()
    cid = db.tiers_create(role="client", nom="Acme SARL", siret="123")
    did = db.dossier_create(client_id=cid, titre="Réparation")
    a = db.item_create(designation="Boîtier ATX", cout_achat_ht=39.99)
    b = db.item_create(designation="Câble PCIe", cout_achat_ht=12.50)
    db.dossier_link_item(did, a, qty_consommee=1.0, cout_unitaire_ht=39.99)
    db.dossier_link_item(did, b, qty_consommee=2.0, cout_unitaire_ht=12.50)
    return did, cid


def test_create_devis_from_dossier():
    from backend import db
    from backend.ingest.devis import create_devis_from_dossier

    did, cid = _setup_dossier_with_items()
    doc_id = create_devis_from_dossier(did)
    doc = db.document_get(doc_id)
    assert doc["type"] == "devis_emis"
    assert doc["validated"] == 0
    assert doc["dossier_id"] == did
    assert doc["tiers_id"] == cid

    # 2 lignes : Boîtier (1 × 39.99) + Câble (2 × 12.50 = 25.00)
    lignes = doc["extracted_fields"]["lignes"]
    assert len(lignes) == 2
    total_ht = sum(l["montant_ht"] for l in lignes)
    assert abs(total_ht - 64.99) < 0.01
    assert abs(doc["ht_total"] - 64.99) < 0.01
    assert abs(doc["tva_total"] - (64.99 * 0.20)) < 0.02
    assert abs(doc["ttc_total"] - 64.99 * 1.20) < 0.02

    # Numéro DEV-YYYY-0001
    numero = doc["extracted_fields"]["numero_externe"]
    assert numero.startswith("DEV-") and numero.endswith("-0001")


def test_devis_numerotation_sequentielle():
    from backend import db
    from backend.ingest.devis import create_devis_from_dossier

    did, _ = _setup_dossier_with_items()
    d1 = create_devis_from_dossier(did)
    d2 = create_devis_from_dossier(did)
    n1 = db.document_get(d1)["extracted_fields"]["numero_externe"]
    n2 = db.document_get(d2)["extracted_fields"]["numero_externe"]
    # même année, +1
    assert n1.endswith("-0001")
    assert n2.endswith("-0002")


def test_devis_unknown_dossier_raises():
    from backend import db
    from backend.ingest.devis import create_devis_from_dossier
    db.init_db()
    with pytest.raises(ValueError):
        create_devis_from_dossier(99999)


def test_update_document_with_recalc():
    from backend import db
    from backend.ingest.devis import create_devis_from_dossier, update_document_with_recalc

    did, _ = _setup_dossier_with_items()
    doc_id = create_devis_from_dossier(did)
    doc = db.document_get(doc_id)

    # Modifie le PU du Boîtier (1ère ligne) à 60.00 → recalcul attendu
    doc["extracted_fields"]["lignes"][0]["prix_unitaire_ht"] = 60.00
    update_document_with_recalc(doc_id, {"extracted_fields": doc["extracted_fields"]})
    doc2 = db.document_get(doc_id)

    # Boîtier 1×60 + Câble 2×12.50 = 60 + 25 = 85
    assert abs(doc2["ht_total"] - 85.00) < 0.01
    assert abs(doc2["tva_total"] - 17.00) < 0.01
    assert abs(doc2["ttc_total"] - 102.00) < 0.01


def test_print_endpoint_returns_html():
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend import db
    from backend.ingest.devis import create_devis_from_dossier

    did, _ = _setup_dossier_with_items()
    doc_id = create_devis_from_dossier(did)
    client = TestClient(app)
    r = client.get(f"/api/documents/{doc_id}/print")
    assert r.status_code == 200
    body = r.text
    assert "Devis" in body
    assert "DEV-" in body
    assert "Acme SARL" in body
    assert "<table" in body
