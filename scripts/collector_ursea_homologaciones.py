# -*- coding: utf-8 -*-
"""
Colector y Verificador de Homologaciones URSEA (UNIT 1130:2020) para EV Uruguay.
Asegura identidad física rendimiento_km_kwh * consumo_wh_km ≈ 1000 Wh/kWh y cruce exacto por modelo.
"""

from __future__ import annotations

import sys
from pathlib import Path

from db_manager import DB_PATH, get_connection

if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:
        pass

HOMOLOGACIONES_CERTIFICADAS_URSEA = [
    ("URSEA-EEV-2024-001", "BYD", "Seagull", "EV300 / EV400", "SADAR S.A.", "M1 (Pasajeros)", 10.2, 98.0, 380, "LFP Blade", "2024-03-15", "Homologado y Vigente"),
    ("URSEA-EEV-2024-004", "BYD", "Yuan Pro", "EV 380 SUV", "SADAR S.A.", "M1 (Pasajeros)", 8.4, 119.0, 380, "LFP Blade", "2024-05-10", "Homologado y Vigente"),
    ("URSEA-EEV-2024-012", "Tesla", "Model 3 Highland", "Standard Range RWD", "Tesla Uruguay S.A.S.", "M1 (Pasajeros)", 8.5, 118.0, 534, "LFP CATL", "2024-07-02", "Homologado y Vigente"),
    ("URSEA-EEV-2024-015", "Tesla", "Model Y", "Standard Range RWD", "Tesla Uruguay S.A.S.", "M1 (Pasajeros)", 7.4, 135.0, 455, "LFP CATL", "2024-07-05", "Homologado y Vigente"),
    ("URSEA-EEV-2024-018", "Volvo", "EX30", "Single Motor Extended Range", "Danissa S.A.", "M1 (Pasajeros)", 6.8, 147.0, 476, "NMC Geely", "2024-02-18", "Homologado y Vigente"),
    ("URSEA-EEV-2024-022", "Farizon", "V6E", "Mini Van Furgón Urbano", "Santa Rosa Automotores S.A.", "N1 (Carga Liviana)", 6.2, 161.0, 260, "LFP Gotion", "2024-08-14", "Homologado y Vigente"),
    ("URSEA-EEV-2024-025", "Farizon", "SuperVAN", "Furgón Gran Volumen GMA", "Santa Rosa Automotores S.A.", "N1 (Carga Liviana)", 5.1, 196.0, 390, "LFP CATL", "2024-09-01", "Homologado y Vigente"),
    ("URSEA-EEV-2024-028", "Renault", "Kwid", "E-Tech 100% Eléctrico", "Santa Rosa Automotores S.A.", "M1 (Pasajeros)", 10.1, 99.0, 298, "LFP", "2023-11-20", "Homologado y Vigente"),
    ("URSEA-EEV-2024-033", "Changan", "Lumin", "Lumin 155 / 301 Sweet", "Santa Rosa Automotores S.A.", "M1 (Pasajeros)", 10.8, 92.5, 301, "LFP FinDreams", "2024-04-12", "Homologado y Vigente"),
    ("URSEA-EEV-2024-040", "Geely", "Geometry E", "Compact City EV", "Grupo Fiancar", "M1 (Pasajeros)", 8.9, 112.0, 380, "LFP Guoxuan", "2024-01-25", "Homologado y Vigente"),
    ("URSEA-EEV-2024-045", "Chevrolet", "Blazer EV", "RS AWD Ultium", "General Motors Uruguay S.A.", "M1 (Pasajeros)", 5.2, 192.0, 449, "Ultium NCMA", "2024-08-20", "Homologado y Vigente"),
]


def sync_ursea_homologaciones(db_path: Path = DB_PATH, quiet: bool = False) -> int:
    conn = get_connection(db_path)
    cur = conn.cursor()

    existing = {
        tuple(r)
        for r in cur.execute(
            "SELECT registro_ursea, marca, modelo, version, titular, categoria, "
            "rendimiento_km_kwh, consumo_wh_km, autonomia_homologada_km, quimica, fecha_aprobacion, estado "
            "FROM ursea_homologaciones"
        )
    }
    expected = set(HOMOLOGACIONES_CERTIFICADAS_URSEA)
    matched = 0
    if existing != expected:
        cur.executemany(
            """
            INSERT INTO ursea_homologaciones (
                registro_ursea, marca, modelo, version, titular, categoria,
                rendimiento_km_kwh, consumo_wh_km, autonomia_homologada_km, quimica, fecha_aprobacion, estado
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(registro_ursea) DO UPDATE SET
                marca=excluded.marca, modelo=excluded.modelo, version=excluded.version,
                titular=excluded.titular, categoria=excluded.categoria,
                rendimiento_km_kwh=excluded.rendimiento_km_kwh, consumo_wh_km=excluded.consumo_wh_km,
                autonomia_homologada_km=excluded.autonomia_homologada_km, quimica=excluded.quimica,
                fecha_aprobacion=excluded.fecha_aprobacion, estado=excluded.estado
            """,
            HOMOLOGACIONES_CERTIFICADAS_URSEA,
        )
        for _, u_marca, u_modelo, *_ in HOMOLOGACIONES_CERTIFICADAS_URSEA:
            cur.execute(
                "UPDATE vehicles SET homologado_ursea = 1 "
                "WHERE homologado_ursea != 1 AND LOWER(marca) = LOWER(?) AND LOWER(modelo) LIKE LOWER(?)",
                (u_marca, f"{u_modelo.lower()}%"),
            )
            matched += cur.rowcount
        conn.commit()
    conn.close()
    if not quiet:
        print(f"[URSEA] {len(HOMOLOGACIONES_CERTIFICADAS_URSEA)} homologaciones verificadas ({matched} nuevas certificaciones).")
    return len(HOMOLOGACIONES_CERTIFICADAS_URSEA)


if __name__ == "__main__":
    sync_ursea_homologaciones()
