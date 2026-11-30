# -*- coding: utf-8 -*-
"""
Sincronizador Mensual de Tarifas de Combustibles (MIEM / URSEA) y Electricidad (UTE).
Usa ev_domain.OFFICIAL_TARIFFS como única fuente de verdad (elimina el fetch HTTP bloqueante sin uso).
"""

from __future__ import annotations

import sys
from pathlib import Path

from db_manager import DB_PATH, get_connection
from ev_domain import OFFICIAL_TARIFFS

if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:
        pass


def sync_tariffs(db_path: Path = DB_PATH, export: bool = True, quiet: bool = False) -> int:
    conn = get_connection(db_path)
    cur = conn.cursor()
    rows = [
        (
            t["id"], t["categoria"], t["nombre"], t["unidad"], t["precio"],
            t["consumo_tipico_100km"], t["descripcion"], t["fuente_oficial"], t["fecha_vigencia"],
        )
        for t in OFFICIAL_TARIFFS
    ]
    existing = {
        tuple(r)
        for r in cur.execute(
            "SELECT id, categoria, nombre, unidad, precio, consumo_tipico_100km, "
            "descripcion, fuente_oficial, fecha_vigencia FROM energy_tariffs"
        )
    }
    if existing != set(rows):
        cur.executemany(
            """
            INSERT INTO energy_tariffs (
                id, categoria, nombre, unidad, precio, consumo_tipico_100km,
                descripcion, fuente_oficial, fecha_vigencia, fecha_actualizacion
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(id) DO UPDATE SET
                categoria=excluded.categoria, nombre=excluded.nombre, unidad=excluded.unidad,
                precio=excluded.precio, consumo_tipico_100km=excluded.consumo_tipico_100km,
                descripcion=excluded.descripcion, fuente_oficial=excluded.fuente_oficial,
                fecha_vigencia=excluded.fecha_vigencia, fecha_actualizacion=CURRENT_TIMESTAMP
            """,
            rows,
        )
        conn.commit()
    conn.close()

    if not quiet:
        print(f"[Tarifas] {len(OFFICIAL_TARIFFS)} tarifas MIEM/URSEA/UTE sincronizadas.")
    if export:
        from export_to_json import export_db_to_json
        export_db_to_json(db_path=db_path, quiet=quiet)
    return len(OFFICIAL_TARIFFS)


if __name__ == "__main__":
    sync_tariffs()
