# -*- coding: utf-8 -*-
"""Capa de almacenamiento SQLite (WAL), sanitización in-process y exportación compacta JSON/JS."""
from __future__ import annotations

import json, sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from ev_domain import FORBIDDEN_COMPETITOR_WORDS, build_brand_lookup, has_forbidden_competitor, is_strictly_100_percent_bev, resolve_brand_profile, sanitize_text

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH, JSON_OUTPUT, JS_OUTPUT, BRANDS_OUTPUT = DATA_DIR / "ev_uruguay.db", DATA_DIR / "ev_data.json", DATA_DIR / "ev_data.js", DATA_DIR / "brand_profiles.json"
AUDIT_TABLES = ("vehicles", "charging_stations", "market_listings", "news_articles", "brand_profiles", "market_news_feed")
_FALLBACK_IMG = "assets/img/dongfeng-nammi-box/01-vista-isometrica-frontal-3-4-dongfeng-nammi-box-430-ev-auto-electrico-ev-servicioti-uruguay.webp"
_VEHICLE_COLS = "id,tipo,marca,modelo,version,precio_usd,autonomia_km,bateria_kwh,potencia,par_motor_nm,aceleracion_0_100,velocidad_maxima,tiempo_carga_ac,tiempo_carga_dc,dimensiones,peso_kg,capacidad_baul_l,conector,garantia_vehiculo,garantia_bateria,homologado_ursea,link_fabricante,imagen_oficial_url,galeria_json,especificaciones_json,es_top_ventas,ventas_rank,unidades_anuales,periodo_ranking,service_intervalo_km,service_costo_usd,service_taller_oficial,patente_anual_estimada_uyu,seguro_anual_estimado_uyu,mantenimiento_detalle_json,bateria_tipo,bateria_quimica,bateria_fabricante,bateria_refrigeracion,bateria_voltaje,anio_origen"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS vehicles (id TEXT PRIMARY KEY,tipo TEXT NOT NULL,marca TEXT NOT NULL,modelo TEXT NOT NULL,version TEXT,precio_usd REAL NOT NULL,autonomia_km INTEGER,bateria_kwh REAL,potencia TEXT,par_motor_nm INTEGER,aceleracion_0_100 TEXT,velocidad_maxima TEXT,tiempo_carga_ac TEXT,tiempo_carga_dc TEXT,dimensiones TEXT,peso_kg INTEGER,capacidad_baul_l INTEGER,conector TEXT,garantia_vehiculo TEXT,garantia_bateria TEXT,homologado_ursea INTEGER DEFAULT 1,link_fabricante TEXT NOT NULL,imagen_oficial_url TEXT,galeria_json TEXT,especificaciones_json TEXT,es_top_ventas INTEGER DEFAULT 0,ventas_rank INTEGER,unidades_anuales INTEGER,periodo_ranking TEXT,fecha_actualizacion DATETIME DEFAULT CURRENT_TIMESTAMP,service_intervalo_km INTEGER DEFAULT 20000,service_costo_usd REAL DEFAULT 140.0,service_taller_oficial TEXT DEFAULT 'Taller Oficial del Importador',patente_anual_estimada_uyu REAL DEFAULT 0.0,seguro_anual_estimado_uyu REAL DEFAULT 0.0,mantenimiento_detalle_json TEXT DEFAULT '{}',bateria_tipo TEXT,bateria_quimica TEXT,bateria_fabricante TEXT,bateria_refrigeracion TEXT,bateria_voltaje TEXT,anio_origen INTEGER);
CREATE TABLE IF NOT EXISTS brand_profiles (id TEXT PRIMARY KEY,nombre TEXT NOT NULL,marcas_json TEXT,importador_oficial TEXT,direccion TEXT,sitio_oficial TEXT,instagram_handle TEXT,instagram_url TEXT,logo_path TEXT,fecha_actualizacion DATETIME DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS monthly_rankings (id INTEGER PRIMARY KEY AUTOINCREMENT,periodo TEXT NOT NULL,posicion INTEGER NOT NULL,vehicle_id TEXT,marca TEXT NOT NULL,modelo TEXT NOT NULL,unidades_mes INTEGER,unidades_acumuladas INTEGER,cuota_mercado_pct REAL,fuente TEXT DEFAULT 'ACAU / SUCIVE Uruguay',fecha_registro DATETIME DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS market_listings (id TEXT PRIMARY KEY,tipo TEXT NOT NULL,marca TEXT,modelo TEXT,titulo TEXT NOT NULL,precio REAL NOT NULL,moneda TEXT DEFAULT 'USD',es_0km INTEGER DEFAULT 1,vendedor TEXT,es_tienda_oficial INTEGER DEFAULT 0,permalink TEXT NOT NULL,thumbnail TEXT,ubicacion TEXT,fecha_registro DATETIME DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS news_articles (id TEXT PRIMARY KEY,medio TEXT NOT NULL,titulo TEXT NOT NULL,url TEXT NOT NULL UNIQUE,fecha_publicacion DATETIME,resumen TEXT,marcas_mencionadas TEXT,imagen_portada TEXT,galeria_json TEXT DEFAULT '[]',contenido_html TEXT,fecha_registro DATETIME DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS market_news_feed (id TEXT PRIMARY KEY,medio TEXT,titulo TEXT,url TEXT UNIQUE,fecha_publicacion TEXT,resumen TEXT,marcas_mencionadas TEXT,imagen_portada TEXT,contenido_html TEXT);
CREATE TABLE IF NOT EXISTS charging_stations (id TEXT PRIMARY KEY,operador TEXT NOT NULL,nombre TEXT NOT NULL,direccion TEXT,departamento TEXT,latitud REAL NOT NULL,longitud REAL NOT NULL,conectores TEXT,potencia_kw REAL,tipo_carga TEXT,fecha_actualizacion DATETIME DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS energy_tariffs (id TEXT PRIMARY KEY,categoria TEXT NOT NULL,nombre TEXT NOT NULL,unidad TEXT NOT NULL,precio REAL NOT NULL,consumo_tipico_100km REAL NOT NULL,descripcion TEXT,fuente_oficial TEXT,fecha_vigencia TEXT,fecha_actualizacion DATETIME DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS ursea_homologaciones (registro_ursea TEXT PRIMARY KEY,marca TEXT NOT NULL,modelo TEXT NOT NULL,version TEXT,titular TEXT,categoria TEXT,rendimiento_km_kwh REAL,consumo_wh_km REAL,autonomia_homologada_km INTEGER,quimica TEXT,fecha_aprobacion TEXT,estado TEXT,fecha_rastreo TEXT DEFAULT (datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS price_history (id INTEGER PRIMARY KEY AUTOINCREMENT,vehicle_id TEXT NOT NULL,marca TEXT NOT NULL,modelo TEXT NOT NULL,precio_anterior REAL NOT NULL,precio_nuevo REAL NOT NULL,variacion_usd REAL NOT NULL,variacion_pct REAL NOT NULL,fuente TEXT NOT NULL,motivo TEXT,fecha TEXT DEFAULT (datetime('now','localtime')));
CREATE INDEX IF NOT EXISTS idx_vehicles_tipo ON vehicles(tipo);
CREATE INDEX IF NOT EXISTS idx_vehicles_marca ON vehicles(marca);
CREATE INDEX IF NOT EXISTS idx_vehicles_top ON vehicles(es_top_ventas,ventas_rank);
CREATE INDEX IF NOT EXISTS idx_monthly_periodo ON monthly_rankings(periodo,posicion);
CREATE INDEX IF NOT EXISTS idx_news_fecha ON news_articles(fecha_publicacion DESC);
CREATE INDEX IF NOT EXISTS idx_feed_fecha ON market_news_feed(fecha_publicacion DESC);
"""

_WAL_INIT, _SCHEMA_INIT = set(), set()
_TEXT_COLS_CACHE: Dict[str, List[str]] = {}
_CLEAN_FP: Dict[str, Tuple[int, int, int, int]] = {}
_EXPORT_CACHE: Dict[str, Tuple[Tuple[int, int, int, int], Dict[str, Any]]] = {}


def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    p, key = Path(db_path), str(Path(db_path))
    if key not in _WAL_INIT:
        p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(key)
    conn.row_factory = sqlite3.Row
    if key not in _WAL_INIT:
        conn.executescript("PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA temp_store=MEMORY;")
        _WAL_INIT.add(key)
    return conn


def init_db(db_path: Path = DB_PATH, reset: bool = False) -> None:
    key = str(Path(db_path))
    if not reset and key in _SCHEMA_INIT and Path(db_path).exists():
        return
    with get_connection(db_path) as conn:
        if reset:
            conn.execute("DROP TABLE IF EXISTS vehicles;")
            _SCHEMA_INIT.discard(key)
        conn.executescript(SCHEMA_SQL)
    _SCHEMA_INIT.add(key)


def _db_fp(db_path: Path) -> Tuple[int, int, int, int]:
    st, wal = db_path.stat(), Path(f"{db_path}-wal")
    sw = wal.stat() if wal.exists() else None
    return (st.st_mtime_ns, st.st_size, sw.st_mtime_ns if sw else 0, sw.st_size if sw else 0)


def _safe_json(raw: Any, default: Any) -> Any:
    try:
        return json.loads(raw) if raw else default
    except Exception:
        return default


def _text_cols(conn: sqlite3.Connection, table: str) -> List[str]:
    if table not in _TEXT_COLS_CACHE:
        _TEXT_COLS_CACHE[table] = [r[1] for r in conn.execute(f"PRAGMA table_info({table})") if "TEXT" in (r[2] or "").upper() or not r[2]]
    return _TEXT_COLS_CACHE[table]


def _audit_conn(conn: sqlite3.Connection) -> List[Tuple[str, str, str, str]]:
    alerts, where_b, params = [], " OR ".join("_blob LIKE ?" for _ in FORBIDDEN_COMPETITOR_WORDS), [f"%{t}%" for t in FORBIDDEN_COMPETITOR_WORDS]
    for table in AUDIT_TABLES:
        try:
            if not (cols := _text_cols(conn, table)):
                continue
            concat = " || ' ' || ".join(f"COALESCE({c},'')" for c in cols)
            id_col = "id" if "id" in cols else "rowid"
            sel = cols if "id" in cols else [id_col, *cols]
            rows = conn.execute(f"SELECT {','.join(sel)} FROM (SELECT {','.join(sel)},({concat}) AS _blob FROM {table}) WHERE {where_b}", params).fetchall()
        except Exception:
            continue
        id_idx = sel.index(id_col)
        alerts.extend((table, str(row[id_idx]), sel[i], val[:120]) for row in rows for i, val in enumerate(row) if isinstance(val, str) and has_forbidden_competitor(val))
    return alerts


def audit_competitor_mentions(db_path: Path = DB_PATH) -> List[Tuple[str, str, str, str]]:
    conn = get_connection(db_path)
    try:
        return _audit_conn(conn)
    finally:
        conn.close()


def sanitize_database(db_path: Path = DB_PATH, quiet: bool = False, conn: Optional[sqlite3.Connection] = None) -> int:
    key = str(db_path)
    if conn is None and db_path.exists() and _CLEAN_FP.get(key) == _db_fp(db_path):
        return 0
    owns = conn is None
    conn = get_connection(db_path) if owns else conn
    cur, dirty, purged = conn.cursor(), False, 0
    try:
        if bad := [(r[0],) for r in cur.execute("SELECT id,titulo,resumen FROM market_news_feed") if not is_strictly_100_percent_bev(r[1] or "", (), r[2] or "")[0]]:
            cur.executemany("DELETE FROM market_news_feed WHERE id=?", bad)
            purged, dirty = len(bad), True
    except Exception:
        pass
    terms = FORBIDDEN_COMPETITOR_WORDS + ("rodrigo barcia",)
    where_b, params = " OR ".join("_blob LIKE ?" for _ in terms), [f"%{t}%" for t in terms]
    for table, cols in (("news_articles", ("medio", "titulo", "url", "resumen", "contenido_html")),
                        ("market_news_feed", ("medio", "titulo", "url", "resumen", "imagen_portada", "contenido_html")),
                        ("market_listings", ("titulo", "vendedor", "permalink"))):
        concat = " || ' ' || ".join(f"COALESCE({c},'')" for c in cols)
        try:
            rows = cur.execute(f"SELECT id,{','.join(cols)} FROM (SELECT id,{','.join(cols)},({concat}) AS _blob FROM {table}) WHERE {where_b}", params).fetchall()
        except Exception:
            continue
        updates = []
        for r in rows:
            rid, changed, vals = r[0], False, []
            for idx, col in enumerate(cols, 1):
                old = r[idx]
                if not isinstance(old, str):
                    vals.append(old); continue
                if has_forbidden_competitor(old) and col in ("url", "permalink", "imagen_portada", "medio"):
                    nxt = {"url": f"https://ev.servicioti.com.uy/noticias/{rid}", "permalink": f"https://ev.servicioti.com.uy/plaza/{rid}", "imagen_portada": _FALLBACK_IMG, "medio": "Crónica EV Uruguay"}[col]
                else:
                    nxt = sanitize_text(old)
                changed |= (nxt != old); vals.append(nxt)
            if changed:
                updates.append((*vals, rid))
        if updates:
            cur.executemany(f"UPDATE {table} SET {','.join(f'{c}=?' for c in cols)} WHERE id=?", updates); dirty = True
    if dirty:
        conn.commit()
    remaining = len(_audit_conn(conn))
    if owns:
        conn.close()
        if remaining == 0 and db_path.exists():
            _CLEAN_FP[key] = _db_fp(db_path)
    if not quiet:
        print(f"[Sanitize] No-BEV eliminados: {purged} | Menciones restantes: {remaining}")
    return remaining


def build_export_payload(db_path: Path = DB_PATH) -> Dict[str, Any]:
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        bps = [{**dict(r), "marcas_coincidentes": _safe_json(r["marcas_json"], [])} for r in cur.execute("SELECT id,nombre,marcas_json,importador_oficial,direccion,sitio_oficial,instagram_handle,instagram_url,logo_path FROM brand_profiles ORDER BY nombre ASC")]
        for bp in bps: bp.pop("marcas_json", None)
        blookup = build_brand_lookup(bps)
        vehicles, top_ids = [], []
        for row in cur.execute(f"SELECT {_VEHICLE_COLS} FROM vehicles ORDER BY CASE WHEN es_top_ventas=1 THEN ventas_rank ELSE 999 END ASC, tipo ASC, precio_usd ASC"):
            v = dict(row)
            v["galeria"] = _safe_json(v.pop("galeria_json", "[]"), [])
            v["especificaciones"] = _safe_json(v.pop("especificaciones_json", "{}"), {})
            if isinstance(mant := _safe_json(v.pop("mantenimiento_detalle_json", "{}"), {}), dict) and mant.get("tareas_incluidas"):
                v["service_tareas"] = mant["tareas_incluidas"]
            v["brand_id"] = resolve_brand_profile(v.get("marca"), blookup).get("id", "")
            if v.get("es_top_ventas") == 1: top_ids.append(v["id"])
            vehicles.append(v)
        market = [dict(r) for r in cur.execute("SELECT id,tipo,titulo,precio,moneda,vendedor,permalink,thumbnail,ubicacion FROM market_listings ORDER BY precio ASC")]
        news = [{k: v for k, v in dict(r).items() if k != "galeria_json"} | {"galeria": _safe_json(r["galeria_json"], [])} for r in cur.execute("SELECT id,medio,titulo,url,fecha_publicacion,resumen,marcas_mencionadas,imagen_portada,galeria_json FROM news_articles WHERE id LIKE 'cronica-%' ORDER BY fecha_publicacion DESC")]
        chargers = [dict(r) for r in cur.execute("SELECT id,operador,nombre,direccion,departamento,latitud,longitud,conectores,potencia_kw,tipo_carga FROM charging_stations")]
        tariffs = [dict(r) for r in cur.execute("SELECT id,categoria,nombre,unidad,precio,consumo_tipico_100km,fecha_vigencia FROM energy_tariffs")]
    return {
        "metadata": {"title": "EV Uruguay - Revista & Directorio de Movilidad Eléctrica", "subdomain": "https://ev.servicioti.com.uy", "author": "Andrés Franchi Ugartemendía (ServicioTI)", "total_vehicles": len(vehicles), "total_brands": len(bps), "total_market": len(market), "total_news": len(news), "total_chargers": len(chargers), "total_tariffs": len(tariffs)},
        "brand_profiles": bps, "vehicles": vehicles, "top_sales_ids": top_ids, "market_listings": market, "news": news, "chargers": chargers, "energy_tariffs": tariffs,
    }


def _write_if_changed(path: Path, data: bytes) -> None:
    if not (path.exists() and path.stat().st_size == len(data) and path.read_bytes() == data):
        path.write_bytes(data)


def export_db_to_json(db_path: Path = DB_PATH, quiet: bool = False, force: bool = False) -> Dict[str, Any]:
    key, fp = str(db_path), _db_fp(db_path)
    if not force and (cached := _EXPORT_CACHE.get(key)) and cached[0] == fp and JSON_OUTPUT.exists() and JS_OUTPUT.exists() and BRANDS_OUTPUT.exists():
        return cached[1]
    payload = build_export_payload(db_path)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    _write_if_changed(JSON_OUTPUT, raw)
    _write_if_changed(JS_OUTPUT, b"window.EV_DATA=" + raw + b";\n")
    _write_if_changed(BRANDS_OUTPUT, json.dumps(payload["brand_profiles"], ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    _EXPORT_CACHE[key] = (_db_fp(db_path), payload)
    if not quiet:
        m = payload["metadata"]
        print(f"[Export] {m['total_vehicles']} vehículos | {m['total_market']} avisos | {m['total_news']} crónicas | {m['total_chargers']} cargadores ({len(raw)/1024:.1f} KB)")
    return payload


if __name__ == "__main__":
    init_db(); sanitize_database(); export_db_to_json()
