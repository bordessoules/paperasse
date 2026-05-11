"""Backfill : pour chaque Document validé sans tiers_id, déduit le Tiers
depuis extracted_fields.tiers.nom et applique find_or_create.

Usage : python -m scripts.backfill_tiers
"""
from __future__ import annotations

from backend import db
from backend.ingest.commande_externe import _resolve_tiers_id


def main() -> None:
    db.init_db()
    docs = db.document_list()
    n_total = 0
    n_filled = 0
    for d in docs:
        n_total += 1
        if d.get("tiers_id") is not None:
            continue
        ef = d.get("extracted_fields") or {}
        if not isinstance(ef, dict):
            continue
        tiers_id = _resolve_tiers_id(d.get("type", ""), ef)
        if tiers_id:
            db.document_update(d["id"], tiers_id=tiers_id)
            n_filled += 1
            print(f"  doc#{d['id']} ({d.get('type')}) -> tiers#{tiers_id} ({ef.get('tiers', {}).get('nom')})")
    print(f"Backfill terminé : {n_filled} document(s) mis à jour sur {n_total}.")


if __name__ == "__main__":
    main()
