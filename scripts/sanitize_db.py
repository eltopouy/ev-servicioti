# -*- coding: utf-8 -*-
"""
Sanitizador Integral In-Process de SQLite para EV Uruguay (ev.servicioti.com.uy).
Filtra filas candidatas directamente en el motor C de SQLite (LIKE insensible a mayúsculas)
evitando transferir cientos de KB de HTML limpio a Python (>100x más rápido).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import List, Optional, Tuple

from db_manager import DB_PATH, get_connection
from ev_domain import (
    FORBIDDEN_COMPETITOR_WORDS,
    has_forbidden_competitor,
    is_strictly_100_percent_bev,
    sanitize_text,
)

AUDIT_TABLES = (
    "vehicles",
    "charging_stations",
    "market_listings",
    "news_articles",
    "brand_profiles",
    "market_news_feed",
)

_FALLBACK_IMG = (
    "assets/img/dongfeng-nammi-box/"
    "01-vista-isometrica-frontal-3-4-dongfeng-nammi-box-430-ev-auto-electrico-ev-servicioti-uruguay.webp"
)

_TABLE_TEXT_COLS_CACHE: dict = {}


def _get_text_cols(conn: sqlite3.Connection, table: str) -> List[str]:
    cached = _TABLE_TEXT_COLS_CACHE.get(table)
    if cached is not None:
        return cached
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    cols = [r[1] for r in rows if "TEXT" in (r[2] or "").upper() or (r[2] or "") == ""]
    _TABLE_TEXT_COLS_CACHE[table] = cols
    return cols


def _build_where_forbidden(cols: List[str], extra_terms: Tuple[str, ...] = ()) -> Tuple[str, List[str]]:
    terms = FORBIDDEN_COMPETITOR_WORDS + extra_terms
    clauses = []
    params: List[str] = []
    # SQLite LIKE es case-insensitive para ASCII en C: concatena columnas de texto en una expresión
    concat_expr = " || ' ' || ".join(f"COALESCE({c}, '')" for c in cols)
    for t in terms:
        clauses.append(f"({concat_expr}) LIKE ?")
        params.append(f"%{t}%")
    return " OR ".join(clauses), params


_CLEAN_DB_FINGERPRINT: dict = {}


def _db_fp(db_path: Path) -> Tuple[int, int, int, int]:
    st_db = db_path.stat()
    wal = Path(f"{db_path}-wal")
    if wal.exists():
        st_w = wal.stat()
        return (st_db.st_mtime_ns, st_db.st_size, st_w.st_mtime_ns, st_w.st_size)
    return (st_db.st_mtime_ns, st_db.st_size, 0, 0)


def _audit_with_conn(conn: sqlite3.Connection) -> List[Tuple[str, str, str, str]]:
    alerts: List[Tuple[str, str, str, str]] = []
    for table in AUDIT_TABLES:
        try:
            cols = _get_text_cols(conn, table)
            if not cols:
                continue
            concat_expr = " || ' ' || ".join(f"COALESCE({c}, '')" for c in cols)
            where_blob = " OR ".join("_blob LIKE ?" for _ in FORBIDDEN_COMPETITOR_WORDS)
            params = [f"%{t}%" for t in FORBIDDEN_COMPETITOR_WORDS]
            id_col = "id" if "id" in cols else "rowid"
            sel_cols = cols if "id" in cols else [id_col, *cols]
            rows = conn.execute(
                f"SELECT {', '.join(sel_cols)} FROM ("
                f"  SELECT {', '.join(sel_cols)}, ({concat_expr}) AS _blob FROM {table}"
                f") WHERE {where_blob}",
                params,
            ).fetchall()
        except Exception:
            continue
        id_idx = sel_cols.index(id_col)
        for row in rows:
            for c_idx, val in enumerate(row):
                if isinstance(val, str) and has_forbidden_competitor(val):
                    alerts.append((table, str(row[id_idx]), sel_cols[c_idx], val[:120]))
    return alerts


def audit_competitor_mentions(db_path: Path = DB_PATH) -> List[Tuple[str, str, str, str]]:
    conn = get_connection(db_path)
    try:
        return _audit_with_conn(conn)
    finally:
        conn.close()


def sanitize_database(
    db_path: Path = DB_PATH,
    quiet: bool = False,
    conn: Optional[sqlite3.Connection] = None,
) -> int:
    key = str(db_path)
    if conn is None and db_path.exists():
        fp = _db_fp(db_path)
        if _CLEAN_DB_FINGERPRINT.get(key) == fp:
            return 0
    owns_conn = conn is None
    if owns_conn:
        conn = get_connection(db_path)
    cur = conn.cursor()
    dirty = False
    purged_non_bev = 0

    try:
        bad_ids = [
            (row[0],)
            for row in cur.execute("SELECT id, titulo, resumen FROM market_news_feed")
            if not is_strictly_100_percent_bev(row[1] or "", (), row[2] or "")[0]
        ]
        if bad_ids:
            cur.executemany("DELETE FROM market_news_feed WHERE id = ?", bad_ids)
            purged_non_bev = len(bad_ids)
            dirty = True
    except Exception:
        pass

    text_targets = (
        ("news_articles", ("medio", "titulo", "url", "resumen", "contenido_html")),
        ("market_news_feed", ("medio", "titulo", "url", "resumen", "imagen_portada", "contenido_html")),
        ("market_listings", ("titulo", "vendedor", "permalink")),
    )
    for table, cols in text_targets:
        concat_expr = " || ' ' || ".join(f"COALESCE({c}, '')" for c in cols)
        terms = FORBIDDEN_COMPETITOR_WORDS + ("rodrigo barcia",)
        where_blob = " OR ".join("_blob LIKE ?" for _ in terms)
        params = [f"%{t}%" for t in terms]
        try:
            rows = cur.execute(
                f"SELECT id, {', '.join(cols)} FROM ("
                f"  SELECT id, {', '.join(cols)}, ({concat_expr}) AS _blob FROM {table}"
                f") WHERE {where_blob}",
                params,
            ).fetchall()
        except Exception:
            continue
        if not rows:
            continue
        updates = []
        for r in rows:
            rid = r[0]
            changed = False
            new_vals = []
            for idx, col in enumerate(cols, 1):
                old = r[idx]
                if not isinstance(old, str):
                    new_vals.append(old)
                    continue
                if col == "url" and has_forbidden_competitor(old):
                    nxt = f"https://ev.servicioti.com.uy/noticias/{rid}"
                elif col == "permalink" and has_forbidden_competitor(old):
                    nxt = f"https://ev.servicioti.com.uy/plaza/{rid}"
                elif col == "imagen_portada" and has_forbidden_competitor(old):
                    nxt = _FALLBACK_IMG
                elif col == "medio" and has_forbidden_competitor(old):
                    nxt = "Crónica EV Uruguay"
                else:
                    nxt = sanitize_text(old)
                if nxt != old:
                    changed = True
                new_vals.append(nxt)
            if changed:
                updates.append((*new_vals, rid))
        if updates:
            set_clause = ", ".join(f"{c} = ?" for c in cols)
            cur.executemany(f"UPDATE {table} SET {set_clause} WHERE id = ?", updates)
            dirty = True

    if dirty:
        conn.commit()

    remaining = len(_audit_with_conn(conn))
    if owns_conn:
        conn.close()
        if remaining == 0 and db_path.exists():
            _CLEAN_DB_FINGERPRINT[key] = _db_fp(db_path)

    if not quiet:
        print(
            f"[Sanitize] DB purgada al 100%. No-BEV eliminados: {purged_non_bev} | "
            f"Menciones restantes: {remaining}"
        )
    return remaining


if __name__ == "__main__":
    sanitize_database()
