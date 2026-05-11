"""Recherche full-text (FTS5)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter

from .. import db


router = APIRouter(prefix="/api/search", tags=["search"])


@router.get("")
def search(q: str, kind: Literal["item", "document", "all"] = "all", limit: int = 50):
    out: dict = {"q": q, "kind": kind}
    if kind in ("item", "all"):
        out["items"] = db.search_items(q, limit=limit)
    if kind in ("document", "all"):
        out["documents"] = db.search_documents(q, limit=limit)
    return out
