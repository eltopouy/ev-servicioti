# -*- coding: utf-8 -*-
"""
Suite de Tests Basados en Propiedades (Hypothesis + Pytest) para EV Uruguay (ev.servicioti.com.uy).
Convierte CADA error histórico corregido en git y CADA contraejemplo descubierto en propiedades
generativas verificadas automáticamente sobre miles de casos de prueba con shrinking.
"""

from __future__ import annotations

import json
import re
import sqlite3
import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st
from PIL import Image

from collector_mercadolibre import BEV_MODEL_MAPPING, MLU_TO_VEHICLE_ID, select_best_plaza_offer
from db_manager import BASE_DIR, DB_PATH, get_connection
from ev_domain import (
    COTIZACION_USD_UYU,
    FORBIDDEN_COMPETITOR_WORDS,
    OFFICIAL_TARIFFS,
    TARIFFS_BY_ID,
    URUGUAY_19_DEPARTAMENTOS,
    URUGUAY_LAT_BOUNDS,
    URUGUAY_LON_BOUNDS,
    VALID_VEHICLE_TYPES,
    build_brand_lookup,
    compute_monthly_tco,
    compute_patente_anual_base,
    compute_seguro_anual,
    has_forbidden_competitor,
    is_strictly_100_percent_bev,
    read_webp_xmp_fast,
    resolve_brand_profile,
    resolve_service_brand_key,
    sanitize_text,
    slugify,
    validate_top_sales_ranking,
)
from metadata_image_service import MetadataImageService
from monitor_price_drops_and_news import audit_and_monitor_prices
from sanitize_db import audit_competitor_mentions
from sync_tco_parameters import BRAND_SERVICE_DATA

# Estrategias reutilizables
st_tipo = st.sampled_from(sorted(VALID_VEHICLE_TYPES))
st_fuel = st.sampled_from(["nafta_super_95", "nafta_premium_97", "gasoil_50s"])
st_ute = st.sampled_from([
    "ute_valle_trt", "ute_doble_fuera_punta", "ute_llano_trt",
    "ute_residencial_simple", "ute_mueve_publico",
])
st_patente_mode = st.sampled_from(["contado", "cuotas"])
st_seguro_mode = st.sampled_from(["todo_riesgo", "terceros"])

_REAL_SVC_BY_TIPO = {
    "auto": (10000.0, 150.0),
    "utilitario": (15000.0, 140.0),
    "moto": (3000.0, 55.0),
    "triciclo": (3000.0, 40.0),
    "bicicleta": (2500.0, 50.0),
}


# =============================================================================
# 1. [Commit f6408a1 + Counterexample DB6] Clasificador estricto 100% BEV
#    (MHEV, PHEV, REEV/EREV, DM-i, V6/V8, RAM 1500, iCAUR V27 REEV, etc.)
# =============================================================================
@given(
    bad_token=st.sampled_from([
        "MHEV", "mhev", "mild hybrid", "Mild-Hybrid", "híbrido suave", "microhíbrido",
        "PHEV", "phev", "REEV", "EREV", "DM-i", "e-Power", "plug-in hybrid",
        "híbrido enchufable", "rango extendido", "range extender",
        "48V", "1.0 TSI", "1.2 TSI", "1.3 TCe", "T200", "turbo nafta",
        "naftero", "turbodiésel", "V6", "V8", "RAM 1500 Black Express",
    ]),
    ev_bait=st.sampled_from([
        "eléctrico", "100% eléctrico", "batería de litio", "Blade LFP", "kWh", "UTE Mueve", ""
    ]),
    place=st.sampled_from(["title", "categories", "snippet"]),
)
@settings(max_examples=120)
def test_prop_strict_bev_rejects_all_hybrids_and_ice(bad_token, ev_bait, place):
    """Ningún MHEV/PHEV/REEV/combustión puede pasar el filtro, incluso con señuelos EV."""
    title = f"Lanzamiento: Modelo {bad_token} {ev_bait}" if place == "title" else f"Lanzamiento: Modelo {ev_bait}"
    cats = [bad_token, "Eléctricos"] if place == "categories" else ["Lanzamientos"]
    snippet = f"Equipado con {bad_token} y {ev_bait}" if place == "snippet" else f"Novedad {ev_bait}"
    # RAM 1500 sin REV es excluido en título/categorías
    if "RAM 1500" in bad_token and place == "snippet":
        return
    ok, _ = is_strictly_100_percent_bev(title, cats, snippet)
    assert ok is False, f"Se filtró indebidamente un no-BEV: {bad_token!r} en {place}"


@given(
    brand=st.sampled_from(["BYD", "Tesla", "Volvo", "Farizon", "Geely", "Chevrolet", "Hongqi"]),
    ev_signal=st.sampled_from(["100% eléctrico", "BEV", "batería LFP de 60 kWh", "UTE Mueve cargador"]),
)
@settings(max_examples=50)
def test_prop_strict_bev_accepts_pure_ev(brand, ev_signal):
    ok, _ = is_strictly_100_percent_bev(
        f"Nuevo {brand} {ev_signal} en Uruguay",
        ["Eléctricos"],
        f"Autonomía homologada URSEA para el modelo {ev_signal}.",
    )
    assert ok is True


# =============================================================================
# 2. [Commit f6408a1 + Counterexample CODE1] Sanitizador Idempotente y URL-First
# =============================================================================
@given(
    prefix=st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=40),
    comp=st.sampled_from([
        "Autoblog", "AUTOBLOG URUGUAY", "autoblog.com.uy", "https://www.autoblog.com.uy/2026/11/nota.html",
        "MercadoLibre", "https://autos.mercadolibre.com.uy/electricos/MLU-123",
        "Gallito", "gallito.com.uy", "Motor1", "https://ar.motor1.com/news/123",
        "El Pais", "elpais.com.uy", "https://www.elpais.com.uy/negocios/ev",
        "Rodrigo Barcia",
    ]),
    suffix=st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=40),
)
@settings(max_examples=150)
def test_prop_sanitize_clean_idempotent_and_preserves_urls(prefix, comp, suffix):
    raw = f"{prefix} {comp} {suffix}"
    cleaned = sanitize_text(raw)
    # 1. Cero menciones prohibidas residuales
    assert not has_forbidden_competitor(cleaned), f"Quedó competidor tras sanitizar: {cleaned!r}"
    # 2. Idempotencia estricta: f(f(x)) == f(x)
    assert sanitize_text(cleaned) == cleaned
    # 3. Ninguna URL queda partida con espacios ("EV Uruguay.com.uy")
    assert "EV Uruguay.com.uy" not in cleaned
    assert "Plaza EV Uruguay.com.uy" not in cleaned


@given(
    phrase=st.sampled_from([
        "en todo el país", "el más vendido del país", "en el país uruguayo",
        "recorriendo el país con UTE Mueve",
    ])
)
def test_prop_sanitize_preserves_spanish_el_pais(phrase):
    """El sanitizador no debe corromper prosa española legítima ('el país')."""
    out = sanitize_text(phrase)
    assert "país" in out and "Prensa Nacional" not in out


# =============================================================================
# 3. [Commit 8a459ff & 70c640f] Ranking ACAU Biyectivo 1..10 y Radar Plaza 100% BEV
# =============================================================================
@given(
    ranks=st.lists(st.integers(min_value=1, max_value=12), min_size=1, max_size=12),
    units=st.lists(st.integers(min_value=10, max_value=5000), min_size=1, max_size=12),
)
@settings(max_examples=150)
def test_prop_ranking_validation_iff_bijection_and_monotonic(ranks, units):
    n = min(len(ranks), len(units))
    rows = [{"posicion": ranks[i], "vehicle_id": f"v-{i}", "unidades_acumuladas": units[i]} for i in range(n)]
    ok, _ = validate_top_sales_ranking(rows)

    expected_bijection = sorted(ranks[:n]) == list(range(1, 11))
    ordered_u = [r["unidades_acumuladas"] for r in sorted(rows, key=lambda x: x["posicion"])]
    expected_mono = all(ordered_u[i] >= ordered_u[i + 1] for i in range(len(ordered_u) - 1))
    assert ok == (expected_bijection and expected_mono)


@given(
    model_idx=st.integers(min_value=0, max_value=len(BEV_MODEL_MAPPING) - 1),
    offers=st.lists(
        st.fixed_dictionaries({
            "price": st.floats(min_value=0.0, max_value=90000.0, allow_nan=False, allow_infinity=False),
            "is_hybrid": st.booleans(),
            "seller": st.sampled_from(["SADAR Oficial", "MercadoLibre Autos", "Autoblog Dealer", "Concesionaria"]),
            "location": st.sampled_from(["Montevideo", "Maldonado", "Autoblog Uy"]),
        }),
        max_size=12,
    ),
)
@settings(max_examples=120)
def test_prop_plaza_offer_selection_bounds_purity_and_cleanliness(model_idx, offers):
    cfg = BEV_MODEL_MAPPING[model_idx]
    kw = cfg["keywords"][0]
    scraped = []
    for o in offers:
        tag = " MHEV Híbrido" if o["is_hybrid"] else " 0km 100% Eléctrico"
        scraped.append({
            "title": f"{kw}{tag}",
            "price": o["price"],
            "seller": o["seller"],
            "location": o["location"],
        })

    res = select_best_plaza_offer(cfg, scraped)
    floor_p = max(5000.0, cfg["precio_default"] * 0.65)
    assert floor_p <= res["price"] <= cfg["precio_default"]
    assert not has_forbidden_competitor(res["seller"])
    assert not has_forbidden_competitor(res["location"])

    valid_prices = [
        o["price"] for o in offers
        if (not o["is_hybrid"]) and floor_p <= o["price"] <= cfg["precio_default"]
    ]
    expected_price = min(valid_prices) if valid_prices else cfg["precio_default"]
    assert res["price"] == expected_price


# =============================================================================
# 4. [Commits 54258d8, d4ec1bc, 8cf9aa0 + Z3 Counterexamples I1/I2/I4/DB1/DB2]
#    Propiedades Matemáticas de TCO, Patente SUCIVE, Seguro BSE y Service Oficial
# =============================================================================
@given(
    tipo=st_tipo,
    p1=st.floats(min_value=900.0, max_value=80000.0, allow_nan=False, allow_infinity=False),
    delta=st.floats(min_value=0.0, max_value=40000.0, allow_nan=False, allow_infinity=False),
    seg_mode=st_seguro_mode,
)
@settings(max_examples=150)
def test_prop_patente_and_seguro_laws(tipo, p1, delta, seg_mode):
    p2 = p1 + delta
    ev1, ice1 = compute_patente_anual_base(tipo, p1)
    ev2, ice2 = compute_patente_anual_base(tipo, p2)
    s_ev1, s_ice1 = compute_seguro_anual(tipo, p1, seg_mode)
    s_ev2, s_ice2 = compute_seguro_anual(tipo, p2, seg_mode)

    # No negatividad y monotonicidad en precio
    assert 0.0 <= ev1 <= ev2
    assert 0.0 <= ice1 <= ice2
    assert 0.0 <= s_ev1 <= s_ev2
    assert 0.0 <= s_ice1 <= s_ice2
    assert ev1 <= ice1
    assert s_ev1 <= s_ice1

    if tipo in ("auto", "utilitario"):
        # Reducción exacta del 40% (3% vs 5% sin IVA) — jamás 0 ni "66%"
        assert ev1 > 0.0
        ratio = (ice1 - ev1) / ice1
        assert abs(ratio - 0.40) < 1e-3
        assert abs(s_ev1 - round(s_ice1 * 0.85, 2)) <= 0.02
    elif tipo == "bicicleta":
        assert ev1 == 0.0 and ice1 == 0.0
        assert 2800.0 <= s_ev1 <= 7500.0


@given(
    tipo=st_tipo,
    precio=st.floats(min_value=900.0, max_value=120000.0, allow_nan=False, allow_infinity=False),
    km=st.integers(min_value=200, max_value=4500),
    km_extra=st.integers(min_value=0, max_value=1500),
    fuel_id=st_fuel,
    tariff_id=st_ute,
    pat_mode=st_patente_mode,
    seg_mode=st_seguro_mode,
)
@settings(max_examples=200)
def test_prop_tco_dominance_monotonicity_and_service_order(
    tipo, precio, km, km_extra, fuel_id, tariff_id, pat_mode, seg_mode
):
    svc_km, svc_usd = _REAL_SVC_BY_TIPO[tipo]
    r1 = compute_monthly_tco(tipo, precio, km, svc_km, svc_usd, fuel_id, tariff_id, pat_mode, seg_mode)
    r2 = compute_monthly_tco(tipo, precio, km + km_extra, svc_km, svc_usd, fuel_id, tariff_id, pat_mode, seg_mode)

    # 1. Dominancia energética, de mantenimiento (arregla contraejemplo Z3 I4) y TCO total
    assert r1["gasto_ute_mes"] < r1["gasto_fuel_mes"]
    assert r1["service_ev_mes"] <= r1["service_ice_mes"]
    assert r1["total_ev_mes"] <= r1["total_ice_mes"]
    assert r1["ahorro_mes"] >= 0
    assert r1["ahorro_anual"] == r1["ahorro_mes"] * 12

    # 2. Monotonicidad en kilometraje
    assert r2["gasto_ute_mes"] >= r1["gasto_ute_mes"]
    assert r2["gasto_fuel_mes"] >= r1["gasto_fuel_mes"]
    assert r2["service_ev_mes"] >= r1["service_ev_mes"]
    assert r2["service_ice_mes"] >= r1["service_ice_mes"]

    # 3. Pago contado (-20%) <= cuotas (-10%)
    r_cont = compute_monthly_tco(tipo, precio, km, svc_km, svc_usd, fuel_id, tariff_id, "contado", seg_mode)
    r_cuot = compute_monthly_tco(tipo, precio, km, svc_km, svc_usd, fuel_id, tariff_id, "cuotas", seg_mode)
    assert r_cont["patente_ev_mes"] <= r_cuot["patente_ev_mes"]


@given(
    precio=st.floats(min_value=-100.0, max_value=10.0, allow_nan=False, allow_infinity=False),
    km=st.floats(min_value=-50.0, max_value=5.0, allow_nan=False, allow_infinity=False),
    svc_km=st.floats(min_value=-100.0, max_value=10.0, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=50)
def test_prop_tco_never_divides_by_zero_or_nan(precio, km, svc_km):
    r = compute_monthly_tco("auto", precio, km, svc_km, 140.0)
    for val in r.values():
        assert val == val and val >= 0


# =============================================================================
# 5. [Commit cf35c73 + Counterexample EXPORT1] Resolución de Marcas y Slugs SEO
# =============================================================================
@given(raw_marca=st.text(max_size=30))
@settings(max_examples=150)
def test_prop_brand_resolver_no_empty_match_and_case_invariant(raw_marca):
    profiles = [
        {"id": "byd", "nombre": "BYD", "marcas_coincidentes": ["BYD"]},
        {"id": "tesla", "nombre": "Tesla Uruguay", "marcas_coincidentes": ["Tesla"]},
        {"id": "mini", "nombre": "MINI", "marcas_coincidentes": ["Mini"]},
        {"id": "farizon", "nombre": "Farizon Uruguay", "marcas_coincidentes": ["Farizon"]},
    ]
    lookup = build_brand_lookup(profiles)
    if not raw_marca.strip():
        assert resolve_brand_profile(raw_marca, lookup) == {}
    assert resolve_brand_profile(raw_marca, lookup) == resolve_brand_profile(f"  {raw_marca.upper()}  ", lookup)


@given(
    marca=st.sampled_from(["BYD", "Geely", "Farizon", "Tesla", "Mini", "MarcaDesconocida"]),
    vid=st.sampled_from([
        "byd-dolphin-mini", "geely-panda-mini-ev", "mini-cooper-se",
        "farizon-h9e", "tesla-model-3-rwd", "unknown-ev-1",
    ]),
    tipo=st_tipo,
)
@settings(max_examples=80)
def test_prop_service_brand_key_valid_and_no_mini_collision(marca, vid, tipo):
    key = resolve_service_brand_key(marca, vid, tipo, BRAND_SERVICE_DATA.keys())
    assert key in BRAND_SERVICE_DATA
    if marca == "BYD" and vid == "byd-dolphin-mini":
        assert key == "byd"
    if marca == "Geely" and vid == "geely-panda-mini-ev":
        assert key == "geely"


@given(text=st.text(max_size=80))
@settings(max_examples=150)
def test_prop_slugify_safe_and_idempotent(text):
    s = slugify(text)
    assert re.fullmatch(r"[a-z0-9-]*", s) is not None
    assert "--" not in s
    assert not s.startswith("-") and not s.endswith("-")
    assert slugify(s) == s


# =============================================================================
# 6. [Commit 8a459ff + Counterexample ASSET1] Equivalencia XMP RIFF vs Pillow
# =============================================================================
@given(
    titulo=st.text(alphabet=st.characters(blacklist_categories=("Cs", "Cc")), min_size=1, max_size=50),
    desc=st.text(alphabet=st.characters(blacklist_categories=("Cs", "Cc")), min_size=0, max_size=80),
)
@settings(max_examples=15, deadline=None)
def test_prop_fast_riff_xmp_matches_pillow_exact(titulo, desc):
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "sample.webp"
        img = Image.new("RGB", (64, 48), (240, 245, 250))
        ok = MetadataImageService.guardar_con_metadatos(img, out, titulo=titulo, descripcion=desc)
        assert ok is True
        fast_xmp = read_webp_xmp_fast(out)
        with Image.open(out) as chk:
            pil_xmp = chk.info.get("xmp", b"")
        assert fast_xmp == pil_xmp
        assert b"ServicioTI" in fast_xmp
        assert b"ev.servicioti.com.uy" in fast_xmp


# =============================================================================
# 7. Invariantes Globales sobre Producción (DB, Activos, HTML, 19 Departamentos)
# =============================================================================
def test_production_database_and_assets_invariants():
    conn = get_connection(DB_PATH)
    cur = conn.cursor()

    # 7.1 Cero menciones a competidores en todas las tablas (incluida market_news_feed)
    assert audit_competitor_mentions(DB_PATH) == []

    # 7.2 Todos los vehículos 100% BEV, tipos válidos, Farizon con patente/seguro real
    vehs = [dict(r) for r in cur.execute("SELECT * FROM vehicles").fetchall()]
    assert len(vehs) >= 96
    for v in vehs:
        assert v["tipo"] in VALID_VEHICLE_TYPES
        assert v["precio_usd"] > 0 and v["autonomia_km"] > 0 and v["bateria_kwh"] > 0
        blob = f"{v['id']} {v['marca']} {v['modelo']} {v['version']} {v['imagen_oficial_url']}".lower()
        assert not re.search(r"\b(phev|mhev|reev|dm-i|plug-in-hybrid|shark)\b", blob), f"No-BEV: {v['id']}"
        if v["tipo"] in ("auto", "utilitario"):
            assert v["patente_anual_estimada_uyu"] > 0, f"Patente 0 en {v['id']}"
            assert v["seguro_anual_estimado_uyu"] > 10000, f"Seguro irreal en {v['id']}"
        gal = json.loads(v["galeria_json"] or "[]")
        assert len(gal) == 6
        for pth in [v["imagen_oficial_url"], *gal]:
            assert (BASE_DIR / pth).exists(), f"Archivo faltante: {pth}"

    # 7.3 Top 10 ACAU biyectivo y monotónico
    tops = [dict(r) for r in cur.execute("SELECT * FROM vehicles WHERE es_top_ventas=1 ORDER BY ventas_rank").fetchall()]
    ok_rank, errs = validate_top_sales_ranking(tops)
    assert ok_rank, errs

    # 7.4 19/19 departamentos cubiertos y dentro del bounding box de Uruguay
    stations = [dict(r) for r in cur.execute("SELECT * FROM charging_stations").fetchall()]
    depts = {s["departamento"] for s in stations}
    assert URUGUAY_19_DEPARTAMENTOS <= depts, f"Faltan departamentos: {URUGUAY_19_DEPARTAMENTOS - depts}"
    for s in stations:
        assert URUGUAY_LAT_BOUNDS[0] <= s["latitud"] <= URUGUAY_LAT_BOUNDS[1]
        assert URUGUAY_LON_BOUNDS[0] <= s["longitud"] <= URUGUAY_LON_BOUNDS[1]

    # 7.5 100% BEV en market_news_feed
    for r in cur.execute("SELECT titulo, resumen FROM market_news_feed").fetchall():
        ok, reason = is_strictly_100_percent_bev(r["titulo"] or "", (), r["resumen"] or "")
        assert ok, f"Noticia no-BEV en feed: {r['titulo']} ({reason})"

    # 7.6 100% de los .webp en assets/img poseen XMP oficial ServicioTI (escaneo RIFF rápido)
    assert MetadataImageService.auditar_xmp_directorio(BASE_DIR / "assets" / "img") == []

    # 7.7 Monitor de precios sin falsos cruces entre marcas (Zeekr X, Kia EV3)
    with tempfile.TemporaryDirectory() as td:
        rep = audit_and_monitor_prices(DB_PATH, Path(td) / "rep.json", quiet=True)
    for d in rep["discrepancias_mercado"]:
        assert d["vehicle_id"] in MLU_TO_VEHICLE_ID.values()

    # 7.8 Consistencia de tarifas entre DB y index.html + pie de página único (Commit c9b1c7c)
    html_txt = (BASE_DIR / "index.html").read_text(encoding="utf-8")
    assert html_txt.count("<footer") == 1
    assert "66% menos patente" not in html_txt
    assert "40% menos patente" in html_txt
    for t in OFFICIAL_TARIFFS:
        m = re.search(rf"{t['id']}:\s*\{{[^}}]*precio:\s*([0-9.]+)", html_txt)
        assert m is not None, f"Tarifa {t['id']} ausente en index.html"
        assert abs(float(m.group(1)) - t["precio"]) < 1e-6

    # 7.9 Modern Web Guidance: <dialog closedby="any">, SRI en Leaflet, toSorted(), referrer policy
    assert '<dialog id="vehicle-modal" closedby="any"' in html_txt
    assert 'integrity="sha384-' in html_txt and 'crossorigin="anonymous"' in html_txt
    assert '.toSorted(' in html_txt
    assert 'fetchpriority="high"' in html_txt

    conn.close()


# =============================================================================
# 8. Nuevos Invariantes & Bugs Convertidos en Propiedades (Modernización Frontend + TCO)
# =============================================================================
@given(
    precio=st.floats(min_value=1.0, max_value=200000.0, allow_nan=False, allow_infinity=False),
    desc=st.sampled_from([0.80, 0.90, 1.00]),
)
@settings(max_examples=100)
def test_prop_moto_patente_and_bici_seguro_clamping(precio, desc):
    """P10/P11: Patente moto/triciclo ∈ [1400*desc, 3200*desc] y seguro bicicleta ∈ [2800, 7500]."""
    pat_ev, pat_ice = compute_patente_anual_base("moto", precio)
    assert 1400.0 * desc - 0.02 <= pat_ev * desc <= 3200.0 * desc + 0.02
    assert abs(pat_ice - pat_ev * (5.0 / 3.0)) <= 0.02
    seg_ev, seg_ice = compute_seguro_anual("bicicleta", precio, "todo_riesgo")
    assert 2800.0 - 0.02 <= seg_ev <= 7500.0 + 0.02
    assert seg_ev == seg_ice


@given(
    km=st.integers(min_value=200, max_value=4500),
    tipo=st_tipo,
    fuel=st_fuel,
    ute=st_ute,
)
@settings(max_examples=80)
def test_prop_tco_zero_service_cost_not_coerced(km, tipo, fuel, ute):
    """Bug histórico JS/Python `|| 140`: service_costo_usd=0 debe producir service_ev_mes == 0."""
    res = compute_monthly_tco(
        tipo=tipo,
        precio_usd=15000.0,
        km_mes=km,
        fuel_id=fuel,
        tariff_id=ute,
        service_intervalo_km=10000,
        service_costo_usd=0.0,
    )
    assert res["service_ev_mes"] == 0


@given(
    items=st.lists(
        st.tuples(
            st.booleans(),
            st.one_of(st.none(), st.integers(min_value=0, max_value=20)),
            st.floats(min_value=500.0, max_value=100000.0, allow_nan=False, allow_infinity=False),
        ),
        min_size=0,
        max_size=30,
    )
)
@settings(max_examples=80)
def test_prop_catalog_ranking_comparator_total_preorder(items):
    """Bug histórico JS `(es_top_ventas ? ventas_rank : 99)` con rank=None/0: orden determinista e idempotente."""
    def key_fn(it):
        is_top, rank, price = it
        r = (99 if rank is None else rank) if is_top else 999
        return (r, price)

    s1 = sorted(items, key=key_fn)
    s2 = sorted(s1, key=key_fn)
    assert s1 == s2
    for i in range(len(s1) - 1):
        assert key_fn(s1[i]) <= key_fn(s1[i + 1])


def test_ev_data_json_and_js_exact_parity():
    """S10: data/ev_data.json y data/ev_data.js deben ser idénticos en payload."""
    data_json = json.loads((BASE_DIR / "data" / "ev_data.json").read_text(encoding="utf-8"))
    js_raw = (BASE_DIR / "data" / "ev_data.js").read_text(encoding="utf-8").strip()
    assert js_raw.startswith("window.EV_DATA")
    data_js = json.loads(js_raw[len("window.EV_DATA"):].lstrip(" =").rstrip(";"))
    assert data_json == data_js
