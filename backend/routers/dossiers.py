"""Endpoints Dossiers (interventions, abonnements). Inclut link/unlink Items + génération devis."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException

from .. import db
from ..models import (
    DossierCreatePayload,
    DossierItemLinkPayload,
    DossierUpdatePayload,
)


router = APIRouter(prefix="/api/dossiers", tags=["dossiers"])


@router.get("")
def list_dossiers(statut: Optional[str] = None, type: Optional[str] = None,
                  client_id: Optional[int] = None):
    return db.dossier_list(statut=statut, type=type, client_id=client_id)


@router.post("", status_code=201)
def create_dossier(payload: DossierCreatePayload):
    if not db.tiers_get(payload.client_id):
        raise HTTPException(400, f"client_id {payload.client_id} introuvable")
    new_id = db.dossier_create(
        client_id=payload.client_id,
        type=payload.type,
        titre=payload.titre,
        notes=payload.notes,
        statut=payload.statut,
    )
    return db.dossier_full(new_id)


@router.get("/{dossier_id}")
def get_dossier_full(dossier_id: int):
    d = db.dossier_full(dossier_id)
    if not d:
        raise HTTPException(404, "dossier introuvable")
    return d


@router.patch("/{dossier_id}")
def update_dossier(dossier_id: int, payload: DossierUpdatePayload):
    if not db.dossier_get(dossier_id):
        raise HTTPException(404, "dossier introuvable")
    fields = {k: v for k, v in payload.model_dump().items() if v is not None}
    db.dossier_update(dossier_id, **fields)
    return db.dossier_full(dossier_id)


@router.post("/{dossier_id}/items", status_code=201)
def link_item(dossier_id: int, payload: DossierItemLinkPayload):
    if not db.dossier_get(dossier_id):
        raise HTTPException(404, "dossier introuvable")
    item = db.item_get(payload.item_id)
    if not item:
        raise HTTPException(400, f"item_id {payload.item_id} introuvable")
    # Pré-remplissage : à défaut de coût explicite, on prend cout_achat_ht de l'item.
    cout = payload.cout_unitaire_ht
    if cout is None:
        cout = item.get("cout_achat_ht")
    db.dossier_link_item(
        dossier_id=dossier_id,
        item_id=payload.item_id,
        qty_consommee=payload.qty_consommee,
        cout_unitaire_ht=cout,
        notes=payload.notes,
    )
    return db.dossier_full(dossier_id)


@router.delete("/{dossier_id}/items/{item_id}")
def unlink_item(dossier_id: int, item_id: int):
    db.dossier_unlink_item(dossier_id, item_id)
    return {"ok": True}


@router.post("/{dossier_id}/devis", status_code=201)
def generate_devis(dossier_id: int):
    """Génère un devis pré-rempli depuis les items consommés du dossier."""
    from ..ingest.devis import create_devis_from_dossier
    try:
        document_id = create_devis_from_dossier(dossier_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"document_id": document_id}
