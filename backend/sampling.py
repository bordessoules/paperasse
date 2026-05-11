"""Presets de sampling sourcés par modèle.

Règle absolue (memory `feedback_llm_sampling_params.md`) : on n'invente jamais
de paramètres d'inférence. Sources, par ordre de priorité :
  1. Modèle card / créateur officiel (Alibaba pour Qwen, Google pour Gemini, etc.)
  2. Guides Unsloth
  3. Demander à l'utilisateur

`max_tokens` : on l'OMET volontairement pour laisser le provider gérer ses
défauts. Hardcoder un max_tokens bas a déjà cassé des bench (Gemini Pro tronqué,
reasoning_content tronqué sur Qwen). Si on doit borner, viser 16k-32k explicitement.

Sources mémorisées :
- `reference_qwen36_three_modes.md` — HF docs officielles Qwen 3.6 (3 modes),
  correction PP=1.5 thinking-general 2026-05-07.
- Bench vainqueur sur factures : Qwen 3.6 35B-A3B en thinking-general avec
  reasoning.effort=low (UI Reasoning ON côté LM Studio) → 96% / ~40s.
"""
from __future__ import annotations

from typing import Any


# Qwen 3.6 — thinking-general (PP=1.5 corrigé 2026-05-07).
# Source : HF docs Qwen 3.6 + reference_qwen36_three_modes.md
QWEN36_THINKING_GENERAL: dict[str, Any] = {
    "temperature": 1.0,
    "top_p": 0.95,
    "top_k": 20,
    "min_p": 0.0,
    "presence_penalty": 1.5,
    "repetition_penalty": 1.0,
}

# Qwen 3.6 — instruct (non-thinking).
QWEN36_INSTRUCT: dict[str, Any] = {
    "temperature": 0.7,
    "top_p": 0.80,
    "top_k": 20,
    "min_p": 0.0,
    "presence_penalty": 1.5,
    "repetition_penalty": 1.0,
}


def sampling_for_model(model: str) -> dict[str, Any]:
    """Retourne le preset documenté pour le modèle, ou {} si non documenté
    (auquel cas on laisse les défauts du provider — pas d'invention)."""
    m = (model or "").lower()
    if "qwen3.6" in m or "qwen-3.6" in m or "qwen3-6" in m:
        # Default : thinking-general (gagnant bench).
        return dict(QWEN36_THINKING_GENERAL)
    if "qwen3.5" in m or "qwen-3.5" in m:
        # 3.5 = même preset thinking-general.
        return dict(QWEN36_THINKING_GENERAL)
    # Gemini, Claude, GPT, autres : pas de preset hardcodé, on laisse provider.
    return {}


def reasoning_for_model(model: str) -> dict[str, Any] | None:
    """Retourne le bloc `reasoning` à passer à OpenRouter / LM Studio, ou None.

    Pour Qwen 3.6 : reasoning.effort=low (per bench user — meilleure qualité/latence).
    """
    m = (model or "").lower()
    if "qwen3.6" in m or "qwen-3.6" in m or "qwen3-6" in m:
        return {"effort": "low"}
    return None
