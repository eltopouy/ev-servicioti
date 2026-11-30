# -*- coding: utf-8 -*-
"""
Sincronizador Mensual de Rankings de Ventas / Empadronamientos (ACAU / SUCIVE Uruguay).
Garantiza biyección estricta de puestos 1..10 y monotonicidad de unidades empadronadas.
"""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Optional

from db_manager import DB_PATH, get_connection
from ev_domain import validate_top_sales_ranking

OFFICIAL_RANKING_DATA = [
    {"posicion": 1, "marca": "BYD", "modelo": "Yuan Pro", "vehicle_id": "byd-yuan-pro", "unidades_mes": 280, "unidades_acumuladas": 3362, "cuota_mercado_pct": 24.0},
    {"posicion": 2, "marca": "BYD", "modelo": "Seagull EV300", "vehicle_id": "byd-seagull-ev300", "unidades_mes": 115, "unidades_acumuladas": 1280, "cuota_mercado_pct": 9.1},
    {"posicion": 3, "marca": "Dongfeng", "modelo": "Nammi Box", "vehicle_id": "dongfeng-nammi-box", "unidades_mes": 110, "unidades_acumuladas": 1196, "cuota_mercado_pct": 8.5},
    {"posicion": 4, "marca": "BYD", "modelo": "New e2", "vehicle_id": "byd-e2", "unidades_mes": 78, "unidades_acumuladas": 832, "cuota_mercado_pct": 5.9},
    {"posicion": 5, "marca": "BYD", "modelo": "Seagull EV400 GS", "vehicle_id": "byd-seagull-ev400-gs", "unidades_mes": 72, "unidades_acumuladas": 781, "cuota_mercado_pct": 5.6},
    {"posicion": 6, "marca": "Chevrolet", "modelo": "Spark EUV", "vehicle_id": "chevrolet-spark-euv", "unidades_mes": 69, "unidades_acumuladas": 737, "cuota_mercado_pct": 5.3},
    {"posicion": 7, "marca": "JMC", "modelo": "JMEV EV3", "vehicle_id": "jmev-ev3", "unidades_mes": 54, "unidades_acumuladas": 589, "cuota_mercado_pct": 4.2},
    {"posicion": 8, "marca": "Geely", "modelo": "EX5 Pro", "vehicle_id": "geely-ex5-pro", "unidades_mes": 48, "unidades_acumuladas": 515, "cuota_mercado_pct": 3.7},
    {"posicion": 9, "marca": "BYD", "modelo": "Yuan Plus", "vehicle_id": "byd-yuan-plus", "unidades_mes": 42, "unidades_acumuladas": 475, "cuota_mercado_pct": 3.4},
    {"posicion": 10, "marca": "Omoda", "modelo": "Omoda E5", "vehicle_id": "omoda-e5", "unidades_mes": 39, "unidades_acumuladas": 469, "cuota_mercado_pct": 3.3},
]


def sync_rankings(
    periodo: Optional[str] = None,
    db_path: Path = DB_PATH,
    export: bool = True,
    quiet: bool = False,
) -> int:
    ok, errs = validate_top_sales_ranking(OFFICIAL_RANKING_DATA)
    if not ok:
        raise ValueError(f"Ranking ACAU inválido: {errs}")

    if not periodo:
        now = datetime.datetime.now()
        periodo = f"{now.year}-{now.month:02d} (Oficial ACAU)"

    conn = get_connection(db_path)
    cur = conn.cursor()

    # Escritura diferencial: omitir transacción si el Top 10 del período ya está idéntico
    current_top = [
        (r[0], r[1], r[2], r[3])
        for r in cur.execute(
            "SELECT id, ventas_rank, unidades_anuales, periodo_ranking FROM vehicles "
            "WHERE es_top_ventas = 1 ORDER BY ventas_rank ASC"
        )
    ]
    expected_top = [(i["vehicle_id"], i["posicion"], i["unidades_acumuladas"], periodo) for i in OFFICIAL_RANKING_DATA]
    hist_cnt = cur.execute("SELECT COUNT(*) FROM monthly_rankings WHERE periodo = ?", (periodo,)).fetchone()[0]

    if current_top != expected_top or hist_cnt != len(OFFICIAL_RANKING_DATA):
        cur.execute("UPDATE vehicles SET es_top_ventas = 0, ventas_rank = NULL, unidades_anuales = NULL, periodo_ranking = NULL")
        cur.execute("DELETE FROM monthly_rankings WHERE periodo = ?", (periodo,))
        cur.executemany(
            "UPDATE vehicles SET es_top_ventas = 1, ventas_rank = ?, unidades_anuales = ?, periodo_ranking = ? WHERE id = ?",
            [(i["posicion"], i["unidades_acumuladas"], periodo, i["vehicle_id"]) for i in OFFICIAL_RANKING_DATA],
        )
        cur.executemany(
            """
            INSERT INTO monthly_rankings (periodo, posicion, marca, modelo, vehicle_id, unidades_mes, unidades_acumuladas, cuota_mercado_pct, fuente)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'ACAU / SUCIVE Oficial')
            """,
            [
                (periodo, i["posicion"], i["marca"], i["modelo"], i["vehicle_id"], i["unidades_mes"], i["unidades_acumuladas"], i["cuota_mercado_pct"])
                for i in OFFICIAL_RANKING_DATA
            ],
        )
        conn.commit()
    updated = len(OFFICIAL_RANKING_DATA)
    conn.close()

    if not quiet:
        print(f"[ACAU] Ranking {periodo}: {updated}/10 líderes sincronizados sin duplicados.")
    if export:
        from export_to_json import export_db_to_json
        export_db_to_json(db_path=db_path, quiet=quiet)
    return updated


if __name__ == "__main__":
    sync_rankings()
