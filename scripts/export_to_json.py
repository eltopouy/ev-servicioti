# -*- coding: utf-8 -*-
"""
Exportador Ultrarrápido SQLite -> JSON/JS estático para EV Uruguay (ev.servicioti.com.uy).
- Fingerprinting por mtime/size de SQLite + WAL: omite re-exportaciones redundantes (<0.1 ms).
- Serialización única compacta compartida entre ev_data.json y ev_data.js (~60% menor tamaño).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from db_manager import DATA_DIR, DB_PATH, get_connection
from ev_domain import build_brand_lookup, resolve_brand_profile

JSON_OUTPUT = DATA_DIR / "ev_data.json"
JS_OUTPUT = DATA_DIR / "ev_data.js"
BRANDS_OUTPUT = DATA_DIR / "brand_profiles.json"

_LAST_EXPORT_CACHE: Dict[str, Tuple[Tuple[int, int, int, int], Dict[str, Any]]] = {}

_VEHICLE_COLS = (
    "id, tipo, marca, modelo, version, precio_usd, autonomia_km, bateria_kwh, potencia, "
    "par_motor_nm, aceleracion_0_100, velocidad_maxima, tiempo_carga_ac, tiempo_carga_dc, "
    "dimensiones, peso_kg, capacidad_baul_l, conector, garantia_vehiculo, garantia_bateria, "
    "homologado_ursea, link_fabricante, imagen_oficial_url, galeria_json, especificaciones_json, "
    "es_top_ventas, ventas_rank, unidades_anuales, periodo_ranking, service_intervalo_km, "
    "service_costo_usd, service_taller_oficial, patente_anual_estimada_uyu, "
    "seguro_anual_estimado_uyu, mantenimiento_detalle_json, bateria_tipo, bateria_quimica, "
    "bateria_fabricante, bateria_refrigeracion, bateria_voltaje, anio_origen"
)


def _db_fingerprint(db_path: Path) -> Tuple[int, int, int, int]:
    st_db = db_path.stat()
    wal = Path(f"{db_path}-wal")
    if wal.exists():
        st_w = wal.stat()
        return (st_db.st_mtime_ns, st_db.st_size, st_w.st_mtime_ns, st_w.st_size)
    return (st_db.st_mtime_ns, st_db.st_size, 0, 0)


def _safe_json(raw: Any, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


def _write_if_changed(path: Path, data: bytes) -> bool:
    if path.exists() and path.stat().st_size == len(data) and path.read_bytes() == data:
        return False
    path.write_bytes(data)
    return True


def build_export_payload(db_path: Path = DB_PATH) -> Dict[str, Any]:
    conn = get_connection(db_path)
    cur = conn.cursor()

    brand_profiles: List[Dict[str, Any]] = []
    for row in cur.execute(
        "SELECT id, nombre, marcas_json, importador_oficial, direccion, sitio_oficial, "
        "instagram_handle, instagram_url, logo_path FROM brand_profiles ORDER BY nombre ASC"
    ):
        bp = dict(row)
        bp["marcas_coincidentes"] = _safe_json(bp.pop("marcas_json", "[]"), [])
        brand_profiles.append(bp)

    brand_lookup = build_brand_lookup(brand_profiles)

    vehicles: List[Dict[str, Any]] = []
    top_sales_ids: List[str] = []
    for row in cur.execute(
        f"SELECT {_VEHICLE_COLS} FROM vehicles "
        "ORDER BY CASE WHEN es_top_ventas = 1 THEN ventas_rank ELSE 999 END ASC, tipo ASC, precio_usd ASC"
    ):
        v = dict(row)
        v["galeria"] = _safe_json(v.pop("galeria_json", "[]"), [])
        v["especificaciones"] = _safe_json(v.pop("especificaciones_json", "{}"), {})
        mant = _safe_json(v.pop("mantenimiento_detalle_json", "{}"), {})
        if isinstance(mant, dict) and mant.get("tareas_incluidas"):
            v["service_tareas"] = mant["tareas_incluidas"]
        prof = resolve_brand_profile(v.get("marca"), brand_lookup)
        v["brand_id"] = prof.get("id", "")
        if v.get("es_top_ventas") == 1:
            top_sales_ids.append(v["id"])
        vehicles.append(v)

    market = [
        dict(r)
        for r in cur.execute(
            "SELECT id, tipo, titulo, precio, moneda, vendedor, permalink, thumbnail, ubicacion "
            "FROM market_listings ORDER BY precio ASC"
        )
    ]

    news: List[Dict[str, Any]] = []
    for row in cur.execute(
        "SELECT id, medio, titulo, url, fecha_publicacion, resumen, marcas_mencionadas, "
        "imagen_portada, galeria_json FROM news_articles WHERE id LIKE 'cronica-%' "
        "ORDER BY fecha_publicacion DESC"
    ):
        n = dict(row)
        n["galeria"] = _safe_json(n.pop("galeria_json", "[]"), [])
        news.append(n)

    chargers = [
        dict(r)
        for r in cur.execute(
            "SELECT id, operador, nombre, direccion, departamento, latitud, longitud, "
            "conectores, potencia_kw, tipo_carga FROM charging_stations"
        )
    ]
    tariffs = [
        dict(r)
        for r in cur.execute(
            "SELECT id, categoria, nombre, unidad, precio, consumo_tipico_100km, fecha_vigencia "
            "FROM energy_tariffs"
        )
    ]
    conn.close()

    return {
        "metadata": {
            "title": "EV Uruguay - Revista & Directorio de Movilidad Eléctrica",
            "subdomain": "https://ev.servicioti.com.uy",
            "author": "Andrés Franchi Ugartemendía (ServicioTI)",
            "total_vehicles": len(vehicles),
            "total_brands": len(brand_profiles),
            "total_market": len(market),
            "total_news": len(news),
            "total_chargers": len(chargers),
            "total_tariffs": len(tariffs),
        },
        "brand_profiles": brand_profiles,
        "vehicles": vehicles,
        "top_sales_ids": top_sales_ids,
        "market_listings": market,
        "news": news,
        "chargers": chargers,
        "energy_tariffs": tariffs,
    }


def export_db_to_json(db_path: Path = DB_PATH, quiet: bool = False, force: bool = False) -> Dict[str, Any]:
    key = str(db_path)
    fp = _db_fingerprint(db_path)
    cached = _LAST_EXPORT_CACHE.get(key)
    if (
        not force
        and cached is not None
        and cached[0] == fp
        and JSON_OUTPUT.exists()
        and JS_OUTPUT.exists()
        and BRANDS_OUTPUT.exists()
    ):
        return cached[1]

    payload = build_export_payload(db_path)
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    compact_bytes = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    _write_if_changed(JSON_OUTPUT, compact_bytes)
    _write_if_changed(JS_OUTPUT, b"window.EV_DATA=" + compact_bytes + b";\n")
    _write_if_changed(
        BRANDS_OUTPUT,
        json.dumps(payload["brand_profiles"], ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
    )
    _LAST_EXPORT_CACHE[key] = (_db_fingerprint(db_path), payload)

    if not quiet:
        meta = payload["metadata"]
        print(
            f"[Export] {meta['total_vehicles']} vehículos | {meta['total_market']} avisos | "
            f"{meta['total_news']} crónicas | {meta['total_chargers']} cargadores "
            f"({len(compact_bytes) / 1024:.1f} KB)"
        )
    return payload


if __name__ == "__main__":
    export_db_to_json()
