"""Configuration pytest : isole la BDD + FILES_DIR dans un tmp par session."""
from __future__ import annotations

import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    """Redirige config.DB_PATH et FILES_DIR vers un tmp avant import des modules
    qui en dépendent. On patch après import puisque config est déjà chargé."""
    from backend import config as cfg
    data_dir = tmp_path / "data"
    files_dir = data_dir / "files"
    docs_dir = files_dir / "documents"
    items_dir = files_dir / "items"
    for d in (data_dir, files_dir, docs_dir, items_dir):
        d.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfg, "DATA_DIR", data_dir)
    monkeypatch.setattr(cfg, "DB_PATH", data_dir / "app.db")
    monkeypatch.setattr(cfg, "FILES_DIR", files_dir)
    monkeypatch.setattr(cfg, "DOCS_DIR", docs_dir)
    monkeypatch.setattr(cfg, "ITEMS_DIR", items_dir)
    yield
