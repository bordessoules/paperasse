"""Logique métier "screenshot commande en ligne -> N Items + 1 Document".

Deux étapes :
- stage_extraction(file_path, doc_type_hint) : sauvegarde le doc en staging,
  run_all_routes en parallèle, persiste chaque run, propose des items_candidats
  consolidés. validated=0.
- commit_commande_externe(doc_id, payload) : finalise le document, crée N items,
  lie via document_item. validated=1.
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Optional

from .. import config, db
from ..extractors import run_all_routes
from ..models import CommitCommandeExternePayload, CommitResult
from ..prompts.base import USER_PROMPT, system_prompt


# Mapping doc_type → role du Tiers extrait. Pour les docs reçus, le tiers
# est le fournisseur ; pour les docs émis, c'est le client.
_TIERS_ROLE_BY_DOC_TYPE = {
    "commande_externe": "fournisseur",
    "facture_recue": "fournisseur",
    "devis_recu": "fournisseur",
    "sourcing": "fournisseur",
    "tracking": "fournisseur",
    "ticket": "fournisseur",
    "facture_emise": "client",
    "devis_emis": "client",
}


def _resolve_tiers_id(doc_type: str, extracted_fields: dict) -> Optional[int]:
    """Si extracted_fields.tiers.nom non vide, find_or_create un Tiers et retourne son id.
    Sinon None. Le role est déduit du doc_type."""
    if not isinstance(extracted_fields, dict):
        return None
    tiers_data = extracted_fields.get("tiers") or {}
    nom = (tiers_data.get("nom") or "").strip()
    if not nom:
        return None
    role = _TIERS_ROLE_BY_DOC_TYPE.get(doc_type, "fournisseur")
    return db.tiers_find_or_create(
        nom=nom, role=role,
        type_=tiers_data.get("type"),  # 'marketplace' | 'entreprise' | 'particulier'
        siret=tiers_data.get("siret") or None,
    )


async def stage_extraction(file_path: Path, doc_type_hint: str = "auto",
                           rel_path: Optional[str] = None) -> dict[str, Any]:
    """Persiste le document en staging et lance toutes les routes LLM en parallèle.

    Args:
      file_path: chemin absolu du fichier déjà sauvegardé sur disque.
      doc_type_hint: hint pour orienter le prompt.
      rel_path: chemin relatif à FILES_DIR pour stockage en base.

    Returns:
      {document_id, runs:[{route, model, ok, error, response_json, duration_ms}],
       items_candidats: [...]}
    """
    sys_prompt = system_prompt(doc_type_hint, owner_hints=config.OWNER_HINTS or None)
    results = await run_all_routes(file_path, sys_prompt, USER_PROMPT)

    consolidated = _pick_best(results)
    initial_type = "commande_externe" if doc_type_hint == "commande_externe" else (
        consolidated.get("doc_type_detected") or doc_type_hint or "autre"
    )
    if initial_type == "facture":
        initial_type = "facture_recue"
    elif initial_type == "devis":
        initial_type = "devis_recu"

    extracted_fields = consolidated or {}
    raw_text = extracted_fields.get("raw_text_resume", "") or ""
    totaux = extracted_fields.get("totaux") or {}

    document_id = db.document_create_staging(
        type_=initial_type,
        path=rel_path,
        raw_text=raw_text,
        extracted_fields=extracted_fields,
    )
    db.document_update(
        document_id,
        date_doc=extracted_fields.get("date_doc"),
        ht_total=totaux.get("ht"),
        tva_total=totaux.get("tva"),
        ttc_total=totaux.get("ttc"),
        devise=totaux.get("devise") or "EUR",
    )

    runs_serialized: list[dict[str, Any]] = []
    for route_name, res in results.items():
        route_cfg = next((r for r in config.ROUTES if r["name"] == route_name), None)
        model = route_cfg["model"] if route_cfg else ""
        db.run_upsert(
            document_id=document_id, route=route_name, model=model,
            response_json=res.get("response_json"),
            raw_text=res.get("raw_text"),
            ok=bool(res.get("ok")),
            error=res.get("error"),
            duration_ms=int(res.get("duration_ms") or 0),
        )
        runs_serialized.append({
            "route": route_name,
            "model": model,
            "ok": bool(res.get("ok")),
            "error": res.get("error"),
            "response_json": res.get("response_json"),
            "duration_ms": res.get("duration_ms") or 0,
        })

    return {
        "document_id": document_id,
        "runs": runs_serialized,
        "consolidated": consolidated,
        "items_candidats": (consolidated or {}).get("items_candidats") or [],
    }


def commit_commande_externe(staging_doc_id: int,
                            payload: CommitCommandeExternePayload) -> CommitResult:
    """Finalise un document staging : crée N items, met à jour le document, lie.

    Le document.path doit pointer vers une image présente sur disque pour la copie photo.
    """
    doc = db.document_get(staging_doc_id)
    if not doc:
        raise ValueError(f"Document {staging_doc_id} introuvable")

    # 1. Crée chaque item
    item_ids: list[int] = []
    for it in payload.items:
        new_id = db.item_create(
            designation=it.designation or None,
            type=it.type,
            texte_extrait=it.texte_extrait or "",
            etat=it.etat or "commandé",
            qty=it.qty if it.qty is not None else 1.0,
            plateforme=it.plateforme,
            numero_commande_externe=it.numero_commande_externe,
            cout_achat_ht=it.cout_unitaire_ht,
            qr_code=it.qr_code,
            notes=it.notes,
        )
        item_ids.append(new_id)
        # Le premier item du commit est marqué 'principal', les suivants restent sans rôle.
        db.document_item_link(staging_doc_id, new_id, role="principal" if len(item_ids) == 1 else None)

        if it.photo_inherit and doc.get("path"):
            _inherit_photo(doc["path"], new_id)

    # 2. Met à jour le document
    fields = payload.document
    extracted_fields = fields.extracted_fields if fields.extracted_fields is not None \
        else dict(doc.get("extracted_fields") or {})

    # Auto-création / lookup du Tiers depuis extracted_fields.tiers.nom.
    # Si le payload fournit déjà tiers_id explicite, on le respecte.
    tiers_id = fields.tiers_id if fields.tiers_id is not None \
        else _resolve_tiers_id(fields.type, extracted_fields)

    db.document_update(
        staging_doc_id,
        type=fields.type,
        date_doc=fields.date_doc,
        ht_total=fields.ht_total,
        tva_total=fields.tva_total,
        ttc_total=fields.ttc_total,
        devise=fields.devise or "EUR",
        raw_text=fields.raw_text or doc.get("raw_text"),
        extracted_fields=extracted_fields,
        tiers_id=tiers_id,
        dossier_id=fields.dossier_id,
        validated=1,
    )

    return CommitResult(document_id=staging_doc_id, item_ids=item_ids)


def _pick_best(results: dict[str, dict]) -> dict[str, Any]:
    """Retourne le meilleur response_json parmi les routes : OK avec items_candidats
    le plus long, sinon premier OK, sinon {} ."""
    ok_runs = [(name, r) for name, r in results.items()
               if r.get("ok") and isinstance(r.get("response_json"), dict)]
    if not ok_runs:
        return {}
    ok_runs.sort(key=lambda kv: -len((kv[1]["response_json"].get("items_candidats") or [])))
    return ok_runs[0][1]["response_json"]


def _inherit_photo(doc_rel_path: str, item_id: int) -> None:
    """Copie l'image du document comme première photo de l'item."""
    src = config.FILES_DIR / doc_rel_path
    if not src.exists():
        return
    dest_dir = config.ITEMS_DIR / str(item_id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_name = f"{db.new_uuid()}{src.suffix.lower()}"
    dest = dest_dir / dest_name
    shutil.copyfile(src, dest)
    rel = f"items/{item_id}/{dest_name}"
    db.item_photo_add(item_id, rel)
