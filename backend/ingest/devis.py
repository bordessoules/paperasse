"""Génération + édition de devis émis.

create_devis_from_dossier : pré-remplit un Document `devis_emis` depuis
les items consommés d'un dossier. L'utilisateur édite ensuite les lignes
(notamment pour appliquer une marge) via PATCH /api/documents/{id}.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from .. import db


_DEFAULT_TAUX_TVA = 20.0


def create_devis_from_dossier(dossier_id: int,
                              taux_tva_default: float = _DEFAULT_TAUX_TVA) -> int:
    dossier = db.dossier_full(dossier_id)
    if not dossier:
        raise ValueError(f"dossier {dossier_id} introuvable")
    client = dossier.get("client") or {}
    if not client:
        raise ValueError(f"dossier {dossier_id} sans client")

    items = dossier.get("items_consommes") or []
    lignes = []
    for it in items:
        qty = float(it.get("qty_consommee") or 1.0)
        # Priorité : cout_link (saisi sur le lien dossier_item), sinon cout_achat_ht de l'item.
        pu_ht = float(it.get("cout_link") or it.get("cout_achat_ht") or 0.0)
        lignes.append({
            "description": it.get("designation") or f"Item #{it['id']}",
            "quantite": qty,
            "prix_unitaire_ht": pu_ht,
            "montant_ht": round(qty * pu_ht, 2),
            "taux_tva": taux_tva_default,
        })

    totaux = _recalc_totaux(lignes)
    numero = db.next_devis_numero()
    today = date.today().isoformat()

    extracted_fields: dict[str, Any] = {
        "doc_type_detected": "devis",
        "tiers": {"nom": client.get("nom"), "type": client.get("type"),
                  "siret": client.get("siret"), "pays": None},
        "date_doc": today,
        "numero_externe": numero,
        "totaux": {**totaux, "devise": "EUR"},
        "lignes": lignes,
        "tva_par_taux": _tva_par_taux(lignes),
        "regime_tva": "francais",
        "raw_text_resume": f"Devis {numero} pour {client.get('nom')} — {len(lignes)} ligne(s) — TTC {totaux['ttc']:.2f} EUR",
    }

    document_id = db.document_create_staging(
        type_="devis_emis",
        path=None,
        raw_text=extracted_fields["raw_text_resume"],
        extracted_fields=extracted_fields,
    )
    db.document_update(
        document_id,
        date_doc=today,
        ht_total=totaux["ht"],
        tva_total=totaux["tva"],
        ttc_total=totaux["ttc"],
        devise="EUR",
        tiers_id=client["id"],
        dossier_id=dossier_id,
    )
    # Le numero_externe vit dans extracted_fields.numero_externe (et peut être
    # déplacé sur une colonne dédiée plus tard si besoin de query/index).
    return document_id


def update_document_with_recalc(document_id: int, fields: dict[str, Any]) -> dict:
    """Met à jour un Document. Si `extracted_fields.lignes` change, recalcule
    automatiquement totaux dénormalisés (ht/tva/ttc) ET tva_par_taux.
    Retourne le document mis à jour."""
    if not db.document_get(document_id):
        raise ValueError(f"document {document_id} introuvable")

    ef = fields.get("extracted_fields")
    lignes = ef.get("lignes") if isinstance(ef, dict) else None
    if isinstance(lignes, list):
        for ln in lignes:
            qty = float(ln.get("quantite") or 1)
            pu = float(ln.get("prix_unitaire_ht") or 0)
            ln["montant_ht"] = round(qty * pu, 2)
        totaux = _recalc_totaux(lignes)
        totaux_existant = ef.get("totaux") or {}
        ef["totaux"] = {"devise": "EUR", **totaux_existant, **totaux}
        ef["tva_par_taux"] = _tva_par_taux(lignes)
        # Synchronise les colonnes dénormalisées (sans écraser si l'appelant a forcé une valeur).
        fields.setdefault("ht_total", totaux["ht"])
        fields.setdefault("tva_total", totaux["tva"])
        fields.setdefault("ttc_total", totaux["ttc"])

    db.document_update(document_id, **fields)
    return db.document_get(document_id)


def _recalc_totaux(lignes: list[dict]) -> dict[str, float]:
    ht = round(sum(float(l.get("montant_ht") or 0) for l in lignes), 2)
    tva = round(sum(
        float(l.get("montant_ht") or 0) * float(l.get("taux_tva") or 0) / 100.0
        for l in lignes
    ), 2)
    ttc = round(ht + tva, 2)
    return {"ht": ht, "tva": tva, "ttc": ttc}


def _tva_par_taux(lignes: list[dict]) -> dict[str, float]:
    out: dict[str, float] = {}
    for l in lignes:
        taux = float(l.get("taux_tva") or 0)
        montant_tva = float(l.get("montant_ht") or 0) * taux / 100.0
        key = f"{taux:.1f}"
        out[key] = round(out.get(key, 0.0) + montant_tva, 2)
    return out
