"""Pydantic IO models pour les routers."""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


# ---------- requests ----------

class ItemPayload(BaseModel):
    """Sub-payload d'un item à créer dans le commit d'un Document."""
    designation: str = ""
    qty: float = 1.0
    plateforme: Optional[str] = None
    numero_commande_externe: Optional[str] = None
    cout_unitaire_ht: Optional[float] = None
    type: Optional[str] = None
    categorie_libre: Optional[str] = None
    texte_extrait: Optional[str] = None
    etat: str = "commandé"
    qr_code: Optional[str] = None
    notes: Optional[str] = None
    photo_inherit: bool = False  # si True, on copie l'image du document comme photo de l'item
    photo_hint: Optional[str] = None  # info brute du LLM, pas utilisée côté backend pour l'instant


class DocumentFieldsPayload(BaseModel):
    """Champs Document éditables au commit."""
    type: str
    date_doc: Optional[str] = None
    ht_total: Optional[float] = None
    tva_total: Optional[float] = None
    ttc_total: Optional[float] = None
    devise: Optional[str] = "EUR"
    raw_text: Optional[str] = None
    extracted_fields: Optional[dict[str, Any]] = None
    tiers_id: Optional[int] = None
    dossier_id: Optional[int] = None


class CommitCommandeExternePayload(BaseModel):
    document: DocumentFieldsPayload
    items: list[ItemPayload] = Field(default_factory=list)


class ItemUpdatePayload(BaseModel):
    qr_code: Optional[str] = None
    type: Optional[str] = None
    designation: Optional[str] = None
    texte_extrait: Optional[str] = None
    etat: Optional[str] = None
    qty: Optional[float] = None
    plateforme: Optional[str] = None
    numero_commande_externe: Optional[str] = None
    source_dossier_id: Optional[int] = None
    cout_achat_ht: Optional[float] = None
    notes: Optional[str] = None


# ---------- responses ----------

class CommitResult(BaseModel):
    document_id: int
    item_ids: list[int]


class CoherenceResult(BaseModel):
    ok: bool
    msg: str = ""
    warnings: list[str] = Field(default_factory=list)


# ---------- Tiers ----------

class TiersCreatePayload(BaseModel):
    role: Literal["client", "fournisseur", "both"]
    nom: str
    type: Optional[Literal["particulier", "entreprise", "marketplace"]] = None
    siret: Optional[str] = None
    email: Optional[str] = None
    tel: Optional[str] = None
    adresse: Optional[str] = None
    notes: Optional[str] = None


class TiersUpdatePayload(BaseModel):
    role: Optional[Literal["client", "fournisseur", "both"]] = None
    type: Optional[Literal["particulier", "entreprise", "marketplace"]] = None
    nom: Optional[str] = None
    siret: Optional[str] = None
    email: Optional[str] = None
    tel: Optional[str] = None
    adresse: Optional[str] = None
    notes: Optional[str] = None


# ---------- Dossier ----------

class DossierCreatePayload(BaseModel):
    client_id: int
    type: str = "intervention"
    titre: Optional[str] = None
    notes: Optional[str] = None
    statut: str = "ouvert"


class DossierUpdatePayload(BaseModel):
    type: Optional[str] = None
    titre: Optional[str] = None
    statut: Optional[str] = None
    notes: Optional[str] = None
    closed_at: Optional[str] = None


class DossierItemLinkPayload(BaseModel):
    item_id: int
    qty_consommee: float = 1.0
    cout_unitaire_ht: Optional[float] = None
    notes: Optional[str] = None


# ---------- Document (édition libre) ----------

class DocumentUpdatePayload(BaseModel):
    type: Optional[str] = None
    raw_text: Optional[str] = None
    extracted_fields: Optional[dict[str, Any]] = None
    validated: Optional[int] = None
    date_doc: Optional[str] = None
    ht_total: Optional[float] = None
    tva_total: Optional[float] = None
    ttc_total: Optional[float] = None
    devise: Optional[str] = None
    tiers_id: Optional[int] = None
    dossier_id: Optional[int] = None
