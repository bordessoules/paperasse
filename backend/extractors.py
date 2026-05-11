"""Vision extractors via OpenAI-compatible APIs (OpenRouter + LM Studio).

Pattern d'appels parallèles repris de image-invoice-processor/backend/extractors.py.
Le system_prompt est passé en argument (construit en amont par prompts.base.system_prompt).
"""
from __future__ import annotations

import asyncio
import base64
import json
import re
import time
from pathlib import Path
from typing import Optional

import httpx

from . import config
from .sampling import reasoning_for_model, sampling_for_model


_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def _extract_json(text: str) -> Optional[dict]:
    if not text:
        return None
    text = text.strip()
    m = _JSON_BLOCK_RE.search(text)
    if m:
        text = m.group(1)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        return None
    candidate = text[start: end + 1]
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        cleaned = re.sub(r",(\s*[}\]])", r"\1", candidate)
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            return None


def _image_to_data_url(image_path: Path) -> str:
    suffix = image_path.suffix.lower().lstrip(".")
    mime = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png", "gif": "gif", "webp": "webp"}.get(suffix, "jpeg")
    b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
    return f"data:image/{mime};base64,{b64}"


async def call_route(route: dict, image_path: Path, system_prompt: str,
                     user_prompt: str = "Extrais les informations.",
                     timeout: float = 90.0) -> dict:
    """Appelle UN modèle vision. Retourne {ok, response_json, raw_text, error, duration_ms}."""
    start = time.time()
    data_url = _image_to_data_url(image_path)

    messages = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": user_prompt},
                {"type": "image_url", "image_url": {"url": data_url}},
            ],
        },
    ]

    # Sampling : preset documenté du modèle (Qwen 3.6 → HF thinking-general)
    # ou {} si pas de source (laisse le provider décider). max_tokens OMIS
    # volontairement (cf. backend/sampling.py).
    sampling = dict(sampling_for_model(route["model"]))
    # Permet à une route de surcharger explicitement (route["sampling"] = {...}).
    if route.get("sampling"):
        sampling.update(route["sampling"])

    payload: dict = {
        "model": route["model"],
        "messages": messages,
        **sampling,
    }
    reasoning = reasoning_for_model(route["model"])
    if reasoning is not None:
        payload["reasoning"] = reasoning

    headers = {
        "Authorization": f"Bearer {route['api_key']}",
        "Content-Type": "application/json",
    }
    if "openrouter.ai" in route["base_url"]:
        headers["HTTP-Referer"] = "http://localhost:8001"
        headers["X-Title"] = "paperasse"

    url = route["base_url"].rstrip("/") + "/chat/completions"

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.post(url, headers=headers, json=payload)
        duration_ms = int((time.time() - start) * 1000)
        if r.status_code >= 400:
            return {
                "ok": False, "response_json": None,
                "raw_text": r.text[:2000],
                "error": f"HTTP {r.status_code}: {r.text[:300]}",
                "duration_ms": duration_ms,
            }
        body = r.json()
        choices = body.get("choices") or []
        if not choices:
            return {"ok": False, "response_json": None, "raw_text": json.dumps(body)[:2000],
                    "error": "no choices", "duration_ms": duration_ms}
        msg = choices[0].get("message", {}) or {}
        # Les modèles thinking (Qwen 3.6, etc.) mettent souvent leur sortie dans
        # `reasoning_content` quand `content` est vide. On lit l'un ou l'autre.
        content = (msg.get("content") or "").strip()
        reasoning = (msg.get("reasoning_content") or "").strip()
        raw_text = content if content else reasoning
        parsed = _extract_json(raw_text)
        return {
            "ok": parsed is not None,
            "response_json": parsed,
            "raw_text": raw_text,
            "error": None if parsed else "json parse failed",
            "duration_ms": duration_ms,
        }
    except Exception as exc:
        duration_ms = int((time.time() - start) * 1000)
        return {"ok": False, "response_json": None, "raw_text": None,
                "error": f"{type(exc).__name__}: {exc}", "duration_ms": duration_ms}


async def run_all_routes(image_path: Path, system_prompt: str,
                         user_prompt: str = "Extrais les informations.",
                         routes: Optional[list[dict]] = None) -> dict[str, dict]:
    """Lance toutes les routes en parallèle. Retourne {route_name: result}."""
    routes = routes or config.ROUTES
    tasks = [call_route(r, image_path, system_prompt, user_prompt) for r in routes]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    out: dict[str, dict] = {}
    for route, res in zip(routes, results):
        if isinstance(res, Exception):
            out[route["name"]] = {"ok": False, "response_json": None, "raw_text": None,
                                  "error": f"{type(res).__name__}: {res}", "duration_ms": 0}
        else:
            out[route["name"]] = res
    return out
