"""Dossier : create, link/unlink items, get_full."""
from __future__ import annotations


def test_create_dossier_with_client():
    from backend import db
    db.init_db()
    cid = db.tiers_create(role="client", nom="Acme")
    did = db.dossier_create(client_id=cid, titre="Réparation PC")
    d = db.dossier_get(did)
    assert d["client_id"] == cid
    assert d["statut"] == "ouvert"
    assert d["type"] == "intervention"


def test_link_unlink_items():
    from backend import db
    db.init_db()
    cid = db.tiers_create(role="client", nom="Acme")
    did = db.dossier_create(client_id=cid, titre="X")
    a = db.item_create(designation="A", cout_achat_ht=10.0)
    b = db.item_create(designation="B", cout_achat_ht=5.0)

    db.dossier_link_item(did, a, qty_consommee=2.0, cout_unitaire_ht=10.0)
    db.dossier_link_item(did, b, qty_consommee=1.0, cout_unitaire_ht=5.0)
    items = db.dossier_items(did)
    assert {i["id"] for i in items} == {a, b}
    item_a = next(i for i in items if i["id"] == a)
    assert item_a["qty_consommee"] == 2.0
    assert item_a["cout_link"] == 10.0

    # update qty via UPSERT
    db.dossier_link_item(did, a, qty_consommee=5.0, cout_unitaire_ht=10.0)
    items2 = db.dossier_items(did)
    item_a2 = next(i for i in items2 if i["id"] == a)
    assert item_a2["qty_consommee"] == 5.0

    db.dossier_unlink_item(did, a)
    items3 = db.dossier_items(did)
    assert {i["id"] for i in items3} == {b}


def test_dossier_full_aggregates():
    from backend import db
    db.init_db()
    cid = db.tiers_create(role="client", nom="Acme")
    did = db.dossier_create(client_id=cid, titre="X")
    a = db.item_create(designation="A", cout_achat_ht=10.0)
    db.dossier_link_item(did, a, qty_consommee=1.0, cout_unitaire_ht=10.0)
    doc_id = db.document_create_staging("devis_emis", None)
    db.document_update(doc_id, dossier_id=did, ht_total=10.0, validated=0)

    full = db.dossier_full(did)
    assert full["client"]["id"] == cid
    assert len(full["items_consommes"]) == 1 and full["items_consommes"][0]["id"] == a
    assert any(d["id"] == doc_id for d in full["documents"])


def test_dossier_update():
    from backend import db
    db.init_db()
    cid = db.tiers_create(role="client", nom="Acme")
    did = db.dossier_create(client_id=cid, titre="X")
    db.dossier_update(did, statut="devis_envoye", titre="Y")
    d = db.dossier_get(did)
    assert d["statut"] == "devis_envoye"
    assert d["titre"] == "Y"
