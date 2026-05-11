"""Endpoints Tiers (clients / fournisseurs unifiés)."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException

from .. import db
from ..models import TiersCreatePayload, TiersUpdatePayload


router = APIRouter(prefix="/api/tiers", tags=["tiers"])


@router.get("")
def list_tiers(role: Optional[str] = None, q: Optional[str] = None):
    return db.tiers_list(role=role, q=q)


@router.post("", status_code=201)
def create_tiers(payload: TiersCreatePayload):
    extra = payload.model_dump(exclude={"role", "nom"}, exclude_none=True)
    new_id = db.tiers_create(role=payload.role, nom=payload.nom, **extra)
    return db.tiers_get(new_id)


@router.get("/{tiers_id}")
def get_tiers_full(tiers_id: int):
    t = db.tiers_full(tiers_id)
    if not t:
        raise HTTPException(404, "tiers introuvable")
    return t


@router.patch("/{tiers_id}")
def update_tiers(tiers_id: int, payload: TiersUpdatePayload):
    if not db.tiers_get(tiers_id):
        raise HTTPException(404, "tiers introuvable")
    fields = {k: v for k, v in payload.model_dump().items() if v is not None}
    db.tiers_update(tiers_id, **fields)
    return db.tiers_get(tiers_id)
