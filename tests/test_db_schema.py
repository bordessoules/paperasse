"""Schéma : init idempotent, FTS5 + triggers présents, sync ré-indexation."""
from __future__ import annotations


def test_init_db_idempotent():
    from backend import db
    db.init_db()
    db.init_db()  # second call : ne doit pas lever


def test_all_tables_present():
    from backend import db
    db.init_db()
    expected = {
        "tiers", "dossier", "item", "item_photo", "document",
        "document_run", "communication", "dossier_item",
        "document_item", "abonnement",
    }
    with db.conn() as c:
        rows = c.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    names = {r["name"] for r in rows}
    missing = expected - names
    assert not missing, f"tables manquantes : {missing}"


def test_fts_tables_and_triggers():
    from backend import db
    db.init_db()
    with db.conn() as c:
        fts = {r["name"] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%_fts'"
        ).fetchall()}
        trigs = {r["name"] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
        ).fetchall()}
    assert "item_fts" in fts and "doc_fts" in fts
    assert {"item_ai", "item_ad", "item_au", "doc_ai", "doc_ad", "doc_au"} <= trigs


def test_item_fts_sync_on_insert_update():
    from backend import db
    db.init_db()
    item_id = db.item_create(
        designation="Clavier mécanique",
        texte_extrait="AR FR Layout XYZ-2024 Mars Gaming",
    )
    results = db.search_items("XYZ-2024")
    assert any(r["id"] == item_id for r in results)
    # update -> FTS doit être ré-indexé
    db.item_update(item_id, texte_extrait="Updated text COMPLET")
    assert db.search_items("XYZ-2024") == []
    assert any(r["id"] == item_id for r in db.search_items("COMPLET"))


def test_document_fts_sync():
    from backend import db
    db.init_db()
    doc_id = db.document_create_staging(
        type_="commande_externe", path="documents/test.png",
        raw_text="aliexpress 3049058586603743 keyboard",
    )
    assert any(r["id"] == doc_id for r in db.search_documents("3049058586603743"))


def test_document_item_link_and_join():
    from backend import db
    db.init_db()
    doc_id = db.document_create_staging("commande_externe", "documents/x.png")
    item_a = db.item_create(designation="A", texte_extrait="alpha")
    item_b = db.item_create(designation="B", texte_extrait="beta")
    db.document_item_link(doc_id, item_a, role="principal")
    db.document_item_link(doc_id, item_b)

    items = db.items_for_document(doc_id)
    ids = {i["id"] for i in items}
    assert ids == {item_a, item_b}
    docs = db.documents_for_item(item_a)
    assert docs and docs[0]["id"] == doc_id
