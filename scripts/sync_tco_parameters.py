# -*- coding: utf-8 -*-
"""
Sincronizador de Costo Total de Propiedad (TCO), Patente SUCIVE, Seguro BSE y Service Oficial.
Usa ev_domain como única fuente de verdad (incluye soporte completo para tipo='utilitario').
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from db_manager import DB_PATH, get_connection
from ev_domain import (
    COTIZACION_USD_UYU,
    compute_patente_anual_base,
    compute_seguro_anual,
    resolve_service_brand_key,
)

if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:
        pass

# Formato compacto: clave -> (intervalo_km, costo_usd, taller_oficial, tareas)
BRAND_SERVICE_DATA = {
    "byd": (20000, 150.0, "SADAR S.A. — Red Rapide Portones, Punta Carretas y Car One (Daniel Muñoz 1982)",
            "Diagnóstico computarizado de celdas Blade LFP (SoH), filtro de polen, refrigerante de batería, líquido de frenos DOT 4 EV y actualización OTA."),
    "volvo": (30000, 280.0, "Danissa — Casa Central Av. Rondeau y Car One",
              "Escaneo de plataforma SEA, microfiltro CleanZone PM2.5, líquido de frenos, estanqueidad de baterías y actualización Volvo Cars OS."),
    "chevrolet": (12000, 170.0, "General Motors Uruguay — Red de Concesionarios Oficiales",
                  "Chequeo arquitectura modular Ultium, estado térmico de celdas, filtro de habitáculo, alineación y balanceo."),
    "geely": (10000, 120.0, "Grupo FIANCAR — Centro de Servicios Fiancar y Car One",
              "Diagnóstico de batería Short Blade, filtro de cabina, freno regenerativo y reapriete de chasis."),
    "dongfeng": (10000, 110.0, "Grupo FIANCAR — Talleres Oficiales Fiancar Montevideo e Interior",
                 "Chequeo computarizado BMS y motor síncrono, filtro de climatización e inspección de aislación de alta tensión."),
    "chery": (10000, 100.0, "Fidocar / Asiática Motors — Red Oficial Chery Uruguay",
              "Escaneo de batería de tracción, filtro de aire interior, tren delantero y dirección asistida eléctrica."),
    "jac": (10000, 105.0, "Grupo FIANCAR — Talleres Centrales JAC Uruguay",
            "Chequeo de sistema de alta tensión, filtro de polen, líquido de frenos y neumáticos."),
    "baw": (10000, 85.0, "Grupo Aler — Red de Talleres Autorizados BAW Uruguay",
            "Mantenimiento preventivo de micro-eléctricos urbanos, control de celdas LFP y filtro de cabina."),
    "changan": (10000, 90.0, "Santa Rosa Automotores — Talleres Oficiales Changan",
                "Escaneo de batería de tracción, filtro de polen, frenado regenerativo y reapriete."),
    "renault": (10000, 135.0, "Santa Rosa Automotores — Centro Técnico Renault E-Tech y Car One",
                "Diagnóstico Renault E-Tech, filtro de habitáculo, líquido de frenos e inspección de cables de alta tensión."),
    "nissan": (10000, 145.0, "Santa Rosa Automotores — Red Nissan Intelligent Mobility",
               "Diagnóstico Nissan Intelligent Mobility, filtro de cabina, revisión de pack de baterías y e-Pedal."),
    "tesla": (40000, 120.0, "Tesla Uruguay S.A.S. — Servicio Oficial & Showroom Punta Carretas Shopping",
              "Diagnóstico computarizado de celdas de alto voltaje, filtro HEPA con carbón activado, líquido DOT 4 y rotación de neumáticos."),
    "audi": (15000, 260.0, "Julio César Lestido S.A. — Casa Central y Sucursales",
             "Chequeo sistema e-tron, filtro de carbón activado, líquido de frenos e inspección de aislación eléctrica."),
    "bmw": (20000, 270.0, "Motor Haus — Casa Central y Car One",
            "Sistema CBS inteligente, microfiltro de habitáculo, líquido de frenos y diagnóstico de alto voltaje BMW i."),
    "mini": (20000, 250.0, "Motor Haus — Red Oficial MINI",
             "Servicio CBS, microfiltro de cabina, líquido de frenos e inspección de suspensión."),
    "mercedes-benz": (20000, 280.0, "Autolider Uruguay — Central y Car One",
                      "Servicio A/B Mercedes-EQ, filtro antipolvo fino y prueba de hermeticidad de batería."),
    "hyundai": (15000, 165.0, "Fidocar — Talleres Centrales y Ruta Interbalnearia",
                "Diagnóstico plataforma E-GMP, refrigerante dieléctrico de batería y filtro de climatización."),
    "kia": (15000, 175.0, "Zenex Automóviles — Central Av. Italia",
            "Escaneo de sistema de 800V, filtro de habitáculo, líquido de frenos y estado de batería."),
    "zeekr": (15000, 160.0, "Grupo FIANCAR / Zeekr Uruguay — Centro Oficial Zeekr",
              "Diagnóstico arquitectura 800V, filtro PM2.5, actualización de software OS y tren de rodaje."),
    "omoda": (15000, 130.0, "Grupo FIANCAR — Red Oficial Omoda Uruguay",
              "Diagnóstico de batería LFP, filtro de aire acondicionado y verificación de recarga."),
    "farizon": (15000, 140.0, "Grupo Santa Rosa — División Vehículos Comerciales Eléctricos (Piedras 709 / Av. Italia 4905)",
                "Diagnóstico integral pack CATL/EVE con refrigeración líquida, frenos EBS regenerativos, aislación HV, suspensión reforzada y reductora."),
    "maxus": (15000, 135.0, "Santa Rosa Automotores — Red Utilitarios Comerciales Maxus",
              "Inspección de chasis reforzado, suspensión trasera, filtro de cabina y diagnóstico de pack de tracción."),
    "jmev": (10000, 85.0, "Santa Rosa Automotores — Red JMC Uruguay",
             "Revisión general de microcar, filtro de polen y escaneo de celdas LFP."),
    "gwm": (15000, 140.0, "Homero De León — Casa Central y Talleres Oficiales",
            "Diagnóstico ORA OS, filtro de cabina, verificación de recarga CCS2 y suspensión."),
    "sunra": (3000, 45.0, "Sunra Uruguay — Showroom Central Av. Italia y Red Nacional",
              "Balanceo electrónico de celdas de litio, controlador/motor Bosch-Sunra, líquido de frenos y torque de horquilla."),
    "niu": (3000, 50.0, "NIU Mobility Uruguay — Talleres Autorizados",
            "Diagnóstico NIU Cloud / ECU, baterías Panasonic/EVE, líquido de frenos y pastillas."),
    "super-soco": (3000, 55.0, "Super Soco Uruguay — Red Oficial",
                   "Tensión de correa dentada, balanceo de celdas de litio, líquido de frenos y reapriete."),
    "yadea": (3000, 45.0, "Yadea Uruguay — Servicio Técnico Oficial",
              "Revisión de motor TTFAR, pack de litio, ajuste de frenos e iluminación LED."),
    "trike": (3000, 40.0, "Talleres Especializados en Triciclos Eléctricos de Carga (Trekker / Motociclo / Aler)",
              "Revisión de caja reductora y diferencial trasero, frenos hidráulicos, pack de baterías y engrase."),
    "loop-bikes": (2500, 35.0, "Loop Bikes Uruguay — Tienda Oficial y Talleres Afiliados (Montevideo)",
                   "Calibración transmisión Shimano, purga frenos hidráulicos, diagnóstico motor Bafang y BMS."),
    "decathlon": (2500, 30.0, "Taller Ciclista Decathlon Uruguay (Car One)",
                  "Ajuste de cambios, revisión de motor central/trasero, cadena, frenos y conector de batería."),
    "specialized": (2500, 50.0, "Specialized Concept Store Uruguay — Red Oficial",
                    "Diagnóstico Mission Control / Turbo OS, motor Specialized, suspensión, frenos hidráulicos y torque."),
    "trek": (2500, 50.0, "Trek Bicycle Store Uruguay",
             "Diagnóstico Bosch eBike Systems, actualización de firmware, purga de frenos y batería PowerTube."),
    "wheele": (2500, 30.0, "Wheele Uruguay — Taller Central Montevideo",
               "Ajuste de bisagras de plegado, motor hub 250W/350W, batería en cuadro y frenos."),
    "voltbike": (2500, 30.0, "Talleres de Ciclismo Urbano Homologados en Montevideo",
                 "Revisión de sistema eléctrico, pastillas de freno, tensión de radios y engrase general."),
    "xiaomi": (2500, 30.0, "Servicio Técnico Oficial Xiaomi / Himo Uruguay",
               "Ajuste de sistema de plegado, display digital, frenos y chequeo de celdas."),
}


def sync_tco(db_path: Path = DB_PATH, export: bool = True, quiet: bool = False) -> int:
    conn = get_connection(db_path)
    cur = conn.cursor()
    vehicles = cur.execute(
        "SELECT id, tipo, marca, precio_usd, service_intervalo_km, service_costo_usd, "
        "service_taller_oficial, patente_anual_estimada_uyu, seguro_anual_estimado_uyu, "
        "mantenimiento_detalle_json FROM vehicles"
    ).fetchall()

    valid_keys = BRAND_SERVICE_DATA.keys()
    updates = []
    for v in vehicles:
        vid, tipo, marca, precio = v[0], v[1], v[2], float(v[3] or 0.0)
        pat_ev, _ = compute_patente_anual_base(tipo, precio, COTIZACION_USD_UYU)
        seg_ev, _ = compute_seguro_anual(tipo, precio, "todo_riesgo", COTIZACION_USD_UYU)

        bkey = resolve_service_brand_key(marca, vid, tipo, valid_keys)
        intervalo_km, costo_usd, taller, tareas = BRAND_SERVICE_DATA[bkey]
        mant_json = json.dumps(
            {
                "intervalo_km": intervalo_km,
                "costo_service_usd": costo_usd,
                "taller_oficial": taller,
                "tareas_incluidas": tareas,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        # Escritura diferencial: solo actualizar en disco filas cuyo valor cambió
        if (
            v[4] != intervalo_km
            or v[5] != costo_usd
            or v[6] != taller
            or v[7] != pat_ev
            or v[8] != seg_ev
            or v[9] != mant_json
        ):
            updates.append((intervalo_km, costo_usd, taller, pat_ev, seg_ev, mant_json, vid))

    if updates:
        cur.executemany(
            """
            UPDATE vehicles
            SET service_intervalo_km = ?, service_costo_usd = ?, service_taller_oficial = ?,
                patente_anual_estimada_uyu = ?, seguro_anual_estimado_uyu = ?, mantenimiento_detalle_json = ?
            WHERE id = ?
            """,
            updates,
        )
        conn.commit()
    conn.close()

    if not quiet:
        print(f"[TCO] {len(vehicles)} vehículos verificados ({len(updates)} actualizados).")
    if export:
        from export_to_json import export_db_to_json
        export_db_to_json(db_path=db_path, quiet=quiet)
    return len(vehicles)


if __name__ == "__main__":
    sync_tco()
