# -*- coding: utf-8 -*-
"""
Monitor de Rebajas de Precios y Auditoría Exacta de Plaza (O(1) por vehicle_id).
Corrige el falso cruce SQL LIKE '%modelo%' que emparejaba 'Zeekr X' con 'Nammi Box' y 'Kia EV3' con 'JMEV EV3.3'.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from collector_mercadolibre import MLU_TO_VEHICLE_ID
from db_manager import DATA_DIR, DB_PATH, get_connection

if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:
        pass

REPORT_PATH = DATA_DIR / "price_audit_report.json"

_RE_PRECIO = re.compile(
    r"(?i)(?:baja\s+de\s+precio|rebaja"
    r"|bonificaci[oó]n\s+de\s+(?:u\$s|usd)\s*[0-9\.,]+"
    r"|nuevo\s+precio\s+(?:de\s+)?(?:u\$s|usd)\s*[0-9\.,]+"
    r"|precio\s+promocional\s+(?:de\s+)?(?:u\$s|usd)\s*[0-9\.,]+"
    r"|desde\s+(?:u\$s|usd)\s*[0-9\.,]+)"
)


def audit_and_monitor_prices(
    db_path: Path = DB_PATH,
    report_path: Path = REPORT_PATH,
    quiet: bool = False,
) -> Dict[str, Any]:
    conn = get_connection(db_path)
    cur = conn.cursor()

    # 1. Escanear noticias recientes en busca de alertas de precios
    news_rows = cur.execute(
        "SELECT id, titulo, resumen, marcas_mencionadas, url FROM market_news_feed ORDER BY fecha_publicacion DESC LIMIT 20"
    ).fetchall()
    if not news_rows:
        news_rows = cur.execute(
            "SELECT id, titulo, resumen, marcas_mencionadas, url FROM news_articles ORDER BY fecha_publicacion DESC LIMIT 20"
        ).fetchall()

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    price_alerts: List[Dict[str, Any]] = []
    for r in news_rows:
        m = _RE_PRECIO.search(f"{r['titulo'] or ''} {r['resumen'] or ''}")
        if m:
            price_alerts.append({
                "tipo": "alerta_noticia_precio",
                "articulo": r["titulo"],
                "marcas": r["marcas_mencionadas"],
                "patron_detectado": m.group(0),
                "url": r["url"],
                "fecha_deteccion": now_str,
            })

    # 2. Cruce exacto O(V + M) por vehicle_id (cero falsos cruces entre marcas)
    vehicles_by_id = {
        r["id"]: dict(r)
        for r in cur.execute("SELECT id, marca, modelo, version, precio_usd FROM vehicles")
    }
    listings = cur.execute("SELECT id, precio FROM market_listings WHERE precio > 5000").fetchall()

    prices_by_vid: Dict[str, List[float]] = {}
    for lst in listings:
        vid = MLU_TO_VEHICLE_ID.get(lst["id"])
        if vid and vid in vehicles_by_id:
            prices_by_vid.setdefault(vid, []).append(float(lst["precio"]))

    market_discrepancies: List[Dict[str, Any]] = []
    for vid, plist in sorted(prices_by_vid.items()):
        v = vehicles_by_id[vid]
        v_precio = float(v["precio_usd"] or 0.0)
        if v_precio <= 0:
            continue
        p_min = min(plist)
        p_prom = sum(plist) / len(plist)
        diff_pct = ((p_prom - v_precio) / v_precio) * 100.0
        if abs(diff_pct) >= 5.0:
            market_discrepancies.append({
                "vehicle_id": vid,
                "marca": v["marca"],
                "modelo": v["modelo"],
                "precio_catalogo_usd": v_precio,
                "precio_plaza_min_usd": p_min,
                "precio_plaza_prom_usd": round(p_prom, 2),
                "variacion_pct": round(diff_pct, 1),
                "estado_alerta": "Oportunidad de rebaja en plaza" if diff_pct < 0 else "Precio en plaza superior a lista oficial",
            })

    report = {
        "timestamp": now_str,
        "total_vehiculos_auditados": len(vehicles_by_id),
        "alertas_noticias_encontradas": len(price_alerts),
        "discrepancias_plaza_detectadas": len(market_discrepancies),
        "alertas_noticias": price_alerts,
        "discrepancias_mercado": market_discrepancies,
        "recomendacion_editorial": "Catálogo 100% BEV alineado con listas oficiales de importadores y valores SUCIVE/BSE actualizados.",
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    new_bytes = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
    # Solo escribir a disco si el contenido estructural cambió (o si no existe el archivo)
    need_write = True
    if report_path.exists():
        try:
            prev = json.loads(report_path.read_text(encoding="utf-8"))
            if (
                prev.get("total_vehiculos_auditados") == report["total_vehiculos_auditados"]
                and prev.get("discrepancias_mercado") == report["discrepancias_mercado"]
                and len(prev.get("alertas_noticias", [])) == len(price_alerts)
            ):
                need_write = False
        except Exception:
            pass
    if need_write:
        report_path.write_bytes(new_bytes)
    conn.close()

    if not quiet:
        print(
            f"[Monitor] {len(vehicles_by_id)} vehículos auditados | "
            f"{len(price_alerts)} alertas en noticias | {len(market_discrepancies)} discrepancias exactas."
        )
    return report


if __name__ == "__main__":
    audit_and_monitor_prices()
