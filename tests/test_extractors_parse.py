"""_extract_json : robustness sur cas typiques de retour LLM."""
from __future__ import annotations


def test_clean_json():
    from backend.extractors import _extract_json
    out = _extract_json('{"a": 1, "b": "x"}')
    assert out == {"a": 1, "b": "x"}


def test_json_in_markdown_fence():
    from backend.extractors import _extract_json
    txt = "Voici la réponse :\n```json\n{\"k\":42}\n```\nfin."
    assert _extract_json(txt) == {"k": 42}


def test_json_with_trailing_commas():
    from backend.extractors import _extract_json
    txt = '{"a": 1, "b": [1,2,3,], }'
    assert _extract_json(txt) == {"a": 1, "b": [1, 2, 3]}


def test_garbage_returns_none():
    from backend.extractors import _extract_json
    assert _extract_json("rien à parser ici") is None


def test_empty_string_returns_none():
    from backend.extractors import _extract_json
    assert _extract_json("") is None


def test_json_embedded_in_prose():
    from backend.extractors import _extract_json
    txt = "Bla bla bla. Voici: {\"x\": 9, \"y\": null} et c'est tout."
    assert _extract_json(txt) == {"x": 9, "y": None}
