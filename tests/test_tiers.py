"""Tiers : create, get, list, find_or_create idempotence, update."""
from __future__ import annotations


def test_create_get_list():
    from backend import db
    db.init_db()
    a = db.tiers_create(role="client", nom="Acme SARL", type="entreprise", siret="12345678900012")
    b = db.tiers_create(role="fournisseur", nom="AliExpress", type="marketplace")
    assert a > 0 and b > 0 and a != b
    # list
    all_t = db.tiers_list()
    assert len(all_t) == 2
    # filter by role
    clients = db.tiers_list(role="client")
    assert len(clients) == 1 and clients[0]["nom"] == "Acme SARL"
    fournisseurs = db.tiers_list(role="fournisseur")
    assert len(fournisseurs) == 1 and fournisseurs[0]["nom"] == "AliExpress"
    # search nom (case insensitive)
    hit = db.tiers_list(q="acme")
    assert len(hit) == 1 and hit[0]["id"] == a


def test_find_or_create_is_idempotent():
    from backend import db
    db.init_db()
    id1 = db.tiers_find_or_create(nom="AliExpress", role="fournisseur", type_="marketplace")
    id2 = db.tiers_find_or_create(nom="AliExpress", role="fournisseur")
    id3 = db.tiers_find_or_create(nom="aliexpress", role="fournisseur")  # case insensitive
    assert id1 == id2 == id3


def test_find_or_create_promotes_role_to_both():
    from backend import db
    db.init_db()
    id1 = db.tiers_find_or_create(nom="Universel SARL", role="fournisseur")
    id2 = db.tiers_find_or_create(nom="Universel SARL", role="client")
    assert id1 == id2
    t = db.tiers_get(id1)
    assert t["role"] == "both"


def test_update():
    from backend import db
    db.init_db()
    tid = db.tiers_create(role="client", nom="X")
    db.tiers_update(tid, email="a@b.fr", siret="111")
    t = db.tiers_get(tid)
    assert t["email"] == "a@b.fr" and t["siret"] == "111"
    assert t["nom"] == "X"  # untouched


def test_tiers_full_includes_dossiers_and_documents():
    from backend import db
    db.init_db()
    cid = db.tiers_create(role="client", nom="Acme")
    fid = db.tiers_create(role="fournisseur", nom="AliExpress")
    did = db.dossier_create(client_id=cid, titre="Test")
    doc_id = db.document_create_staging("commande_externe", "x.png")
    db.document_update(doc_id, tiers_id=fid, validated=1)
    full = db.tiers_full(fid)
    assert any(d["id"] == doc_id for d in full["documents"])
    assert full["dossiers"] == []
    full_client = db.tiers_full(cid)
    assert any(d["id"] == did for d in full_client["dossiers"])
