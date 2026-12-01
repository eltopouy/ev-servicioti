# -*- coding: utf-8 -*-
"""Núcleo de dominio puro y formalmente verificable (Z3 + Hypothesis) — EV Uruguay."""
from __future__ import annotations

import math
import re
import struct
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

COTIZACION_USD_UYU = 41.00
IVA_FACTOR = 1.22
SUCIVE_RATE_EV = 0.03
SUCIVE_RATE_ICE = 0.05
BSE_EV_GREEN_FACTOR = 0.85

VALID_VEHICLE_TYPES = frozenset({"auto", "utilitario", "triciclo", "moto", "bicicleta"})
URUGUAY_19_DEPARTAMENTOS = frozenset({
    "Artigas", "Canelones", "Cerro Largo", "Colonia", "Durazno", "Flores", "Florida",
    "Lavalleja", "Maldonado", "Montevideo", "Paysandú", "Río Negro", "Rivera", "Rocha",
    "Salto", "San José", "Soriano", "Tacuarembó", "Treinta y Tres",
})
URUGUAY_LAT_BOUNDS = (-35.5, -30.0)
URUGUAY_LON_BOUNDS = (-58.5, -53.0)
FORBIDDEN_COMPETITOR_WORDS = ("autoblog", "mercadolibre", "gallito", "motor1", "el pais", "elpais")

_TARIFF_FIELDS = ("id", "categoria", "nombre", "unidad", "precio", "consumo_tipico_100km", "descripcion", "fuente_oficial", "fecha_vigencia")
_TARIFF_ROWS = (
    ("nafta_super_95", "combustible", "Nafta Súper 95", "$/litro", 90.45, 8.0,
     "Combustible más utilizado en Uruguay. Precio oficial regulado por MIEM/URSEA.", "Poder Ejecutivo / MIEM / ANCAP / URSEA", "Noviembre 2026"),
    ("nafta_premium_97", "combustible", "Nafta Premium 97", "$/litro", 93.01, 8.2,
     "Combustible de alto octanaje con aditivos detergentes de última generación.", "Poder Ejecutivo / MIEM / ANCAP / URSEA", "Noviembre 2026"),
    ("gasoil_50s", "combustible", "Gasoil 50-S (Diésel)", "$/litro", 62.79, 6.5,
     "Diésel bajo en azufre utilizado en utilitarios, camionetas y motores gasoleros.", "Poder Ejecutivo / MIEM / ANCAP / URSEA", "Noviembre 2026"),
    ("ute_valle_trt", "electricidad_ute", "UTE Plan Inteligente — Valle Nocturno (00 a 07 hs)", "$/kWh", 2.443, 15.0,
     "La tarifa residencial más económica del país para programar carga con Wallbox.", "UTE — Pliego Tarifario Residencial Triple Horario", "Pliego Tarifario Vigente UTE"),
    ("ute_llano_trt", "electricidad_ute", "UTE Plan Inteligente — Llano Diurno / Fin de Semana", "$/kWh", 5.172, 15.0,
     "Carga diurna fuera de punta y 24 hs de sábados, domingos y feriados.", "UTE — Plan Inteligente Residencial", "Pliego Tarifario Vigente UTE"),
    ("ute_doble_fuera_punta", "electricidad_ute", "UTE Doble Horario — Fuera de Punta (20 hs al día)", "$/kWh", 4.614, 15.0,
     "Hogares con tarifa doble horario que cargan fuera del horario punta.", "UTE — Tarifa Residencial Doble Horario", "Pliego Tarifario Vigente UTE"),
    ("ute_residencial_simple", "electricidad_ute", "UTE Tarifa Residencial Simple (Tarifa Plana)", "$/kWh", 8.200, 15.0,
     "Tarifa estándar tradicional de UTE sin diferenciación horaria.", "UTE — Tarifa Residencial Simple", "Pliego Tarifario Vigente UTE"),
    ("ute_mueve_publico", "electricidad_ute", "Red Pública UTE Mueve — Carga Rápida DC (Ruta)", "$/kWh", 11.800, 16.5,
     "Carga rápida en ruta 50-120 kW (CCS2 y GB/T) mediante app UTE Mueve o RFID.", "Red UTE Mueve / URSEA", "Red Nacional de Carga UTE"),
)
OFFICIAL_TARIFFS: List[Dict[str, Any]] = [dict(zip(_TARIFF_FIELDS, r)) for r in _TARIFF_ROWS]
TARIFFS_BY_ID: Dict[str, Dict[str, Any]] = {t["id"]: t for t in OFFICIAL_TARIFFS}


def round_half_up(x: float) -> int:
    """Redondeo half-up idéntico a JS Math.round(x) para x >= 0 (elimina divergencia con banker's rounding)."""
    return int(math.floor(x + 0.5))


def compute_patente_anual_base(tipo: str, precio_usd: float, cotiz: float = COTIZACION_USD_UYU) -> Tuple[float, float]:
    """(patente_ev_anual_uyu, patente_ice_anual_uyu) base antes de descuento contado/cuotas."""
    p = max(0.0, float(precio_usd or 0.0))
    if tipo in ("auto", "utilitario"):
        sin_iva = p / IVA_FACTOR
        return round(sin_iva * SUCIVE_RATE_EV * cotiz, 2), round(sin_iva * SUCIVE_RATE_ICE * cotiz, 2)
    if tipo in ("moto", "triciclo"):
        ev = round(min(3200.0, max(1400.0, p * 0.015 * cotiz)), 2)
        return ev, round(ev * (SUCIVE_RATE_ICE / SUCIVE_RATE_EV), 2)
    return 0.0, 0.0


def compute_seguro_anual(
    tipo: str, precio_usd: float, seguro_mode: str = "todo_riesgo", cotiz: float = COTIZACION_USD_UYU
) -> Tuple[float, float]:
    """(seguro_ev_anual_uyu, seguro_ice_anual_uyu) con 15% bonificación verde BSE."""
    p = max(0.0, float(precio_usd or 0.0))
    if tipo in ("auto", "utilitario"):
        ice = round(p * cotiz * (0.038 if seguro_mode == "todo_riesgo" else 0.022), 2)
        return round(ice * BSE_EV_GREEN_FACTOR, 2), ice
    if tipo in ("moto", "triciclo"):
        ice = round(p * cotiz * 0.045, 2)
        return round(ice * BSE_EV_GREEN_FACTOR, 2), ice
    val = round(min(7500.0, max(2800.0, p * cotiz * 0.04)), 2)
    return val, val


def compute_monthly_tco(
    tipo: str,
    precio_usd: float,
    km_mes: float,
    service_intervalo_km: Optional[float] = 20000.0,
    service_costo_usd: Optional[float] = 140.0,
    fuel_id: str = "nafta_super_95",
    tariff_id: str = "ute_valle_trt",
    patente_mode: str = "contado",
    seguro_mode: str = "todo_riesgo",
    tariffs_map: Optional[Dict[str, Dict[str, Any]]] = None,
    cotiz: float = COTIZACION_USD_UYU,
) -> Dict[str, float]:
    """Desglose mensual y anual TCO EV vs ICE con paridad exacta Python == JS (round_half_up)."""
    tmap = tariffs_map or TARIFFS_BY_ID
    fuel = tmap.get(fuel_id, TARIFFS_BY_ID["nafta_super_95"])
    ute = tmap.get(tariff_id, TARIFFS_BY_ID["ute_valle_trt"])

    km = max(1.0, float(km_mes))
    svc_km = max(1000.0, float(20000.0 if service_intervalo_km is None else service_intervalo_km))
    svc_usd = max(0.0, float(140.0 if service_costo_usd is None else service_costo_usd))

    if tipo == "moto":
        ev_c100, ice_c100 = 4.5, 3.2
    elif tipo == "triciclo":
        ev_c100, ice_c100 = 7.0, 5.0
    elif tipo == "bicicleta":
        ev_c100, ice_c100 = 1.2, 2.5
    elif tipo == "utilitario":
        ev_c100, ice_c100 = ute["consumo_tipico_100km"] * 1.25, fuel["consumo_tipico_100km"] * 1.35
    else:
        ev_c100, ice_c100 = ute["consumo_tipico_100km"], fuel["consumo_tipico_100km"]

    gasto_ute_mes = round_half_up((km / 100.0) * ev_c100 * ute["precio"])
    gasto_fuel_mes = round_half_up((km / 100.0) * ice_c100 * fuel["precio"])

    factor_desc = 0.80 if patente_mode == "contado" else 0.90
    pat_ev_base, pat_ice_base = compute_patente_anual_base(tipo, precio_usd, cotiz)
    patente_ev_mes = round_half_up((pat_ev_base * factor_desc) / 12.0)
    patente_ice_mes = round_half_up((pat_ice_base * factor_desc) / 12.0)

    seg_ev_anual, seg_ice_anual = compute_seguro_anual(tipo, precio_usd, seguro_mode, cotiz)
    seguro_ev_mes = round_half_up(seg_ev_anual / 12.0)
    seguro_ice_mes = round_half_up(seg_ice_anual / 12.0)

    service_ev_mes = round_half_up((km / svc_km) * svc_usd * cotiz)
    _ice_svc = {"auto": (1150, 10000.0, 260.0), "utilitario": (1150, 10000.0, 260.0),
                "moto": (600, 3000.0, 110.0), "triciclo": (600, 3000.0, 100.0)}
    floor_s, div_s, usd_s = _ice_svc.get(tipo, (450, 2500.0, 75.0))
    service_ice_mes = max(floor_s, round_half_up((km / div_s) * usd_s * cotiz))

    total_ev_mes = gasto_ute_mes + patente_ev_mes + seguro_ev_mes + service_ev_mes
    total_ice_mes = gasto_fuel_mes + patente_ice_mes + seguro_ice_mes + service_ice_mes
    ahorro_mes = max(0, total_ice_mes - total_ev_mes)
    ahorro_energia_mes = max(0, gasto_fuel_mes - gasto_ute_mes)

    return {
        "gasto_ute_mes": gasto_ute_mes, "gasto_fuel_mes": gasto_fuel_mes,
        "patente_ev_mes": patente_ev_mes, "patente_ice_mes": patente_ice_mes,
        "seguro_ev_mes": seguro_ev_mes, "seguro_ice_mes": seguro_ice_mes,
        "service_ev_mes": service_ev_mes, "service_ice_mes": service_ice_mes,
        "total_ev_mes": total_ev_mes, "total_ev_anual": total_ev_mes * 12,
        "total_ice_mes": total_ice_mes, "total_ice_anual": total_ice_mes * 12,
        "ahorro_mes": ahorro_mes, "ahorro_anual": ahorro_mes * 12,
        "ahorro_energia_mes": ahorro_energia_mes,
        "ahorro_energia_pct": round_half_up((ahorro_energia_mes / gasto_fuel_mes) * 100) if gasto_fuel_mes > 0 else 0,
    }


# --- Filtro Estricto 100% BEV ---
_RE_POWERTRAIN_EXCLUSION_ANYWHERE = re.compile(
    r"(?i)\b(?:mhev|phev|reev|erev|dm-i|e-power|t200|48v|v6|v8|hemi|pentastar)\b"
    r"|mild[\s-]+hybrid|plug[\s-]?in\s+hybrid|h[íi]brido\s+(?:suave|enchufable)"
    r"|micro[\s-]?h[íi]brido|rango\s+extendido|range\s+extender"
    r"|1\.[0-9]\s*(?:tsi|tce|msi|mpi|tfsi|gdi|turbo)|2\.[0-9]\s*(?:tdi|tsi|turbo)"
    r"|turbo\s+nafta|naftero|turbodi[ée]sel|hurricane\s+6"
)
_RE_TITLE_CAT_ICE_EXCLUSION = re.compile(
    r"(?i)\b(?:di[ée]sel|gasoil|bencina|nafta|h[íi]brido|h[íi]brida|cilindros)\b"
    r"|motor\s+(?:a\s+)?combusti[oó]n|motor\s+t[ée]rmico|\bram\s+1500\b(?!.*\brev\b)"
)
_RE_BEV_POSITIVE = re.compile(
    r"(?i)100%\s*el[ée]ctric[oa]s?|\bel[ée]ctric[oa]s?\b|\bbev\b|a\s+bater[íi]a"
    r"|bater[íi]a\s+de\s+litio|\bblade\b|\blfp\b|\bkwh\b|cero\s+emisiones"
    r"|ute\s+mueve|\bcargador(?:es)?\b|recarga\s+r[áa]pida|red\s+de\s+carga"
    r"|\bsucive\b|\bursea\b|electrolinera|cuadriciclos|\behs5\b|\bzeekr\b|\bmodel\s+[3y]\b"
)
MARCAS_CONOCIDAS = (
    "BYD", "Volvo", "Geely", "Zeekr", "JAC", "Dongfeng", "Nammi", "Renault", "Nissan",
    "Omoda", "Jaecoo", "GWM", "Chery", "Hyundai", "Kia", "Maxus", "BMW", "Audi",
    "Mercedes-Benz", "Tesla", "Chevrolet", "Volkswagen", "Toyota", "Hongqi", "Bestune",
    "MCrown", "KGM", "Smart", "Microlino", "Farizon", "Loop Bikes", "VoltBike",
    "Sunra", "Yadea", "Wheele", "Xiaomi",
)
_RE_MARCAS = [(m, re.compile(rf"(?i)\b{re.escape(m)}\b")) for m in MARCAS_CONOCIDAS]


def is_strictly_100_percent_bev(
    title: str, categories: Iterable[str] = (), snippet: str = "", content_html: str = ""
) -> Tuple[bool, str]:
    head = f"{title or ''} {' '.join(str(c or '') for c in (categories or ()))}"
    head_snip = f"{head} {snippet or ''}"
    if m := _RE_POWERTRAIN_EXCLUSION_ANYWHERE.search(head_snip):
        return False, f"Tren motriz excluido (no 100% BEV): {m.group(0)}"
    if m := _RE_TITLE_CAT_ICE_EXCLUSION.search(head):
        return False, f"Término de combustión/híbrido en título/categoría: {m.group(0)}"
    if _RE_BEV_POSITIVE.search(f"{head_snip} {content_html or ''}"):
        return True, "100% Eléctrico / BEV / Infraestructura"
    return False, "Sin señal positiva de movilidad 100% BEV"


def detect_brands(text: str) -> str:
    found = [name for name, pat in _RE_MARCAS if pat.search(str(text or ""))]
    return ", ".join(found) if found else "Movilidad Eléctrica"


# --- Sanitizador Idempotente (URL-First, preserva "el país" y "el paisaje") ---
_SANITIZE_RULES: Tuple[Tuple[re.Pattern, str], ...] = (
    (re.compile(r"(?i)https?://(?:www\.|autos\.)?(?:autoblog|mercadolibre|gallito|elpais)\.com\.uy[^\s\"'<>]*"), "https://ev.servicioti.com.uy"),
    (re.compile(r"(?i)https?://(?:www\.|ar\.)?motor1\.com[^\s\"'<>]*"), "https://ev.servicioti.com.uy"),
    (re.compile(r"(?i)\b(?:www\.|autos\.)?(?:autoblog|mercadolibre|gallito|elpais)\.com\.uy[^\s\"'<>]*"), "ev.servicioti.com.uy"),
    (re.compile(r"(?i)\b(?:www\.|ar\.)?motor1\.com[^\s\"'<>]*"), "ev.servicioti.com.uy"),
    (re.compile(r"(?i)autoblog\s*uruguay"), "EV Uruguay"),
    (re.compile(r"(?i)autoblog"), "EV Uruguay"),
    (re.compile(r"(?i)rodrigo\s+barcia"), "Redacción EV Uruguay / ServicioTI"),
    (re.compile(r"(?i)mercadolibre"), "Plaza EV Uruguay"),
    (re.compile(r"(?i)gallito"), "Plaza de Usados"),
    (re.compile(r"(?i)motor1"), "Prensa Especializada"),
    (re.compile(r"(?i)elpais"), "Prensa Nacional"),
    (re.compile(r"(?i)\bdiario\s+el\s+pa[íi]s\b"), "Prensa Nacional"),
    (re.compile(r"(?i)\bel\s+pais\b"), "Prensa Nacional"),
)
# Alineado exactamente con _SANITIZE_RULES: \bel\s+pais\b evita falso positivo en "el paisaje"/"el paisano".
_RE_FORBIDDEN = re.compile(r"autoblog|mercadolibre|gallito|motor1|\bel\s+pais\b|elpais", re.IGNORECASE | re.ASCII)
_RE_ANY_SANITIZE = re.compile(
    r"autoblog|mercadolibre|gallito|motor1|\bel\s+pais\b|elpais|rodrigo\s+barcia|\bdiario\s+el\s+pa[íi]s\b",
    re.IGNORECASE,
)


def sanitize_text(text: Optional[str]) -> str:
    """Invariantes ∀ s: not has_forbidden_competitor(sanitize_text(s)) ∧ sanitize_text²(s) == sanitize_text(s)."""
    if not text:
        return ""
    out = str(text)
    if not _RE_ANY_SANITIZE.search(out):
        return out.strip()
    for pat, repl in _SANITIZE_RULES:
        out = pat.sub(repl, out)
    return out.strip()


def has_forbidden_competitor(text: Optional[str]) -> bool:
    return bool(_RE_FORBIDDEN.search(str(text or "")))


# --- Resolución de Marcas, Rankings y Slugs ---
def build_brand_lookup(brand_profiles: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    lookup: Dict[str, Dict[str, Any]] = {}
    for bp in brand_profiles:
        for alias in bp.get("marcas_coincidentes") or ():
            if k := str(alias).lower().strip():
                lookup[k] = bp
        for field in ("nombre", "id"):
            if k := str(bp.get(field) or "").lower().strip():
                lookup[k] = bp
    return lookup


def resolve_brand_profile(marca: Optional[str], lookup: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    key = (marca or "").lower().strip()
    if not key:
        return {}
    if key in lookup:
        return lookup[key]
    if len(key) >= 2:
        for k, prof in lookup.items():
            if len(k) >= 2 and (re.search(rf"\b{re.escape(k)}\b", key) or re.search(rf"\b{re.escape(key)}\b", k)):
                return prof
    return {}


def resolve_service_brand_key(marca: str, vehicle_id: str, tipo: str, valid_keys: Iterable[str]) -> str:
    keys = set(valid_keys)
    m = (marca or "").lower().strip()
    for cand in (m, slugify(m), (vehicle_id or "").lower().split("-")[0]):
        if cand in keys:
            return cand
    vid_l = (vehicle_id or "").lower()
    for k in sorted(keys, key=len, reverse=True):
        if re.search(rf"\b{re.escape(k)}\b", m) or vid_l.startswith(f"{k}-"):
            return k
    return {"auto": "byd", "utilitario": "farizon", "moto": "sunra", "triciclo": "trike", "bicicleta": "loop-bikes"}.get(tipo, "byd")


def validate_top_sales_ranking(rows: List[Dict[str, Any]]) -> Tuple[bool, List[str]]:
    """Valida biyección 1..10, unicidad de vehicle_id y monotonicidad de unidades (null-safe, nunca lanza TypeError)."""
    errors: List[str] = []
    ranks = [r["ventas_rank"] if r.get("ventas_rank") is not None else r.get("posicion") for r in rows]
    if any(not isinstance(x, int) or isinstance(x, bool) for x in ranks) or sorted(ranks) != list(range(1, 11)):
        errors.append(f"Los puestos no forman biyección 1..10: {ranks}")
    vids = [r["vehicle_id"] if r.get("vehicle_id") is not None else r.get("id") for r in rows]
    if any(v is None for v in vids) or len(set(vids)) != len(vids):
        errors.append(f"vehicle_id inválidos o duplicados en Top 10: {vids}")
    if not errors:
        ordered = sorted(rows, key=lambda r: r["ventas_rank"] if r.get("ventas_rank") is not None else r["posicion"])
        units = [r.get("unidades_anuales") if r.get("unidades_anuales") is not None else (r.get("unidades_acumuladas") or 0) for r in ordered]
        for i in range(len(units) - 1):
            if units[i] < units[i + 1]:
                errors.append(f"Unidades no monotónicas entre puesto {i+1} ({units[i]}) y {i+2} ({units[i+1]})")
    return not errors, errors


_ACCENT_MAP = str.maketrans("áàäâãéèëêíìïîóòöôõúùüûñ", "aaaaaeeeeiiiiooooouuuun")


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text or "").lower().translate(_ACCENT_MAP)).strip("-")


def generar_slug_vehiculo(marca: str, modelo: str, version: str, tipo: str) -> str:
    sub = {"triciclo": "triciclo-electrico", "moto": "moto-electrica",
           "bicicleta": "bicicleta-electrica", "utilitario": "utilitario-electrico"}.get(tipo, "auto-electrico")
    ver = slugify(version.split("/")[0].split("(")[0])[:20].strip("-") if version else ""
    return slugify(" ".join([marca, modelo, *([ver] if ver else []), sub]))


def generar_nombre_badge(marca: str, modelo: str, version: str, tipo: str) -> str:
    return f"badge-circular-{generar_slug_vehiculo(marca, modelo, version, tipo)}-ev-servicioti-uruguay.webp"


def generar_nombre_pixel_art(marca: str, modelo: str, version: str, tipo: str) -> str:
    return f"pixel-art-16bit-{generar_slug_vehiculo(marca, modelo, version, tipo)}-ev-servicioti-uruguay.webp"


def read_webp_xmp_fast(path: Path) -> bytes:
    """Lee el chunk 'XMP ' haciendo seek sobre píxeles VP8/VP8L (~100x menos I/O y resistente a truncamiento)."""
    try:
        with open(path, "rb") as f:
            hdr = f.read(12)
            if len(hdr) < 12 or hdr[:4] != b"RIFF" or hdr[8:12] != b"WEBP":
                return b""
            while len(ch := f.read(8)) == 8:
                sz = struct.unpack_from("<I", ch, 4)[0]
                if ch[:4] == b"XMP ":
                    payload = f.read(sz)
                    return payload if len(payload) == sz else b""
                f.seek(sz + (sz & 1), 1)
    except OSError:
        return b""
    return b""
