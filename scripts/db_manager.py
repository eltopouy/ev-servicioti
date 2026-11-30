# -*- coding: utf-8 -*-
"""
Gestor de Base de Datos SQLite (WAL + Índices) para EV Uruguay (ev.servicioti.com.uy).
Autor: Andrés Franchi Ugartemendía (ServicioTI)
"""

import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "ev_uruguay.db"


_WAL_INITIALIZED: set = set()


def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    p = Path(db_path)
    key = str(p)
    if key not in _WAL_INITIALIZED:
        p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(key)
    conn.row_factory = sqlite3.Row
    if key not in _WAL_INITIALIZED:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA temp_store=MEMORY;")
        _WAL_INITIALIZED.add(key)
    return conn


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS vehicles (
    id TEXT PRIMARY KEY,
    tipo TEXT NOT NULL,
    marca TEXT NOT NULL,
    modelo TEXT NOT NULL,
    version TEXT,
    precio_usd REAL NOT NULL,
    autonomia_km INTEGER,
    bateria_kwh REAL,
    potencia TEXT,
    par_motor_nm INTEGER,
    aceleracion_0_100 TEXT,
    velocidad_maxima TEXT,
    tiempo_carga_ac TEXT,
    tiempo_carga_dc TEXT,
    dimensiones TEXT,
    peso_kg INTEGER,
    capacidad_baul_l INTEGER,
    conector TEXT,
    garantia_vehiculo TEXT,
    garantia_bateria TEXT,
    homologado_ursea INTEGER DEFAULT 1,
    link_fabricante TEXT NOT NULL,
    imagen_oficial_url TEXT,
    galeria_json TEXT,
    especificaciones_json TEXT,
    es_top_ventas INTEGER DEFAULT 0,
    ventas_rank INTEGER,
    unidades_anuales INTEGER,
    periodo_ranking TEXT,
    fecha_actualizacion DATETIME DEFAULT CURRENT_TIMESTAMP,
    service_intervalo_km INTEGER DEFAULT 20000,
    service_costo_usd REAL DEFAULT 140.0,
    service_taller_oficial TEXT DEFAULT 'Taller Oficial del Importador',
    patente_anual_estimada_uyu REAL DEFAULT 0.0,
    seguro_anual_estimado_uyu REAL DEFAULT 0.0,
    mantenimiento_detalle_json TEXT DEFAULT '{}',
    bateria_tipo TEXT,
    bateria_quimica TEXT,
    bateria_fabricante TEXT,
    bateria_refrigeracion TEXT,
    bateria_voltaje TEXT,
    anio_origen INTEGER
);
CREATE TABLE IF NOT EXISTS brand_profiles (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    marcas_json TEXT,
    importador_oficial TEXT,
    direccion TEXT,
    sitio_oficial TEXT,
    instagram_handle TEXT,
    instagram_url TEXT,
    logo_path TEXT,
    fecha_actualizacion DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS monthly_rankings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    periodo TEXT NOT NULL,
    posicion INTEGER NOT NULL,
    vehicle_id TEXT,
    marca TEXT NOT NULL,
    modelo TEXT NOT NULL,
    unidades_mes INTEGER,
    unidades_acumuladas INTEGER,
    cuota_mercado_pct REAL,
    fuente TEXT DEFAULT 'ACAU / SUCIVE Uruguay',
    fecha_registro DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS market_listings (
    id TEXT PRIMARY KEY,
    tipo TEXT NOT NULL,
    marca TEXT,
    modelo TEXT,
    titulo TEXT NOT NULL,
    precio REAL NOT NULL,
    moneda TEXT DEFAULT 'USD',
    es_0km INTEGER DEFAULT 1,
    vendedor TEXT,
    es_tienda_oficial INTEGER DEFAULT 0,
    permalink TEXT NOT NULL,
    thumbnail TEXT,
    ubicacion TEXT,
    fecha_registro DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS news_articles (
    id TEXT PRIMARY KEY,
    medio TEXT NOT NULL,
    titulo TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    fecha_publicacion DATETIME,
    resumen TEXT,
    marcas_mencionadas TEXT,
    imagen_portada TEXT,
    galeria_json TEXT DEFAULT '[]',
    contenido_html TEXT,
    fecha_registro DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS market_news_feed (
    id TEXT PRIMARY KEY,
    medio TEXT,
    titulo TEXT,
    url TEXT UNIQUE,
    fecha_publicacion TEXT,
    resumen TEXT,
    marcas_mencionadas TEXT,
    imagen_portada TEXT,
    contenido_html TEXT
);
CREATE TABLE IF NOT EXISTS charging_stations (
    id TEXT PRIMARY KEY,
    operador TEXT NOT NULL,
    nombre TEXT NOT NULL,
    direccion TEXT,
    departamento TEXT,
    latitud REAL NOT NULL,
    longitud REAL NOT NULL,
    conectores TEXT,
    potencia_kw REAL,
    tipo_carga TEXT,
    fecha_actualizacion DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS energy_tariffs (
    id TEXT PRIMARY KEY,
    categoria TEXT NOT NULL,
    nombre TEXT NOT NULL,
    unidad TEXT NOT NULL,
    precio REAL NOT NULL,
    consumo_tipico_100km REAL NOT NULL,
    descripcion TEXT,
    fuente_oficial TEXT,
    fecha_vigencia TEXT,
    fecha_actualizacion DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS ursea_homologaciones (
    registro_ursea TEXT PRIMARY KEY,
    marca TEXT NOT NULL,
    modelo TEXT NOT NULL,
    version TEXT,
    titular TEXT,
    categoria TEXT,
    rendimiento_km_kwh REAL,
    consumo_wh_km REAL,
    autonomia_homologada_km INTEGER,
    quimica TEXT,
    fecha_aprobacion TEXT,
    estado TEXT,
    fecha_rastreo TEXT DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id TEXT NOT NULL,
    marca TEXT NOT NULL,
    modelo TEXT NOT NULL,
    precio_anterior REAL NOT NULL,
    precio_nuevo REAL NOT NULL,
    variacion_usd REAL NOT NULL,
    variacion_pct REAL NOT NULL,
    fuente TEXT NOT NULL,
    motivo TEXT,
    fecha TEXT DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_vehicles_tipo ON vehicles(tipo);
CREATE INDEX IF NOT EXISTS idx_vehicles_marca ON vehicles(marca);
CREATE INDEX IF NOT EXISTS idx_vehicles_top ON vehicles(es_top_ventas, ventas_rank);
CREATE INDEX IF NOT EXISTS idx_monthly_periodo ON monthly_rankings(periodo, posicion);
CREATE INDEX IF NOT EXISTS idx_news_fecha ON news_articles(fecha_publicacion DESC);
CREATE INDEX IF NOT EXISTS idx_feed_fecha ON market_news_feed(fecha_publicacion DESC);
"""


_SCHEMA_INITIALIZED: set = set()


def init_db(db_path: Path = DB_PATH, reset: bool = False) -> None:
    """Inicializa el esquema completo e índices sin destruir datos existentes salvo reset=True."""
    key = str(Path(db_path))
    if not reset and key in _SCHEMA_INITIALIZED and Path(db_path).exists():
        return
    conn = get_connection(db_path)
    if reset:
        conn.execute("DROP TABLE IF EXISTS vehicles;")
        _SCHEMA_INITIALIZED.discard(key)
    conn.executescript(SCHEMA_SQL)
    conn.commit()
    conn.close()
    _SCHEMA_INITIALIZED.add(key)


if __name__ == "__main__":
    init_db()
    print(f"[DB] Esquema SQLite e índices verificados en: {DB_PATH}")
