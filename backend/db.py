"""SQLite layer : schema, helpers, FTS5.

10 tables + 2 FTS5 + 6 triggers de synchro.
- Le plan original prévoyait 9 tables ; on ajoute `document_run` pour stocker
  les sorties par route LLM (comme l'existant `runs` dans image-invoice-processor),
  nécessaire dès le Lot 1 pour la divergence multi-route à l'UI.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from . import config


SCHEMA = """
CREATE TABLE IF NOT EXISTS tiers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT NOT NULL,                          -- 'client' | 'fournisseur' | 'both'
    type TEXT,                                    -- 'particulier' | 'entreprise'
    nom TEXT NOT NULL,
    siret TEXT,
    email TEXT,
    tel TEXT,
    adresse TEXT,
    notes TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dossier (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id INTEGER NOT NULL REFERENCES tiers(id),
    type TEXT NOT NULL DEFAULT 'intervention',   -- 'intervention' | 'abonnement' | 'autre'
    titre TEXT,
    statut TEXT NOT NULL DEFAULT 'ouvert',
    notes TEXT,
    created_at TEXT NOT NULL,
    closed_at TEXT
);

CREATE TABLE IF NOT EXISTS item (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    qr_code TEXT UNIQUE,
    type TEXT,
    designation TEXT,
    texte_extrait TEXT,
    etat TEXT NOT NULL DEFAULT 'inventaire',
    qty REAL NOT NULL DEFAULT 1,
    plateforme TEXT,
    numero_commande_externe TEXT,
    source_dossier_id INTEGER REFERENCES dossier(id),
    cout_achat_ht REAL,
    notes TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS item_photo (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER NOT NULL REFERENCES item(id) ON DELETE CASCADE,
    path TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS document (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL,
    path TEXT,
    raw_text TEXT,
    extracted_fields TEXT,
    validated INTEGER NOT NULL DEFAULT 0,
    date_doc TEXT,
    ht_total REAL,
    tva_total REAL,
    ttc_total REAL,
    devise TEXT DEFAULT 'EUR',
    tiers_id INTEGER REFERENCES tiers(id),
    dossier_id INTEGER REFERENCES dossier(id),
    abonnement_id INTEGER,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS document_run (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES document(id) ON DELETE CASCADE,
    route TEXT NOT NULL,
    model TEXT NOT NULL,
    response_json TEXT,
    raw_text TEXT,
    ok INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    duration_ms INTEGER,
    created_at TEXT NOT NULL,
    UNIQUE(document_id, route)
);

CREATE TABLE IF NOT EXISTS communication (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tiers_id INTEGER REFERENCES tiers(id),
    dossier_id INTEGER REFERENCES dossier(id),
    canal TEXT NOT NULL,
    direction TEXT NOT NULL,
    contenu TEXT,
    pj_count INTEGER DEFAULT 0,
    ts TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dossier_item (
    dossier_id INTEGER NOT NULL REFERENCES dossier(id),
    item_id INTEGER NOT NULL REFERENCES item(id),
    qty_consommee REAL NOT NULL DEFAULT 1,
    cout_unitaire_ht REAL,
    notes TEXT,
    PRIMARY KEY (dossier_id, item_id)
);

CREATE TABLE IF NOT EXISTS document_item (
    document_id INTEGER NOT NULL REFERENCES document(id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL REFERENCES item(id) ON DELETE CASCADE,
    role TEXT,                                    -- 'principal' | 'photo' | 'reference' | NULL
    PRIMARY KEY (document_id, item_id)
);

CREATE TABLE IF NOT EXISTS abonnement (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tiers_id INTEGER NOT NULL REFERENCES tiers(id),
    direction TEXT NOT NULL,                      -- 'subi' | 'propose'
    libelle TEXT NOT NULL,
    reference_externe TEXT,
    frequence TEXT NOT NULL,                      -- 'mensuelle' | 'trimestrielle' | 'annuelle'
    montant_recurrent_ttc REAL,
    taux_tva REAL,
    date_debut TEXT NOT NULL,
    date_fin TEXT,
    prochaine_echeance TEXT,
    paiement_mode TEXT,
    notes TEXT,
    actif INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_dossier_client ON dossier(client_id);
CREATE INDEX IF NOT EXISTS idx_item_etat ON item(etat);
CREATE INDEX IF NOT EXISTS idx_item_cmd ON item(plateforme, numero_commande_externe);
CREATE INDEX IF NOT EXISTS idx_item_source ON item(source_dossier_id);
CREATE INDEX IF NOT EXISTS idx_doc_dossier ON document(dossier_id);
CREATE INDEX IF NOT EXISTS idx_doc_tiers ON document(tiers_id);
CREATE INDEX IF NOT EXISTS idx_doc_type ON document(type);
CREATE INDEX IF NOT EXISTS idx_run_doc ON document_run(document_id);
CREATE INDEX IF NOT EXISTS idx_comm_dossier ON communication(dossier_id);
CREATE INDEX IF NOT EXISTS idx_comm_tiers ON communication(tiers_id);
CREATE INDEX IF NOT EXISTS idx_di_doc ON document_item(document_id);
CREATE INDEX IF NOT EXISTS idx_di_item ON document_item(item_id);
CREATE INDEX IF NOT EXISTS idx_abo_tiers ON abonnement(tiers_id);
CREATE INDEX IF NOT EXISTS idx_abo_actif ON abonnement(actif, prochaine_echeance);
"""

FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS item_fts USING fts5(
    texte_extrait, designation,
    content='item', content_rowid='id'
);

CREATE VIRTUAL TABLE IF NOT EXISTS doc_fts USING fts5(
    raw_text,
    content='document', content_rowid='id'
);

CREATE TRIGGER IF NOT EXISTS item_ai AFTER INSERT ON item BEGIN
    INSERT INTO item_fts(rowid, texte_extrait, designation)
    VALUES (new.id, COALESCE(new.texte_extrait, ''), COALESCE(new.designation, ''));
END;

CREATE TRIGGER IF NOT EXISTS item_ad AFTER DELETE ON item BEGIN
    INSERT INTO item_fts(item_fts, rowid, texte_extrait, designation)
    VALUES ('delete', old.id, COALESCE(old.texte_extrait, ''), COALESCE(old.designation, ''));
END;

CREATE TRIGGER IF NOT EXISTS item_au AFTER UPDATE ON item BEGIN
    INSERT INTO item_fts(item_fts, rowid, texte_extrait, designation)
    VALUES ('delete', old.id, COALESCE(old.texte_extrait, ''), COALESCE(old.designation, ''));
    INSERT INTO item_fts(rowid, texte_extrait, designation)
    VALUES (new.id, COALESCE(new.texte_extrait, ''), COALESCE(new.designation, ''));
END;

CREATE TRIGGER IF NOT EXISTS doc_ai AFTER INSERT ON document BEGIN
    INSERT INTO doc_fts(rowid, raw_text) VALUES (new.id, COALESCE(new.raw_text, ''));
END;

CREATE TRIGGER IF NOT EXISTS doc_ad AFTER DELETE ON document BEGIN
    INSERT INTO doc_fts(doc_fts, rowid, raw_text) VALUES ('delete', old.id, COALESCE(old.raw_text, ''));
END;

CREATE TRIGGER IF NOT EXISTS doc_au AFTER UPDATE ON document BEGIN
    INSERT INTO doc_fts(doc_fts, rowid, raw_text) VALUES ('delete', old.id, COALESCE(old.raw_text, ''));
    INSERT INTO doc_fts(rowid, raw_text) VALUES (new.id, COALESCE(new.raw_text, ''));
END;
"""


@contextmanager
def conn():
    c = sqlite3.connect(config.DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA foreign_keys=ON")
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init_db() -> None:
    with conn() as c:
        c.executescript(SCHEMA)
        c.executescript(FTS_SCHEMA)


def now() -> str:
    """Horodatage UTC ISO 8601 naïf (sans suffixe TZ), pour rester compatible
    avec les valeurs déjà stockées par les versions précédentes."""
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")


def new_uuid() -> str:
    return uuid.uuid4().hex


def _row(r: Optional[sqlite3.Row]) -> Optional[dict]:
    return dict(r) if r else None


def _rows(rs: Iterable[sqlite3.Row]) -> list[dict]:
    return [dict(r) for r in rs]


def _decode_json(d: Optional[dict], key: str) -> None:
    if d and d.get(key):
        try:
            d[key] = json.loads(d[key])
        except (json.JSONDecodeError, TypeError):
            pass


# ---------- tiers ----------

def tiers_create(role: str, nom: str, **kwargs: Any) -> int:
    cols = ["role", "nom", "created_at"]
    vals: list[Any] = [role, nom, now()]
    for k in ("type", "siret", "email", "tel", "adresse", "notes"):
        if k in kwargs and kwargs[k] is not None:
            cols.append(k)
            vals.append(kwargs[k])
    placeholders = ",".join("?" * len(cols))
    with conn() as c:
        cur = c.execute(f"INSERT INTO tiers ({','.join(cols)}) VALUES ({placeholders})", vals)
        return cur.lastrowid or 0


def tiers_get(tiers_id: int) -> Optional[dict]:
    with conn() as c:
        return _row(c.execute("SELECT * FROM tiers WHERE id=?", (tiers_id,)).fetchone())


def tiers_get_by_nom(nom: str) -> Optional[dict]:
    with conn() as c:
        return _row(c.execute("SELECT * FROM tiers WHERE LOWER(nom)=LOWER(?)", (nom,)).fetchone())


def tiers_list(role: Optional[str] = None, q: Optional[str] = None) -> list[dict]:
    sql = "SELECT * FROM tiers WHERE 1=1"
    args: list[Any] = []
    if role:
        sql += " AND (role=? OR role='both')"
        args.append(role)
    if q:
        sql += " AND LOWER(nom) LIKE ?"
        args.append(f"%{q.lower()}%")
    sql += " ORDER BY nom"
    with conn() as c:
        return _rows(c.execute(sql, args).fetchall())


def tiers_find_or_create(nom: str, role: str, type_: Optional[str] = None,
                          **kwargs: Any) -> int:
    """Lookup case-insensitive sur nom. Si trouvé, met à jour le role en 'both'
    quand l'existant a un role différent (ex: existait en 'fournisseur', on
    voit maintenant un Document où il est 'client'). Sinon insère."""
    if not nom or not nom.strip():
        raise ValueError("tiers_find_or_create: nom vide")
    nom = nom.strip()
    existing = tiers_get_by_nom(nom)
    if existing:
        if existing.get("role") not in (role, "both"):
            tiers_update(existing["id"], role="both")
        return existing["id"]
    return tiers_create(role=role, nom=nom, type=type_, **kwargs)


def tiers_update(tiers_id: int, **fields: Any) -> None:
    if not fields:
        return
    allowed = {"role", "type", "nom", "siret", "email", "tel", "adresse", "notes"}
    sets, args = [], []
    for k, v in fields.items():
        if k in allowed:
            sets.append(f"{k}=?")
            args.append(v)
    if not sets:
        return
    args.append(tiers_id)
    with conn() as c:
        c.execute(f"UPDATE tiers SET {','.join(sets)} WHERE id=?", args)


def tiers_full(tiers_id: int) -> Optional[dict]:
    """Tiers + dossiers liés (où il est client) + documents liés."""
    t = tiers_get(tiers_id)
    if not t:
        return None
    t["dossiers"] = dossiers_for_tiers(tiers_id)
    t["documents"] = documents_for_tiers(tiers_id)
    return t


# ---------- dossier ----------

def dossier_create(client_id: int, titre: Optional[str] = None,
                   type: str = "intervention", **kwargs: Any) -> int:
    with conn() as c:
        cur = c.execute(
            """INSERT INTO dossier (client_id, type, titre, statut, notes, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (client_id, type, titre, kwargs.get("statut", "ouvert"),
             kwargs.get("notes"), now()),
        )
        return cur.lastrowid or 0


def dossier_get(dossier_id: int) -> Optional[dict]:
    with conn() as c:
        return _row(c.execute("SELECT * FROM dossier WHERE id=?", (dossier_id,)).fetchone())


def dossier_list(statut: Optional[str] = None, type: Optional[str] = None,
                 client_id: Optional[int] = None) -> list[dict]:
    sql = "SELECT * FROM dossier WHERE 1=1"
    args: list[Any] = []
    if statut:
        sql += " AND statut=?"
        args.append(statut)
    if type:
        sql += " AND type=?"
        args.append(type)
    if client_id is not None:
        sql += " AND client_id=?"
        args.append(client_id)
    sql += " ORDER BY created_at DESC"
    with conn() as c:
        return _rows(c.execute(sql, args).fetchall())


def dossier_update(dossier_id: int, **fields: Any) -> None:
    if not fields:
        return
    allowed = {"type", "titre", "statut", "notes", "closed_at"}
    sets, args = [], []
    for k, v in fields.items():
        if k in allowed:
            sets.append(f"{k}=?")
            args.append(v)
    if not sets:
        return
    args.append(dossier_id)
    with conn() as c:
        c.execute(f"UPDATE dossier SET {','.join(sets)} WHERE id=?", args)


def dossier_link_item(dossier_id: int, item_id: int, qty_consommee: float = 1.0,
                       cout_unitaire_ht: Optional[float] = None,
                       notes: Optional[str] = None) -> None:
    """UPSERT : si déjà lié, met à jour qty/coût/notes."""
    with conn() as c:
        c.execute(
            """INSERT INTO dossier_item (dossier_id, item_id, qty_consommee, cout_unitaire_ht, notes)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(dossier_id, item_id) DO UPDATE SET
                 qty_consommee=excluded.qty_consommee,
                 cout_unitaire_ht=excluded.cout_unitaire_ht,
                 notes=excluded.notes""",
            (dossier_id, item_id, qty_consommee, cout_unitaire_ht, notes),
        )


def dossier_unlink_item(dossier_id: int, item_id: int) -> None:
    with conn() as c:
        c.execute("DELETE FROM dossier_item WHERE dossier_id=? AND item_id=?",
                  (dossier_id, item_id))


def dossier_items(dossier_id: int) -> list[dict]:
    """Items consommés sur le dossier, joints avec dossier_item.qty_consommee/cout_unitaire_ht."""
    with conn() as c:
        return _rows(c.execute(
            """SELECT i.*, di.qty_consommee, di.cout_unitaire_ht AS cout_link, di.notes AS link_notes
                 FROM item i
                 JOIN dossier_item di ON di.item_id=i.id
                WHERE di.dossier_id=?
                ORDER BY i.id""",
            (dossier_id,)
        ).fetchall())


def dossier_full(dossier_id: int) -> Optional[dict]:
    """Dossier + client + items consommés + documents liés."""
    d = dossier_get(dossier_id)
    if not d:
        return None
    d["client"] = tiers_get(d["client_id"])
    d["items_consommes"] = dossier_items(dossier_id)
    d["documents"] = documents_for_dossier(dossier_id)
    return d


def documents_for_dossier(dossier_id: int) -> list[dict]:
    with conn() as c:
        out = _rows(c.execute(
            "SELECT * FROM document WHERE dossier_id=? ORDER BY created_at DESC",
            (dossier_id,)
        ).fetchall())
    for d in out:
        _decode_json(d, "extracted_fields")
    return out


def documents_for_tiers(tiers_id: int) -> list[dict]:
    with conn() as c:
        out = _rows(c.execute(
            "SELECT * FROM document WHERE tiers_id=? ORDER BY created_at DESC",
            (tiers_id,)
        ).fetchall())
    for d in out:
        _decode_json(d, "extracted_fields")
    return out


def dossiers_for_tiers(tiers_id: int) -> list[dict]:
    with conn() as c:
        return _rows(c.execute(
            "SELECT * FROM dossier WHERE client_id=? ORDER BY created_at DESC",
            (tiers_id,)
        ).fetchall())


# ---------- item ----------

def item_create(designation: Optional[str] = None, **kwargs: Any) -> int:
    cols = ["designation", "created_at"]
    vals: list[Any] = [designation, now()]
    for k in ("qr_code", "type", "texte_extrait", "etat", "qty", "plateforme",
              "numero_commande_externe", "source_dossier_id", "cout_achat_ht", "notes"):
        if k in kwargs and kwargs[k] is not None:
            cols.append(k)
            vals.append(kwargs[k])
    placeholders = ",".join("?" * len(cols))
    with conn() as c:
        cur = c.execute(f"INSERT INTO item ({','.join(cols)}) VALUES ({placeholders})", vals)
        return cur.lastrowid or 0


def item_get(item_id: int) -> Optional[dict]:
    with conn() as c:
        return _row(c.execute("SELECT * FROM item WHERE id=?", (item_id,)).fetchone())


def item_list(etat: Optional[str] = None, plateforme: Optional[str] = None) -> list[dict]:
    sql = "SELECT * FROM item WHERE 1=1"
    args: list[Any] = []
    if etat:
        sql += " AND etat=?"
        args.append(etat)
    if plateforme:
        sql += " AND plateforme=?"
        args.append(plateforme)
    sql += " ORDER BY created_at DESC"
    with conn() as c:
        return _rows(c.execute(sql, args).fetchall())


def item_update(item_id: int, **fields: Any) -> None:
    if not fields:
        return
    allowed = {"qr_code", "type", "designation", "texte_extrait", "etat", "qty",
               "plateforme", "numero_commande_externe", "source_dossier_id",
               "cout_achat_ht", "notes"}
    sets = []
    args: list[Any] = []
    for k, v in fields.items():
        if k in allowed:
            sets.append(f"{k}=?")
            args.append(v)
    if not sets:
        return
    args.append(item_id)
    with conn() as c:
        c.execute(f"UPDATE item SET {','.join(sets)} WHERE id=?", args)


def item_photos(item_id: int) -> list[dict]:
    with conn() as c:
        return _rows(c.execute(
            "SELECT * FROM item_photo WHERE item_id=? ORDER BY created_at", (item_id,)
        ).fetchall())


def item_photo_add(item_id: int, path: str) -> int:
    with conn() as c:
        cur = c.execute(
            "INSERT INTO item_photo (item_id, path, created_at) VALUES (?, ?, ?)",
            (item_id, path, now()),
        )
        return cur.lastrowid or 0


# ---------- document ----------

def document_create_staging(type_: str, path: Optional[str], raw_text: Optional[str] = None,
                            extracted_fields: Optional[dict] = None) -> int:
    with conn() as c:
        cur = c.execute(
            """INSERT INTO document (type, path, raw_text, extracted_fields,
                                     validated, created_at)
               VALUES (?, ?, ?, ?, 0, ?)""",
            (type_, path, raw_text,
             json.dumps(extracted_fields, ensure_ascii=False) if extracted_fields else None,
             now()),
        )
        return cur.lastrowid or 0


def document_get(doc_id: int) -> Optional[dict]:
    with conn() as c:
        d = _row(c.execute("SELECT * FROM document WHERE id=?", (doc_id,)).fetchone())
    _decode_json(d, "extracted_fields")
    return d


def document_list(type_: Optional[str] = None, validated: Optional[int] = None) -> list[dict]:
    sql = "SELECT * FROM document WHERE 1=1"
    args: list[Any] = []
    if type_:
        sql += " AND type=?"
        args.append(type_)
    if validated is not None:
        sql += " AND validated=?"
        args.append(validated)
    sql += " ORDER BY created_at DESC"
    with conn() as c:
        out = _rows(c.execute(sql, args).fetchall())
    for d in out:
        _decode_json(d, "extracted_fields")
    return out


def document_update(doc_id: int, **fields: Any) -> None:
    if not fields:
        return
    allowed = {"type", "raw_text", "extracted_fields", "validated", "date_doc",
               "ht_total", "tva_total", "ttc_total", "devise",
               "tiers_id", "dossier_id", "abonnement_id"}
    sets = []
    args: list[Any] = []
    for k, v in fields.items():
        if k not in allowed:
            continue
        if k == "extracted_fields" and isinstance(v, dict):
            v = json.dumps(v, ensure_ascii=False)
        sets.append(f"{k}=?")
        args.append(v)
    if not sets:
        return
    args.append(doc_id)
    with conn() as c:
        c.execute(f"UPDATE document SET {','.join(sets)} WHERE id=?", args)


# ---------- document_run ----------

def run_upsert(document_id: int, route: str, model: str,
               response_json: Optional[dict], raw_text: Optional[str],
               ok: bool, error: Optional[str], duration_ms: int) -> None:
    with conn() as c:
        c.execute(
            """INSERT INTO document_run
                 (document_id, route, model, response_json, raw_text, ok, error, duration_ms, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(document_id, route) DO UPDATE SET
                 model=excluded.model,
                 response_json=excluded.response_json,
                 raw_text=excluded.raw_text,
                 ok=excluded.ok,
                 error=excluded.error,
                 duration_ms=excluded.duration_ms,
                 created_at=excluded.created_at""",
            (document_id, route, model,
             json.dumps(response_json, ensure_ascii=False) if response_json is not None else None,
             raw_text, 1 if ok else 0, error, duration_ms, now()),
        )


def runs_for_document(document_id: int) -> list[dict]:
    with conn() as c:
        out = _rows(c.execute(
            "SELECT * FROM document_run WHERE document_id=? ORDER BY route",
            (document_id,)
        ).fetchall())
    for r in out:
        _decode_json(r, "response_json")
    return out


# ---------- document_item link ----------

def document_item_link(document_id: int, item_id: int, role: Optional[str] = None) -> None:
    with conn() as c:
        c.execute(
            """INSERT OR IGNORE INTO document_item (document_id, item_id, role)
               VALUES (?, ?, ?)""",
            (document_id, item_id, role),
        )


def items_for_document(document_id: int) -> list[dict]:
    with conn() as c:
        return _rows(c.execute(
            """SELECT i.*, di.role AS link_role
                 FROM item i
                 JOIN document_item di ON di.item_id=i.id
                WHERE di.document_id=?
                ORDER BY i.id""",
            (document_id,)
        ).fetchall())


def documents_for_item(item_id: int) -> list[dict]:
    with conn() as c:
        out = _rows(c.execute(
            """SELECT d.*, di.role AS link_role
                 FROM document d
                 JOIN document_item di ON di.document_id=d.id
                WHERE di.item_id=?
                ORDER BY d.created_at DESC""",
            (item_id,)
        ).fetchall())
    for d in out:
        _decode_json(d, "extracted_fields")
    return out


# ---------- search FTS ----------

def search_items(q: str, limit: int = 50) -> list[dict]:
    if not q.strip():
        return []
    with conn() as c:
        return _rows(c.execute(
            """SELECT i.*, bm25(item_fts) AS rank
                 FROM item_fts
                 JOIN item i ON i.id = item_fts.rowid
                WHERE item_fts MATCH ?
                ORDER BY rank
                LIMIT ?""",
            (_fts_query(q), limit),
        ).fetchall())


def search_documents(q: str, limit: int = 50) -> list[dict]:
    if not q.strip():
        return []
    with conn() as c:
        out = _rows(c.execute(
            """SELECT d.*, bm25(doc_fts) AS rank
                 FROM doc_fts
                 JOIN document d ON d.id = doc_fts.rowid
                WHERE doc_fts MATCH ?
                ORDER BY rank
                LIMIT ?""",
            (_fts_query(q), limit),
        ).fetchall())
    for d in out:
        _decode_json(d, "extracted_fields")
    return out


def _fts_query(q: str) -> str:
    """Sanitize user input for FTS5 MATCH : on retire les caractères qui peuvent
    casser le parser, on quote chaque token pour matcher en littéral."""
    tokens = [t for t in (s.strip().strip('"') for s in q.split()) if t]
    if not tokens:
        return '""'
    return " AND ".join(f'"{t.replace(chr(34), "")}"' for t in tokens)


# ---------- stats ----------

def next_numero(prefix: str, annee: Optional[int] = None) -> str:
    """Format `{prefix}-{YYYY}-{NNNN}`. Le numéro vit dans
    `extracted_fields.numero_externe` (pas une colonne dédiée), donc on lit
    via json_extract et on calcule en Python."""
    if annee is None:
        annee = datetime.now(timezone.utc).year
    target_prefix = f"{prefix}-{annee}-"
    with conn() as c:
        rows = c.execute(
            "SELECT json_extract(extracted_fields, '$.numero_externe') AS num "
            "FROM document "
            "WHERE json_extract(extracted_fields, '$.numero_externe') LIKE ?",
            (f"{target_prefix}%",)
        ).fetchall()

    def _suffix(v: Any) -> int:
        try:
            return int(str(v).rsplit("-", 1)[-1])
        except (ValueError, IndexError):
            return 0

    n = max((_suffix(r["num"]) for r in rows if r["num"]), default=0)
    return f"{prefix}-{annee}-{n + 1:04d}"


def next_devis_numero(annee: Optional[int] = None) -> str:
    return next_numero("DEV", annee)


def stats() -> dict:
    with conn() as c:
        total_docs = c.execute("SELECT COUNT(*) AS n FROM document").fetchone()["n"]
        total_items = c.execute("SELECT COUNT(*) AS n FROM item").fetchone()["n"]
        items_by_etat = {r["etat"]: r["n"] for r in c.execute(
            "SELECT etat, COUNT(*) AS n FROM item GROUP BY etat"
        ).fetchall()}
        docs_by_type = {r["type"]: r["n"] for r in c.execute(
            "SELECT type, COUNT(*) AS n FROM document GROUP BY type"
        ).fetchall()}
        docs_pending = c.execute(
            "SELECT COUNT(*) AS n FROM document WHERE validated=0"
        ).fetchone()["n"]
    return {
        "total_documents": total_docs,
        "total_items": total_items,
        "items_by_etat": items_by_etat,
        "docs_by_type": docs_by_type,
        "documents_pending": docs_pending,
    }
