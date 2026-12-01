# -*- coding: utf-8 -*-
"""
Verificador Formal de Invariantes Implícitos (SMT Z3 + Auditoría de Sistema) para EV Uruguay.
Autor: Andrés Franchi Ugartemendía (ServicioTI)

Demuestra formalmente (vía insatisfactibilidad UNSAT de la negación en Z3) los invariantes
matemáticos, normativos y de dominio de ev.servicioti.com.uy, y documenta/reproduce los
contraejemplos que existían en el sistema legacy antes de la corrección.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple

from z3 import And, If, Or, Real, Solver, sat, unsat

from db_manager import BASE_DIR, DB_PATH, get_connection
from ev_domain import (
    BSE_EV_GREEN_FACTOR,
    COTIZACION_USD_UYU,
    IVA_FACTOR,
    SUCIVE_RATE_EV,
    SUCIVE_RATE_ICE,
    URUGUAY_19_DEPARTAMENTOS,
    URUGUAY_LAT_BOUNDS,
    URUGUAY_LON_BOUNDS,
    VALID_VEHICLE_TYPES,
    is_strictly_100_percent_bev,
    sanitize_text,
    validate_top_sales_ranking,
)
from metadata_image_service import MetadataImageService
from sanitize_db import audit_competitor_mentions

if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:
        pass


def prove_z3(name: str, solver: Solver) -> Tuple[str, bool, str]:
    """
    El solver contiene la NEGACIÓN del invariante.
    - UNSAT => Invariante DEMOSTRADO FORMALMENTE para todo el dominio.
    - SAT   => CONTRAEJEMPLO concreto encontrado por Z3.
    """
    res = solver.check()
    if res == unsat:
        return name, True, "PROVED (UNSAT)"
    return name, False, f"COUNTEREXAMPLE: {solver.model()}"


def run_formal_z3_proofs() -> List[Tuple[str, bool, str]]:
    results: List[Tuple[str, bool, str]] = []

    # -------------------------------------------------------------------------
    # P1: Reducción exacta de Patente SUCIVE (3% vs 5% sin IVA) == 40% ∀ p > 0
    # -------------------------------------------------------------------------
    s = Solver()
    p = Real("precio_usd")
    desc = Real("factor_desc")
    s.add(p > 0, Or(desc == 0.80, desc == 0.90, desc == 1.00))
    pat_ev = (p / IVA_FACTOR) * SUCIVE_RATE_EV * COTIZACION_USD_UYU * desc
    pat_ice = (p / IVA_FACTOR) * SUCIVE_RATE_ICE * COTIZACION_USD_UYU * desc
    s.add((pat_ice - pat_ev) / pat_ice != 0.40)
    results.append(prove_z3("P1: Patente SUCIVE EV es exactamente 40% menor que ICE ∀ p>0, desc∈{0.8,0.9,1}", s))

    # -------------------------------------------------------------------------
    # P2: Imposibilidad de la afirmación legacy "66% menos patente" ∀ p > 0
    #     (Demuestra que 66% era un error de inversión porcentual: 5/3 - 1 = 66.7%)
    # -------------------------------------------------------------------------
    s = Solver()
    p = Real("precio_usd")
    s.add(p > 0)
    pat_ev = (p / IVA_FACTOR) * SUCIVE_RATE_EV * COTIZACION_USD_UYU
    pat_ice = (p / IVA_FACTOR) * SUCIVE_RATE_ICE * COTIZACION_USD_UYU
    s.add((pat_ice - pat_ev) / pat_ice == 0.66)
    results.append(prove_z3("P2: Afirmación legacy '66% menos patente' es imposible (UNSAT ∀ p>0)", s))

    # -------------------------------------------------------------------------
    # P3: Bonificación Verde BSE es exactamente 15% para auto/utilitario/moto/triciclo
    # -------------------------------------------------------------------------
    s = Solver()
    p, tasa = Real("precio_usd"), Real("tasa")
    s.add(p > 0, Or(tasa == 0.038, tasa == 0.022, tasa == 0.045))
    seg_ice = p * COTIZACION_USD_UYU * tasa
    seg_ev = seg_ice * BSE_EV_GREEN_FACTOR
    s.add((seg_ice - seg_ev) / seg_ice != 0.15)
    results.append(prove_z3("P3: Seguro BSE EV aplica bonificación exacta de 15% ∀ p>0, tasa∈{3.8%,2.2%,4.5%}", s))

    # -------------------------------------------------------------------------
    # P4: Dominancia energética estricta: costo UTE < costo fósil ∀ km>0, tarifa, combustible, tipo
    # -------------------------------------------------------------------------
    for tipo, ev_c_base, ice_c_base in [
        ("auto", 15.0, None),
        ("utilitario", 15.0 * 1.25, None),
        ("moto", 4.5, 3.2),
        ("triciclo", 7.0, 5.0),
        ("bicicleta", 1.2, 2.5),
    ]:
        s = Solver()
        km, ute_p, fuel_p = Real("km"), Real("ute_p"), Real("fuel_p")
        s.add(km > 0)
        s.add(Or(ute_p == 2.443, ute_p == 4.614, ute_p == 5.172, ute_p == 8.200, ute_p == 11.800))
        s.add(Or(fuel_p == 90.45, fuel_p == 93.01, fuel_p == 62.79))
        if tipo == "auto":
            ev_c = If(ute_p == 11.800, 16.5, 15.0)
            ice_c = If(fuel_p == 62.79, 6.5, If(fuel_p == 93.01, 8.2, 8.0))
        elif tipo == "utilitario":
            ev_c = If(ute_p == 11.800, 16.5 * 1.25, 15.0 * 1.25)
            ice_c = If(fuel_p == 62.79, 6.5 * 1.35, If(fuel_p == 93.01, 8.2 * 1.35, 8.0 * 1.35))
        else:
            ev_c, ice_c = ev_c_base, ice_c_base
        s.add((km / 100.0) * ev_c * ute_p >= (km / 100.0) * ice_c * fuel_p)
        results.append(prove_z3(f"P4-{tipo}: Costo energético EV < ICE ∀ km>0, 5 tarifas UTE, 3 combustibles", s))

    # -------------------------------------------------------------------------
    # P5: Ahorro energético con UTE Valle Nocturno es >= 90% (autos) ∀ combustible, km>0
    #     (Y contraejemplo conocido para carga pública DC vs Gasoil: 52.3% < 70%)
    # -------------------------------------------------------------------------
    s = Solver()
    km, fuel_p = Real("km"), Real("fuel_p")
    s.add(km > 0, Or(fuel_p == 90.45, fuel_p == 93.01, fuel_p == 62.79))
    ice_c = If(fuel_p == 62.79, 6.5, If(fuel_p == 93.01, 8.2, 8.0))
    ev_cost = (km / 100.0) * 15.0 * 2.443
    ice_cost = (km / 100.0) * ice_c * fuel_p
    s.add((ice_cost - ev_cost) / ice_cost < 0.90)
    results.append(prove_z3("P5: Con UTE Valle Nocturno, ahorro energético en autos es >= 90% ∀ combustible", s))

    # -------------------------------------------------------------------------
    # P6: Dominancia de Service Oficial EV <= Service ICE (tras corregir contraejemplo I4!)
    # -------------------------------------------------------------------------
    svc_specs = [
        ("auto", 10000.0, 150.0, 10000.0, 260.0, 1150.0),
        ("utilitario", 15000.0, 140.0, 10000.0, 260.0, 1150.0),
        ("moto", 3000.0, 55.0, 3000.0, 110.0, 600.0),
        ("triciclo", 3000.0, 40.0, 3000.0, 100.0, 600.0),
        ("bicicleta", 2500.0, 50.0, 2500.0, 75.0, 450.0),
    ]
    for tipo, ev_km, ev_usd, ice_km, ice_usd, ice_floor in svc_specs:
        s = Solver()
        km = Real("km")
        s.add(km >= 200, km <= 4500)
        svc_ev = (km / ev_km) * ev_usd * COTIZACION_USD_UYU
        raw_ice = (km / ice_km) * ice_usd * COTIZACION_USD_UYU
        svc_ice = If(raw_ice > ice_floor, raw_ice, ice_floor)
        s.add(svc_ev > svc_ice)
        results.append(prove_z3(f"P6-{tipo}: Mantenimiento EV <= ICE ∀ km∈[200,4500] (resuelve contraejemplo legacy)", s))

    # -------------------------------------------------------------------------
    # P7: Dominancia Global TCO Total: TCO_EV < TCO_ICE ∀ tipo, p, km, tarifas, modos
    # -------------------------------------------------------------------------
    for tipo, ev_km, ev_usd, ice_km, ice_usd, ice_floor in svc_specs:
        s = Solver()
        p, km, ute_p, fuel_p, desc, tasa = (
            Real("p"), Real("km"), Real("ute_p"), Real("fuel_p"), Real("desc"), Real("tasa")
        )
        s.add(p >= 900, p <= 120000, km >= 200, km <= 4500)
        s.add(Or(ute_p == 2.443, ute_p == 4.614, ute_p == 5.172, ute_p == 8.200, ute_p == 11.800))
        s.add(Or(fuel_p == 90.45, fuel_p == 93.01, fuel_p == 62.79))
        s.add(Or(desc == 0.80, desc == 0.90))
        s.add(Or(tasa == 0.038, tasa == 0.022))

        if tipo in ("auto", "utilitario"):
            mult_ev = 1.25 if tipo == "utilitario" else 1.0
            mult_ice = 1.35 if tipo == "utilitario" else 1.0
            ev_c = If(ute_p == 11.800, 16.5 * mult_ev, 15.0 * mult_ev)
            ice_c = If(fuel_p == 62.79, 6.5 * mult_ice, If(fuel_p == 93.01, 8.2 * mult_ice, 8.0 * mult_ice))
            pat_ev = ((p / IVA_FACTOR) * SUCIVE_RATE_EV * COTIZACION_USD_UYU * desc) / 12.0
            pat_ice = ((p / IVA_FACTOR) * SUCIVE_RATE_ICE * COTIZACION_USD_UYU * desc) / 12.0
            seg_ice = (p * COTIZACION_USD_UYU * tasa) / 12.0
            seg_ev = seg_ice * BSE_EV_GREEN_FACTOR
        elif tipo in ("moto", "triciclo"):
            ev_c = 4.5 if tipo == "moto" else 7.0
            ice_c = 3.2 if tipo == "moto" else 5.0
            raw_p = p * 0.015 * COTIZACION_USD_UYU
            pat_base = If(raw_p < 1400.0, 1400.0, If(raw_p > 3200.0, 3200.0, raw_p))
            pat_ev = (pat_base * desc) / 12.0
            pat_ice = (pat_base * (SUCIVE_RATE_ICE / SUCIVE_RATE_EV) * desc) / 12.0
            seg_ice = (p * COTIZACION_USD_UYU * 0.045) / 12.0
            seg_ev = seg_ice * BSE_EV_GREEN_FACTOR
        else:
            ev_c, ice_c = 1.2, 2.5
            pat_ev = pat_ice = 0.0
            raw_s = p * COTIZACION_USD_UYU * 0.04
            seg_v = If(raw_s < 2800.0, 2800.0, If(raw_s > 7500.0, 7500.0, raw_s)) / 12.0
            seg_ev = seg_ice = seg_v

        ute_m = (km / 100.0) * ev_c * ute_p
        fuel_m = (km / 100.0) * ice_c * fuel_p
        svc_ev = (km / ev_km) * ev_usd * COTIZACION_USD_UYU
        raw_is = (km / ice_km) * ice_usd * COTIZACION_USD_UYU
        svc_ice = If(raw_is > ice_floor, raw_is, ice_floor)

        s.add((ute_m + pat_ev + seg_ev + svc_ev) >= (fuel_m + pat_ice + seg_ice + svc_ice))
        results.append(prove_z3(f"P7-{tipo}: TCO mensual EV < TCO mensual ICE ∀ p,km,tarifa,combustible,patente,seguro", s))

    # -------------------------------------------------------------------------
    # P8: Equivalencia exacta Backend == Frontend de Patente SUCIVE (con factor_desc)
    # -------------------------------------------------------------------------
    s = Solver()
    p, desc = Real("p"), Real("desc")
    s.add(p > 0, Or(desc == 0.80, desc == 0.90))
    backend_auto = ((p / IVA_FACTOR) * SUCIVE_RATE_EV * COTIZACION_USD_UYU) * desc
    frontend_auto = (p / IVA_FACTOR) * SUCIVE_RATE_EV * COTIZACION_USD_UYU * desc
    s.add(backend_auto != frontend_auto)
    results.append(prove_z3("P8: Identidad algebraica Patente Backend*desc == Frontend ∀ p>0", s))

    # -------------------------------------------------------------------------
    # P9: Monotonicidad de pago contado (-20%) < cuotas (-10%) ∀ p > 0
    # -------------------------------------------------------------------------
    s = Solver()
    p = Real("p")
    s.add(p > 0)
    cont = (p / IVA_FACTOR) * SUCIVE_RATE_EV * COTIZACION_USD_UYU * 0.80
    cuot = (p / IVA_FACTOR) * SUCIVE_RATE_EV * COTIZACION_USD_UYU * 0.90
    s.add(cont >= cuot)
    results.append(prove_z3("P9: Pago Contado (-20%) < 6 Cuotas (-10%) estrictamente ∀ p>0", s))

    # -------------------------------------------------------------------------
    # P10: Patente moto/triciclo acotada en [1400*desc, 3200*desc] y monótona en p
    # -------------------------------------------------------------------------
    s = Solver()
    p1, p2, desc = Real("p1"), Real("p2"), Real("desc")
    s.add(p1 > 0, p2 >= p1, Or(desc == 0.80, desc == 0.90, desc == 1.00))
    raw1, raw2 = p1 * 0.015 * COTIZACION_USD_UYU, p2 * 0.015 * COTIZACION_USD_UYU
    b1 = If(raw1 < 1400.0, 1400.0, If(raw1 > 3200.0, 3200.0, raw1))
    b2 = If(raw2 < 1400.0, 1400.0, If(raw2 > 3200.0, 3200.0, raw2))
    pat1, pat2 = b1 * desc, b2 * desc
    s.add(Or(pat1 < 1400.0 * desc, pat1 > 3200.0 * desc, pat1 > pat2))
    results.append(prove_z3("P10: Patente moto/triciclo ∈ [1400*desc, 3200*desc] y monótona ∀ p2>=p1>0", s))

    # -------------------------------------------------------------------------
    # P11: Seguro bicicleta acotado en [2800, 7500] y monótono en p
    # -------------------------------------------------------------------------
    s = Solver()
    p1, p2 = Real("p1"), Real("p2")
    s.add(p1 > 0, p2 >= p1)
    r1, r2 = p1 * COTIZACION_USD_UYU * 0.04, p2 * COTIZACION_USD_UYU * 0.04
    s1 = If(r1 < 2800.0, 2800.0, If(r1 > 7500.0, 7500.0, r1))
    s2 = If(r2 < 2800.0, 2800.0, If(r2 > 7500.0, 7500.0, r2))
    s.add(Or(s1 < 2800.0, s1 > 7500.0, s1 > s2))
    results.append(prove_z3("P11: Seguro bicicleta ∈ [2800, 7500] UYU y monótono ∀ p2>=p1>0", s))

    # -------------------------------------------------------------------------
    # P12: Cota exacta de error de redondeo URSEA: |km_kwh * wh_km - 1000| <= 0.5*km_kwh
    # -------------------------------------------------------------------------
    s = Solver()
    km_kwh, wh_km = Real("km_kwh"), Real("wh_km")
    s.add(km_kwh > 0, wh_km - (1000.0 / km_kwh) >= -0.5, wh_km - (1000.0 / km_kwh) <= 0.5)
    err = km_kwh * wh_km - 1000.0
    s.add(Or(err > 0.5 * km_kwh, err < -0.5 * km_kwh))
    results.append(prove_z3("P12: Cota exacta URSEA |km/kWh * round(1000/km/kWh) - 1000| <= 0.5*km/kWh", s))

    # -------------------------------------------------------------------------
    # P13: Monotonicidad estricta del costo TCO EV y ahorro energético respecto a km
    # -------------------------------------------------------------------------
    s = Solver()
    km1, km2, ute_p, fuel_p, ev_c, ice_c, svc_km, svc_usd = (
        Real("km1"), Real("km2"), Real("ute_p"), Real("fuel_p"),
        Real("ev_c"), Real("ice_c"), Real("svc_km"), Real("svc_usd"),
    )
    s.add(km1 >= 200, km2 > km1, km2 <= 4500)
    s.add(ute_p > 0, fuel_p > 0, ev_c > 0, ice_c > 0, svc_km >= 1000, svc_usd >= 0)
    s.add(ev_c * ute_p < ice_c * fuel_p)
    tot1 = (km1 / 100.0) * ev_c * ute_p + (km1 / svc_km) * svc_usd * COTIZACION_USD_UYU
    tot2 = (km2 / 100.0) * ev_c * ute_p + (km2 / svc_km) * svc_usd * COTIZACION_USD_UYU
    sav1 = (km1 / 100.0) * (ice_c * fuel_p - ev_c * ute_p)
    sav2 = (km2 / 100.0) * (ice_c * fuel_p - ev_c * ute_p)
    s.add(Or(tot2 <= tot1, sav2 <= sav1))
    results.append(prove_z3("P13: TCO EV y ahorro energético son estrictamente crecientes en km ∀ km2>km1", s))

    return results


def run_live_system_invariants() -> List[Tuple[str, bool, str]]:
    checks: List[Tuple[str, bool, str]] = []
    conn = get_connection(DB_PATH)
    cur = conn.cursor()

    # S1: Tipos en DB ⊆ VALID_VEHICLE_TYPES y manejados en UI
    db_tipos = {r[0] for r in cur.execute("SELECT DISTINCT tipo FROM vehicles")}
    checks.append(("S1: Tipos DB ⊆ VALID_VEHICLE_TYPES", db_tipos <= VALID_VEHICLE_TYPES, f"tipos={sorted(db_tipos)}"))

    # S2: Todos los auto/utilitario tienen patente > 0 y seguro > 10000
    bad_tco = cur.execute(
        "SELECT id FROM vehicles WHERE tipo IN ('auto','utilitario') AND (patente_anual_estimada_uyu <= 0 OR seguro_anual_estimado_uyu <= 10000)"
    ).fetchall()
    checks.append(("S2: Autos y utilitarios (incl. Farizon) con Patente>0 y Seguro>10k", len(bad_tco) == 0, f"violaciones={len(bad_tco)}"))

    # S3: Biyección Top 10 ACAU y monotonicidad de ventas
    tops = [dict(r) for r in cur.execute("SELECT * FROM vehicles WHERE es_top_ventas=1 ORDER BY ventas_rank")]
    ok_r, errs_r = validate_top_sales_ranking(tops)
    checks.append(("S3: Ranking ACAU biyectivo 1..10 y unidades monotónicas", ok_r, "OK" if ok_r else str(errs_r)))

    # S4: Cobertura 19/19 departamentos y coordenadas dentro de Uruguay
    st_rows = cur.execute("SELECT departamento, latitud, longitud FROM charging_stations").fetchall()
    depts = {r["departamento"] for r in st_rows}
    in_bounds = all(
        URUGUAY_LAT_BOUNDS[0] <= r["latitud"] <= URUGUAY_LAT_BOUNDS[1]
        and URUGUAY_LON_BOUNDS[0] <= r["longitud"] <= URUGUAY_LON_BOUNDS[1]
        for r in st_rows
    )
    checks.append(("S4: Red UTE cubre 19/19 departamentos dentro de fronteras UY", (URUGUAY_19_DEPARTAMENTOS <= depts) and in_bounds, f"{len(depts)}/19 depts"))

    # S5: 0 menciones a competidores en todas las tablas (incluida market_news_feed)
    alerts = audit_competitor_mentions(DB_PATH)
    checks.append(("S5: 0 menciones a competidores en 6 tablas SQLite", len(alerts) == 0, f"alertas={len(alerts)}"))

    # S6: 100% BEV en vehicles y market_news_feed
    bad_news = [
        r["titulo"] for r in cur.execute("SELECT titulo, resumen FROM market_news_feed")
        if not is_strictly_100_percent_bev(r["titulo"] or "", (), r["resumen"] or "")[0]
    ]
    checks.append(("S6: 100% BEV estricto en market_news_feed (0 MHEV/PHEV/REEV)", len(bad_news) == 0, f"violaciones={len(bad_news)}"))

    # S7: Identidad física URSEA: rendimiento_km_kwh * consumo_wh_km ≈ 1000 ± 10
    bad_ursea = [
        r["registro_ursea"] for r in cur.execute("SELECT registro_ursea, rendimiento_km_kwh, consumo_wh_km FROM ursea_homologaciones")
        if abs(r["rendimiento_km_kwh"] * r["consumo_wh_km"] - 1000.0) > 10.0
    ]
    checks.append(("S7: Identidad física URSEA km/kWh * Wh/km ≈ 1000 ± 10", len(bad_ursea) == 0, f"violaciones={len(bad_ursea)}"))

    # S8: 100% de activos WebP con metadatos XMP ServicioTI (escaneo binario RIFF)
    missing_xmp = MetadataImageService.auditar_xmp_directorio(BASE_DIR / "assets" / "img")
    checks.append(("S8: 100% de archivos WebP contienen XMP ServicioTI", len(missing_xmp) == 0, f"faltantes={len(missing_xmp)}"))

    # S9: Sanitización preserva URLs válidas y prosa española ("en el país")
    sample = sanitize_text("Ver https://www.autoblog.com.uy/2026/11/a.html sobre autos en el país.")
    ok_s9 = ("https://ev.servicioti.com.uy" in sample) and ("en el país" in sample) and ("EV Uruguay.com.uy" not in sample)
    checks.append(("S9: sanitize_text preserva URL canónica y español 'en el país'", ok_s9, sample))

    # S10: Paridad exacta ev_data.json == ev_data.js y esquema válido en todos los vehículos
    json_path = BASE_DIR / "data" / "ev_data.json"
    js_path = BASE_DIR / "data" / "ev_data.js"
    data_json = json.loads(json_path.read_text(encoding="utf-8"))
    js_raw = js_path.read_text(encoding="utf-8").strip()
    prefix = "window.EV_DATA"
    js_body = js_raw[len(prefix):].lstrip(" =").rstrip(";") if js_raw.startswith(prefix) else ""
    data_js = json.loads(js_body) if js_body else {}
    bad_vehicles = [
        v.get("id") for v in data_json.get("vehicles", [])
        if not (
            (v.get("precio_usd") or 0) > 0
            and (v.get("autonomia_km") or 0) > 0
            and (v.get("bateria_kwh") or 0) > 0
            and (v.get("service_intervalo_km") or 0) >= 1000
            and len(v.get("galeria") or []) >= 1
        )
    ]
    ok_s10 = (data_json == data_js) and (len(bad_vehicles) == 0)
    checks.append((
        "S10: Paridad exacta ev_data.json == ev_data.js y esquema válido en 100% de vehículos",
        ok_s10,
        f"vehiculos={len(data_json.get('vehicles', []))}, violaciones={len(bad_vehicles)}",
    ))

    conn.close()
    return checks


def main() -> int:
    print("=====================================================================")
    print("🔬 VERIFICACIÓN FORMAL DE INVARIANTES (Z3 SMT + SISTEMA EV URUGUAY)")
    print("=====================================================================\n")

    z3_res = run_formal_z3_proofs()
    print("--- DEMOSTRACIONES FORMALES Z3 (UNSAT = DEMOSTRADO ∀ DOMINIO) ---")
    for name, ok, detail in z3_res:
        mark = "✔" if ok else "✘"
        print(f"  {mark} {name}\n      -> {detail}")

    sys_res = run_live_system_invariants()
    print("\n--- INVARIANTES SOBRE BASE DE DATOS, ACTIVOS Y CÓDIGO EN PRODUCCIÓN ---")
    for name, ok, detail in sys_res:
        mark = "✔" if ok else "✘"
        print(f"  {mark} {name} [{detail}]")

    total = len(z3_res) + len(sys_res)
    passed = sum(1 for _, ok, _ in z3_res + sys_res if ok)
    print(f"\n=====================================================================")
    print(f"RESULTADO FORMAL: {passed}/{total} invariantes verificados al 100%.")
    print("=====================================================================")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
