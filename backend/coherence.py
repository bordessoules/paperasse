"""Checks de cohérence métier sur un Document extrait.

Mirror serveur du `coherenceCheck()` qui tournait côté front dans
image-invoice-processor : HT+TVA=TTC (tolérance 0.02), régime ↔ TVA,
régime ↔ devise, marketplace IOSS attendu.
"""
from __future__ import annotations

from typing import Any, Optional


_MARKETPLACES = {"aliexpress", "ebay", "amazon", "rakuten"}


def coherence_check(extracted: dict[str, Any]) -> dict[str, Any]:
    warnings: list[str] = []

    totaux = extracted.get("totaux") or {}
    ht = _to_float(totaux.get("ht"))
    tva = _to_float(totaux.get("tva"))
    ttc = _to_float(totaux.get("ttc"))
    taux_unique = _to_float(extracted.get("taux_tva_unique"))

    regime = (extracted.get("regime_tva") or "").lower()
    devise = (totaux.get("devise") or "").upper()
    nom_tiers = (extracted.get("tiers", {}).get("nom") or "").lower()
    is_marketplace = any(m in nom_tiers for m in _MARKETPLACES)

    # Régime ↔ TVA ↔ devise
    if regime in ("extracommunautaire", "sans_tva"):
        if tva is not None and tva > 0:
            if is_marketplace and devise == "EUR":
                warnings.append(
                    f"régime={regime} avec TVA={tva:.2f}€ — IOSS attendu (régime=francais_ioss)"
                )
            else:
                warnings.append(f"régime={regime} mais TVA={tva:.2f}€ (devrait être 0)")
    if regime == "francais_ioss" and devise and devise != "EUR":
        warnings.append(f"régime=francais_ioss mais devise={devise} (devrait être EUR)")
    if regime == "intracommunautaire" and tva is not None and tva > 0:
        warnings.append(
            f"régime=intracom mais TVA collectée={tva:.2f}€ (autoliquidation → 0 attendu)"
        )

    # HT + TVA = TTC
    if ht is not None and ttc is not None:
        if tva is not None:
            diff = abs(ht + tva - ttc)
            if diff > 0.02:
                warnings.append(f"HT+TVA={(ht + tva):.2f} ≠ TTC {ttc:.2f}")
        if taux_unique is not None and taux_unique > 0:
            expected = ht * (1 + taux_unique / 100)
            diff = abs(expected - ttc)
            if diff > 0.02:
                warnings.append(
                    f"HT×{(1 + taux_unique / 100):.3f}={expected:.2f} ≠ TTC {ttc:.2f}"
                )

    if not warnings:
        return {"ok": True, "msg": "cohérent", "warnings": []}
    return {"ok": False, "msg": warnings[0], "warnings": warnings}


def _to_float(v: Any) -> Optional[float]:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None
