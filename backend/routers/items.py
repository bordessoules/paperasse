"""Endpoints items : list, get, photos, update."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from .. import config, db
from ..models import ItemUpdatePayload


router = APIRouter(prefix="/api/items", tags=["items"])


_ALLOWED_PHOTO_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic"}


@router.get("")
def list_items(etat: Optional[str] = None, plateforme: Optional[str] = None,
               q: Optional[str] = None):
    if q:
        results = db.search_items(q)
        if etat:
            results = [r for r in results if r.get("etat") == etat]
        if plateforme:
            results = [r for r in results if r.get("plateforme") == plateforme]
        return results
    return db.item_list(etat=etat, plateforme=plateforme)


@router.get("/{item_id}")
def get_item(item_id: int):
    it = db.item_get(item_id)
    if not it:
        raise HTTPException(404, "item introuvable")
    it["photos"] = db.item_photos(item_id)
    it["documents"] = db.documents_for_item(item_id)
    return it


@router.patch("/{item_id}")
def update_item(item_id: int, payload: ItemUpdatePayload):
    if not db.item_get(item_id):
        raise HTTPException(404, "item introuvable")
    fields = {k: v for k, v in payload.model_dump().items() if v is not None}
    db.item_update(item_id, **fields)
    return db.item_get(item_id)


@router.post("/{item_id}/photos")
async def add_photo(item_id: int, file: UploadFile = File(...)):
    if not db.item_get(item_id):
        raise HTTPException(404, "item introuvable")
    suffix = Path(file.filename or "photo").suffix.lower()
    if suffix not in _ALLOWED_PHOTO_EXT:
        raise HTTPException(415, f"Type {suffix} non supporté")
    dest_dir = config.ITEMS_DIR / str(item_id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = f"{db.new_uuid()}{suffix}"
    dest = dest_dir / name
    dest.write_bytes(await file.read())
    rel = f"items/{item_id}/{name}"
    photo_id = db.item_photo_add(item_id, rel)
    return {"id": photo_id, "path": rel}
