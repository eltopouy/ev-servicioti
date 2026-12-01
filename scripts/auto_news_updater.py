# -*- coding: utf-8 -*-
"""Actualizador Automatizado de Noticias y Crónicas 100% BEV + Blogger — EV Uruguay."""
from __future__ import annotations

import hashlib
import io
import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from bs4 import BeautifulSoup
from PIL import Image
from ev_domain import detect_brands, is_strictly_100_percent_bev, sanitize_text
from media import MetadataImageService
from storage import BASE_DIR, DB_PATH, export_db_to_json, get_connection, init_db, sanitize_database

if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:
        pass

TOKEN_PATH = Path.home() / ".gemini/antigravity/scratch/seo_blogger_automation/token.json"
BLOG_ID = "8220787747664379807"
SCOPES = ["https://www.googleapis.com/auth/blogger"]
AUTOBLOG_FEED_URL = "https://www.autoblog.com.uy/feeds/posts/default?alt=json&max-results=50"
AUTOBLOG_HOME_URL = "https://www.autoblog.com.uy"
_HEADERS = {"User-Agent": "Mozilla/5.0 Chrome/124.0.0.0", "Accept": "application/json,text/html", "Accept-Language": "es-UY,es;q=0.9"}
FALLBACK_GALLERY = [
    "assets/img/dongfeng-nammi-box/01-vista-isometrica-frontal-3-4-dongfeng-nammi-box-430-ev-auto-electrico-ev-servicioti-uruguay.webp",
    "assets/img/byd-dolphin-gs/01-vista-isometrica-frontal-3-4-byd-dolphin-gs-hatchback-auto-electrico-ev-servicioti-uruguay.webp",
    "assets/img/volvo-ex30/01-vista-isometrica-frontal-3-4-volvo-ex30-single-motor-extende-auto-electrico-ev-servicioti-uruguay.webp",
    "assets/img/jac-e-js1/01-vista-isometrica-frontal-3-4-jac-e-js1-city-luxury-ev-auto-electrico-ev-servicioti-uruguay.webp",
]

CRONICAS_EDITORIALES: List[Dict[str, Any]] = [
    {"id": "cronica-byd-liderazgo-2026", "slug": "byd-seagull-surf", "vehicle_id": "byd-seagull-surf",
     "titulo": "BYD consolida su liderazgo en Uruguay: el Seagull encabeza las ventas de vehículos 100% eléctricos", "marcas": "BYD", "fecha": "2026-10-15T12:00:00",
     "resumen": "El mercado uruguayo de vehículos livianos atraviesa una transformación histórica: más del 15% de los empadronamientos totales de cero kilómetros ya corresponden a modelos 100% eléctricos a batería (BEV), liderados contundentemente por la gama Ocean de BYD a través de su representante oficial SADAR S.A.",
     "specs": {"Líder absoluto": "BYD Seagull (EV300, EV400 GS y Surf) con más de 2.060 unidades registradas.", "SUV más vendido": "BYD Yuan Pro EV 380 con 3.362 unidades empadronadas.", "Tecnología de celdas": "Blade LFP (Fosfato de Hierro y Litio) Cell-to-Body.", "Costo de recarga": "Aproximadamente $0,37 UYU/km en Tarifa Inteligente UTE (Valle)."}},
    {"id": "cronica-chevrolet-ultium-uruguay", "slug": "chevrolet-blazer-ev", "vehicle_id": "chevrolet-blazer-ev",
     "titulo": "General Motors desembarca con su arquitectura Ultium: Blazer EV y Equinox EV aceleran la plaza", "marcas": "Chevrolet", "fecha": "2026-10-18T10:00:00",
     "resumen": "General Motors Uruguay ha puesto en marcha su mayor ofensiva tecnológica hasta la fecha: el despliegue comercial de sus SUVs eléctricos de última generación sobre la plataforma modular Ultium, integrando las nuevas Blazer EV y Equinox EV en la red oficial de concesionarios.",
     "specs": {"Capacidad de batería": "Packs de 85 kWh a 102 kWh útiles con química NCMA.", "Potencia máxima": "Hasta 565 CV en modo Wide Open Watts (WOW) e-AWD.", "Autonomía homologada": "Más de 480 km en ciclo mixto uruguayo.", "Carga ultrarrápida": "Soporte DC hasta 190 kW (120 km recuperados en 10 min)."}},
    {"id": "cronica-volvo-ex30-uruguay", "slug": "volvo-ex30", "vehicle_id": "volvo-ex30",
     "titulo": "Volvo EX30: anatomía del SUV compacto de lujo que batió récords de matriculación", "marcas": "Volvo", "fecha": "2026-10-20T14:30:00",
     "resumen": "Importado por Danissa S.A. y comercializado a través de su red oficial en Montevideo y Car One, el Volvo EX30 se ha transformado en el vehículo eléctrico premium más vendido del país, combinando la huella de carbono más reducida en la historia del fabricante sueco con prestaciones de superdeportivo.",
     "specs": {"Extended Range": "272 CV, batería NMC de 69 kWh, 476 km de autonomía homologada URSEA.", "Performance Ultra": "428 CV, tracción integral AWD, 0 a 100 km/h en 3,6 segundos.", "Sustentabilidad": "25% de aluminio reciclado, 17% de acero reciclado y biomateriales."}},
    {"id": "cronica-red-ute-mueve-expansion", "slug": "dongfeng-nammi-box", "vehicle_id": "dongfeng-nammi-box",
     "titulo": "La Red UTE Mueve expande sus cargadores ultrarrápidos de corriente continua a todo el país", "marcas": "UTE Mueve", "fecha": "2026-10-22T09:15:00",
     "resumen": "Con más de 300 puntos de carga operativos a lo largo de las rutas nacionales 1, 2, 3, 5, 8, 9 e Interbalnearia, la empresa estatal UTE consolida una de las redes de carga pública más densas de América Latina por habitante, garantizando un punto de recarga cada menos de 60 kilómetros.",
     "specs": {"Conectores estándar": "GB/T y CCS2 de 50 kW a 120 kW en corriente continua.", "Gestión móvil": "Activación y cobro instantáneo mediante app UTE Mueve y tarjeta RFID.", "Tarifa oficial": "$11,80 UYU por kWh en postes DC de alta velocidad."}},
    {"id": "cronica-micromovilidad-ebikes-motos", "slug": "loop-bikes-slim-pro", "vehicle_id": "loop-bikes-slim-pro",
     "titulo": "Revolución urbana sobre dos ruedas: e-bikes de ingeniería nacional y scooters lideran la movilidad diaria", "marcas": "Loop Bikes, Sunra, Yadea", "fecha": "2026-10-24T16:00:00",
     "resumen": "La Rambla de Montevideo y las principales avenidas del interior han adoptado masivamente las bicicletas asistidas y motocicletas 100% eléctricas. Empresas nacionales como Loop Bikes y VoltBike, junto a referentes globales como Sunra y Yadea, han demostrado que la transición ecológica es accesible y enormemente rentable.",
     "specs": {"Costo de recarga": "Menos de $15 UYU por recarga completa doméstica (40 a 70 km).", "Mantenimiento": "Cero filtros, bujías o aceites; baterías de litio extraíbles Schuko 220V."}},
    {"id": "cronica-beneficios-fiscales-sucive", "slug": "jac-e-js1", "vehicle_id": "jac-e-js1",
     "titulo": "Régimen fiscal y exoneración de patente SUCIVE: el beneficio económico de pasarse a cero emisiones", "marcas": "SUCIVE, DGI, MIEM", "fecha": "2026-10-26T11:00:00",
     "resumen": "Uruguay cuenta con uno de los marcos de incentivos fiscales más favorables de la región para la adquisición y posesión de vehículos 100% eléctricos a batería. Analizamos los beneficios tributarios directos fijados por el Congreso de Intendentes (SUCIVE), la DGI y el Ministerio de Economía y Finanzas (MEF).",
     "specs": {"Patente SUCIVE": "Alícuota reducida del 3% sin IVA (40% menor que combustión al 5%).", "IMESI": "0% para vehículos 100% eléctricos frente a 23%-46% en nafteros.", "COMAP": "Desgravación de IRAE para proyectos de movilidad corporativa."}},
    {"id": "cronica-hongqi-ehs5-uruguay", "slug": "hongqi-ehs5", "vehicle_id": None,
     "titulo": "Lanzamiento oficial en Uruguay: Hongqi EHS5, el SUV 100% eléctrico de lujo con tracción integral y batería de 82 kWh", "marcas": "Hongqi", "fecha": "2026-11-10T11:31:00",
     "resumen": "La prestigiosa firma Hongqi hace su estreno en el mercado uruguayo presentando el EHS5, un SUV premium 100% eléctrico a batería que combina arquitectura de alta tensión, interiores confeccionados en cuero Nappa y una autonomía homologada superior a los 500 kilómetros.",
     "specs": {"Batería y química": "82,5 kWh útiles de iones de litio de alta densidad energética.", "Tracción y potencia": "Doble motor eléctrico e-AWD con 485 CV combinados.", "Tiempo de recarga": "Carga rápida DC 10% a 80% en 28 minutos con conector GB/T y CCS2.", "Respaldo oficial": "Garantía de 8 años en batería y servicio posventa integral en Car One."}},
    {"id": "cronica-tesla-model-3-performance-uruguay", "slug": "tesla-model-3-performance", "vehicle_id": "tesla-model-3-performance",
     "titulo": "Tesla Model 3 Highland Performance en Uruguay: un muscle car de la era 100% eléctrica", "marcas": "Tesla", "fecha": "2026-11-05T15:20:00",
     "resumen": "Ensayamos en ruta y circuito uruguayo la variante más radical del sedán eléctrico más vendido del planeta: el nuevo Tesla Model 3 Performance con amortiguación adaptativa y aceleración de 0 a 100 km/h en apenas 3,1 segundos.",
     "specs": {"Aceleración 0-100": "3,1 segundos con tracción integral Dual Motor de 627 CV.", "Batería": "Packs de 85 kWh con soporte de Supercarga Tesla hasta 250 kW.", "Autonomía WLTP": "528 km en ciclo mixto.", "Precio en plaza": "Desde USD $49.990 homologado ante URSEA."}},
]


def _http_get(url: str, timeout: int = 8) -> str:
    with urllib.request.urlopen(urllib.request.Request(url, headers=_HEADERS), timeout=timeout) as r:
        return r.read().decode("utf-8", errors="ignore")


def fetch_autoblog_bev_news() -> List[Dict[str, Any]]:
    scraped, seen = [], set()
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_feed, f_home = pool.submit(_http_get, AUTOBLOG_FEED_URL), pool.submit(_http_get, AUTOBLOG_HOME_URL)
        try:
            for e in json.loads(f_feed.result()).get("feed", {}).get("entry", []):
                title_raw = e.get("title", {}).get("$t", "")
                cats = [c.get("term", "") for c in e.get("category", [])]
                html_c = e.get("content", {}).get("$t", "")
                link = next((l.get("href", "") for l in e.get("link", []) if l.get("rel") == "alternate"), "")
                snip = BeautifulSoup(html_c, "html.parser").get_text(" ", strip=True)[:450]
                if not is_strictly_100_percent_bev(title_raw, cats, snip, html_c)[0]:
                    continue
                aid = hashlib.md5(link.encode()).hexdigest(); seen.add(aid)
                tc, sc = sanitize_text(title_raw), sanitize_text(snip)
                scraped.append({"id": aid, "titulo": tc, "resumen": sc, "marcas": detect_brands(f"{tc} {sc}"),
                                "fecha_publicacion": e.get("published", {}).get("$t", datetime.now().isoformat()),
                                "imagen_portada": re.sub(r"/s[0-9]+(-c)?/", "/s1600/", e.get("media$thumbnail", {}).get("url", "")),
                                "content_html": sanitize_text(html_c)})
        except Exception as e:
            print(f"[Noticias] Aviso feed: {e}")
        try:
            for post in BeautifulSoup(f_home.result(), "html.parser").find_all("div", class_="post"):
                t_tag = post.find(["h2", "h3"], class_=re.compile(r"post-title|entry-title"))
                if not (a_tag := t_tag.find("a") if t_tag else None):
                    continue
                pid = hashlib.md5(a_tag.get("href", "").encode()).hexdigest()
                if pid in seen:
                    continue
                pt = a_tag.get_text(strip=True)
                s_tag = post.find("div", class_=re.compile(r"post-body|entry-content|snippet"))
                ps = s_tag.get_text(strip=True)[:350] if s_tag else ""
                if not is_strictly_100_percent_bev(pt, (), ps)[0]:
                    continue
                img = post.find("img")
                seen.add(pid)
                scraped.append({"id": pid, "titulo": sanitize_text(pt), "resumen": sanitize_text(ps), "marcas": detect_brands(pt),
                                "fecha_publicacion": datetime.now().isoformat(),
                                "imagen_portada": re.sub(r"/w[0-9]+-h[0-9]+/", "/s1600/", img.get("src", "")) if img else "",
                                "content_html": sanitize_text(ps)})
        except Exception as e:
            print(f"[Noticias] Aviso portada: {e}")
    return scraped


def ensure_local_article_gallery(slug: str, vehicle_id: Optional[str], candidate_images: Optional[List[str]] = None, conn=None) -> List[str]:
    if vehicle_id and conn is not None:
        if (row := conn.execute("SELECT galeria_json FROM vehicles WHERE id=?", (vehicle_id,)).fetchone()) and row["galeria_json"]:
            try:
                if len(g := json.loads(row["galeria_json"])) >= 4:
                    return g[:4]
            except Exception:
                pass
    mdir = BASE_DIR / "assets/img" / slug
    if mdir.exists():
        photos = [p for p in sorted(mdir.glob("*.webp")) if "badge" not in p.name and "pixel-art" not in p.name]
        if len(photos) >= 4:
            return [f"assets/img/{slug}/{p.name}" for p in photos[:4]]
    if candidate_images:
        saved: List[str] = []
        for u in candidate_images[:6]:
            try:
                with urllib.request.urlopen(urllib.request.Request(u, headers=_HEADERS), timeout=8) as r:
                    im = Image.open(io.BytesIO(r.read())).convert("RGB")
                fn = f"0{len(saved)+1}-{slug}-foto-{len(saved)+1}.webp"
                if MetadataImageService.guardar_con_metadatos(im, mdir / fn, f"{slug} - Fotografía {len(saved)+1}", calidad=85):
                    saved.append(f"assets/img/{slug}/{fn}")
                if len(saved) >= 4:
                    return saved
            except Exception:
                pass
    return list(FALLBACK_GALLERY)


def build_editorial_html(summary: str, specs_box: Dict[str, str]) -> str:
    li = "".join(f"<li><strong>{k}:</strong> {v}</li>" for k, v in specs_box.items())
    return (
        f'<div style="font-family:system-ui,-apple-system,sans-serif;color:#1e293b;line-height:1.8;font-size:16px;">'
        f'<p style="font-size:18px;color:#475569;font-weight:500;">{summary}</p>'
        f'<div style="background:#f8fafc;border-left:4px solid #0284c7;padding:18px 24px;margin:24px 0;border-radius:0 8px 8px 0;">'
        f'<h4 style="margin:0 0 8px;color:#0369a1;font-size:17px;">⚡ Ficha Técnica &amp; Cifras Homologadas (Uruguay)</h4>'
        f'<ul style="margin:0;padding-left:20px;color:#334155;">{li}</ul></div>'
        '<p>Los vehículos 100% eléctricos tributan 3% de Patente SUCIVE sobre valor sin IVA (40% menos que combustión), '
        'IMESI 0% y recarga doméstica en horario Valle UTE por debajo de $40 UYU cada 100 km.</p>'
        '<div style="text-align:center;margin:30px 0;"><a href="https://ev.servicioti.com.uy" target="_blank" rel="noopener noreferrer" '
        'style="display:inline-block;background:#0f172a;color:#fff;text-decoration:none;padding:14px 28px;border-radius:6px;font-weight:700;">'
        '⚡ Consultar Catálogo y Simulador TCO en EV Uruguay →</a></div></div>'
    )


def sync_articles_to_blogger(articles: List[Dict[str, Any]], existing_db_urls: Dict[str, str]) -> Dict[str, str]:
    pub = dict(existing_db_urls)
    pending = [a for a in articles if "servicioti.com.uy/" not in (pub.get(a["id"]) or "")]
    if not pending or not TOKEN_PATH.exists():
        return pub
    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        svc = build("blogger", "v3", credentials=Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES))
        by_title, token = {}, None
        for _ in range(10):
            res = svc.posts().list(blogId=BLOG_ID, maxResults=100, pageToken=token, fetchBodies=False, fields="items(id,title,url),nextPageToken").execute()
            for p in res.get("items", []):
                by_title[p["title"].strip().lower()] = p
            if not (token := res.get("nextPageToken")):
                break
        for art in pending:
            body = {"kind": "blogger#post", "title": art["titulo"], "content": art["html"], "labels": ["Movilidad Eléctrica", "Autos Eléctricos Uruguay", "ServicioTI", art.get("marcas", "BEV")]}
            try:
                if matched := by_title.get(art["titulo"].strip().lower()):
                    svc.posts().patch(blogId=BLOG_ID, postId=matched["id"], body=body).execute()
                    pub[art["id"]] = matched["url"]
                else:
                    pub[art["id"]] = svc.posts().insert(blogId=BLOG_ID, body=body, isDraft=False).execute()["url"]
            except Exception as pe:
                print(f"[Blogger] Aviso '{art['titulo'][:35]}': {pe}")
    except Exception as e:
        print(f"[Blogger] Omitido: {e}")
    return pub


def run_auto_news_update(db_path: Path = DB_PATH, offline: bool = False, export: bool = True, sanitize: bool = True, quiet: bool = False) -> Dict[str, Any]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        scraped = [] if offline else fetch_autoblog_bev_news()
        if scraped:
            cur.executemany(
                "INSERT INTO market_news_feed (id,medio,titulo,url,fecha_publicacion,resumen,marcas_mencionadas,imagen_portada,contenido_html) VALUES (?,'Crónica EV Uruguay',?,?,?,?,?,?,?) "
                "ON CONFLICT(url) DO UPDATE SET titulo=excluded.titulo,resumen=excluded.resumen,marcas_mencionadas=excluded.marcas_mencionadas,imagen_portada=COALESCE(excluded.imagen_portada,market_news_feed.imagen_portada),contenido_html=excluded.contenido_html",
                [(it["id"], it["titulo"], f"https://ev.servicioti.com.uy/noticias/{it['id']}", it["fecha_publicacion"], it["resumen"], it["marcas"], it["imagen_portada"], it["content_html"]) for it in scraped],
            )
        existing_urls = dict(cur.execute("SELECT id,url FROM news_articles").fetchall())
        prepared = [{**c, "galeria": (g := ensure_local_article_gallery(c["slug"], c.get("vehicle_id"), conn=conn)), "imagen_portada": g[0], "html": build_editorial_html(c["resumen"], c["specs"])} for c in CRONICAS_EDITORIALES]
        b_urls = existing_urls if offline else sync_articles_to_blogger(prepared, existing_urls)
        rows = [(c["id"], c["titulo"], b_urls.get(c["id"]) or f"https://ev.servicioti.com.uy/noticias/{c['id']}", c["fecha"], c["resumen"], c["marcas"], c["imagen_portada"], json.dumps(c["galeria"], ensure_ascii=False), c["html"]) for c in prepared]
        curr = {tuple(r) for r in cur.execute("SELECT id,titulo,url,resumen,marcas_mencionadas,imagen_portada,galeria_json,contenido_html FROM news_articles")}
        if scraped or curr != {(r[0], r[1], r[2], r[4], r[5], r[6], r[7], r[8]) for r in rows}:
            cur.executemany(
                "INSERT INTO news_articles (id,medio,titulo,url,fecha_publicacion,resumen,marcas_mencionadas,imagen_portada,galeria_json,contenido_html) VALUES (?,'Crónica EV Uruguay',?,?,?,?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET titulo=excluded.titulo,url=excluded.url,resumen=excluded.resumen,marcas_mencionadas=excluded.marcas_mencionadas,imagen_portada=excluded.imagen_portada,galeria_json=excluded.galeria_json,contenido_html=excluded.contenido_html",
                rows,
            )
        total_feed = cur.execute("SELECT COUNT(*) FROM market_news_feed").fetchone()[0]
    if sanitize:
        sanitize_database(db_path=db_path, quiet=quiet)
    if export:
        export_db_to_json(db_path=db_path, quiet=quiet)
    if not quiet:
        print(f"[Noticias] {len(rows)} crónicas | {total_feed} noticias BEV.")
    return {"status": "success", "total_cronicas": len(rows), "total_feed": total_feed}


if __name__ == "__main__":
    run_auto_news_update(offline="--offline" in sys.argv)
