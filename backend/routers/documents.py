"""Endpoints documents : upload, get, re-extract, commit."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse

from .. import config, db
from ..coherence import coherence_check
from ..ingest import commande_externe
from ..ingest.devis import update_document_with_recalc
from ..models import CommitCommandeExternePayload, DocumentUpdatePayload


router = APIRouter(prefix="/api/documents", tags=["documents"])


_ALLOWED_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


@router.post("/upload")
async def upload(file: UploadFile = File(...),
                 doc_type_hint: str = Form("auto")):
    """Reçoit un fichier image, le stocke, lance l'extraction multi-route, retourne staging."""
    if doc_type_hint not in config.DOC_TYPES:
        raise HTTPException(400, f"doc_type_hint invalide ({doc_type_hint})")
    suffix = Path(file.filename or "upload").suffix.lower()
    if suffix not in _ALLOWED_EXT:
        raise HTTPException(415, f"Type {suffix} non supporté en Lot 1 (PDF prévu en Phase 2)")

    # Stockage : data/files/documents/<yyyy>/<mm>/<uuid>.<ext>
    now = datetime.now(timezone.utc)
    sub = f"documents/{now.year:04d}/{now.month:02d}"
    target_dir = config.FILES_DIR / sub
    target_dir.mkdir(parents=True, exist_ok=True)
    name = f"{db.new_uuid()}{suffix}"
    target = target_dir / name
    rel_path = f"{sub}/{name}"
    target.write_bytes(await file.read())

    result = await commande_externe.stage_extraction(
        file_path=target, doc_type_hint=doc_type_hint, rel_path=rel_path
    )
    consolidated = result.get("consolidated") or {}
    return {
        "document_id": result["document_id"],
        "path": rel_path,
        "doc_type_hint": doc_type_hint,
        "runs": result["runs"],
        "items_candidats": result["items_candidats"],
        "consolidated": consolidated,
        "coherence": coherence_check(consolidated) if consolidated else None,
    }


@router.get("/{document_id}")
def get_document(document_id: int):
    doc = db.document_get(document_id)
    if not doc:
        raise HTTPException(404, "document introuvable")
    doc["runs"] = db.runs_for_document(document_id)
    doc["items"] = db.items_for_document(document_id)
    extracted = doc.get("extracted_fields") or {}
    doc["coherence"] = coherence_check(extracted) if extracted else None
    return doc


@router.post("/{document_id}/extract")
async def re_extract(document_id: int, doc_type_hint: str = Form("auto")):
    """Re-lance les routes LLM sur la même image."""
    doc = db.document_get(document_id)
    if not doc:
        raise HTTPException(404, "document introuvable")
    if not doc.get("path"):
        raise HTTPException(400, "document sans fichier associé")
    file_path = config.FILES_DIR / doc["path"]
    if not file_path.exists():
        raise HTTPException(404, "fichier manquant sur disque")

    result = await commande_externe.stage_extraction(
        file_path=file_path, doc_type_hint=doc_type_hint, rel_path=doc["path"]
    )
    return {
        "document_id": result["document_id"],
        "runs": result["runs"],
        "items_candidats": result["items_candidats"],
        "consolidated": result["consolidated"],
    }


@router.post("/{document_id}/commit-commande-externe")
def commit(document_id: int, payload: CommitCommandeExternePayload):
    try:
        result = commande_externe.commit_commande_externe(document_id, payload)
    except ValueError as e:
        raise HTTPException(404, str(e))
    return result.model_dump()


@router.get("")
def list_docs(type: Optional[str] = None, validated: Optional[int] = None):
    return db.document_list(type_=type, validated=validated)


@router.patch("/{document_id}")
def patch_document(document_id: int, payload: DocumentUpdatePayload):
    """Édition libre. Recalcule les totaux si extracted_fields.lignes est fourni."""
    doc = db.document_get(document_id)
    if not doc:
        raise HTTPException(404, "document introuvable")
    fields = {k: v for k, v in payload.model_dump().items() if v is not None}
    if not fields:
        return doc
    return update_document_with_recalc(document_id, fields)


@router.get("/{document_id}/print", response_class=HTMLResponse)
def print_document(document_id: int):
    """Rendu HTML imprimable standalone (window.print() au load)."""
    doc = db.document_get(document_id)
    if not doc:
        raise HTTPException(404, "document introuvable")
    tiers = db.tiers_get(doc["tiers_id"]) if doc.get("tiers_id") else None
    return _render_print_html(doc, tiers)


def _render_print_html(doc: dict, tiers: Optional[dict]) -> str:
    """Template HTML imprimable. CSS minimal, optimisé pour A4 portrait."""
    ef = doc.get("extracted_fields") or {}
    type_label = {
        "devis_emis": "Devis",
        "facture_emise": "Facture",
        "devis_recu": "Devis reçu",
        "facture_recue": "Facture reçue",
    }.get(doc.get("type", ""), doc.get("type", "Document"))
    numero = ef.get("numero_externe") or "—"
    date_doc = doc.get("date_doc") or ef.get("date_doc") or ""
    devise = doc.get("devise") or "EUR"
    ht = doc.get("ht_total") or 0
    tva = doc.get("tva_total") or 0
    ttc = doc.get("ttc_total") or 0
    tva_par_taux = ef.get("tva_par_taux") or {}
    lignes = ef.get("lignes") or []

    rows_html = "".join(
        f"<tr>"
        f"<td>{_e(l.get('description', ''))}</td>"
        f"<td class='r'>{_n(l.get('quantite'))}</td>"
        f"<td class='r'>{_n(l.get('prix_unitaire_ht'))}</td>"
        f"<td class='r'>{_n(l.get('montant_ht'))}</td>"
        f"<td class='r'>{_n(l.get('taux_tva'))} %</td>"
        f"</tr>"
        for l in lignes
    ) or "<tr><td colspan='5' style='color:#888;text-align:center'>Aucune ligne</td></tr>"

    tva_breakdown = "".join(
        f"<tr><td>TVA {taux}%</td><td class='r'>{_n(m)} {devise}</td></tr>"
        for taux, m in tva_par_taux.items()
    )

    client_block = ""
    if tiers:
        client_block = (
            f"<div class='party'>"
            f"<div class='hdr'>Destinataire</div>"
            f"<div><strong>{_e(tiers.get('nom', ''))}</strong></div>"
            f"<div>{_e(tiers.get('siret') or '')}</div>"
            f"<div>{_e(tiers.get('adresse') or '')}</div>"
            f"<div>{_e(tiers.get('email') or '')}</div>"
            f"</div>"
        )

    return f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><title>{type_label} {numero}</title>
<style>
  @page {{ size: A4 portrait; margin: 18mm 14mm; }}
  body {{ font-family: -apple-system, "Segoe UI", Roboto, sans-serif; color: #111; font-size: 11pt; }}
  .head {{ display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 24px; }}
  .doc-title {{ font-size: 22pt; font-weight: 700; }}
  .meta {{ text-align: right; font-size: 10pt; color: #555; }}
  .parties {{ display: flex; gap: 30px; margin-bottom: 24px; }}
  .party {{ border: 1px solid #ddd; padding: 10px 12px; min-width: 260px; }}
  .party .hdr {{ font-size: 9pt; color: #888; text-transform: uppercase; margin-bottom: 4px; }}
  table.lignes {{ width: 100%; border-collapse: collapse; margin-bottom: 16px; }}
  table.lignes th, table.lignes td {{ border-bottom: 1px solid #ddd; padding: 6px 8px; vertical-align: top; }}
  table.lignes th {{ background: #f3f4f6; text-align: left; font-size: 9pt; text-transform: uppercase; }}
  td.r, th.r {{ text-align: right; }}
  .totaux {{ width: 50%; margin-left: auto; }}
  .totaux table {{ width: 100%; border-collapse: collapse; }}
  .totaux td {{ padding: 4px 8px; }}
  .totaux .ttc {{ font-weight: 700; font-size: 13pt; border-top: 2px solid #111; }}
  .footer {{ margin-top: 30px; font-size: 9pt; color: #888; border-top: 1px solid #ddd; padding-top: 8px; }}
  @media print {{ .noprint {{ display: none; }} }}
</style>
<script>window.addEventListener('load', () => setTimeout(() => window.print(), 200));</script>
</head><body>
<div class="head">
  <div class="doc-title">{type_label}</div>
  <div class="meta">
    <div>N° <strong>{_e(numero)}</strong></div>
    <div>Date : {_e(date_doc)}</div>
  </div>
</div>
<div class="parties">
  <div class="party">
    <div class="hdr">Émetteur</div>
    <div><strong>(à configurer)</strong></div>
    <div>SIRET, adresse, contact à remplir dans le profil utilisateur (Lot ultérieur)</div>
  </div>
  {client_block}
</div>
<table class="lignes">
  <thead><tr><th>Description</th><th class='r'>Qté</th><th class='r'>PU HT</th><th class='r'>Montant HT</th><th class='r'>TVA</th></tr></thead>
  <tbody>{rows_html}</tbody>
</table>
<div class="totaux"><table>
  <tr><td>Total HT</td><td class='r'>{_n(ht)} {devise}</td></tr>
  {tva_breakdown}
  <tr><td>Total TVA</td><td class='r'>{_n(tva)} {devise}</td></tr>
  <tr class="ttc"><td>Total TTC</td><td class='r'>{_n(ttc)} {devise}</td></tr>
</table></div>
<div class="footer">Document généré par paperasse — POC. Mentions légales émetteur à compléter.</div>
</body></html>
"""


def _n(v) -> str:
    if v is None or v == "":
        return "—"
    try:
        return f"{float(v):.2f}"
    except (TypeError, ValueError):
        return str(v)


def _e(s) -> str:
    """Échappement HTML minimal."""
    if s is None:
        return ""
    return (str(s)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;"))
