# -*- coding: utf-8 -*-
"""
Actualizador Automatizado de Noticias y Crónicas 100% Eléctricas (BEV) - EV Uruguay.
Invocado por Windows Task Scheduler (EV_Uruguay_Auto_News_Updater) y orchestrator_ev_intelligence.py.
Usa ev_domain para filtrado 100% BEV y sanitización idempotente, MetadataImageService para
garantizar XMP ServicioTI en 100% de las fotos, y paginación completa de Blogger para evitar duplicados.
"""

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

from db_manager import BASE_DIR, DB_PATH, get_connection, init_db
from ev_domain import detect_brands, is_strictly_100_percent_bev, sanitize_text
from metadata_image_service import MetadataImageService
from sanitize_db import sanitize_database

if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:
        pass

TOKEN_PATH = Path.home() / ".gemini" / "antigravity" / "scratch" / "seo_blogger_automation" / "token.json"
BLOG_ID = "8220787747664379807"
SCOPES = ["https://www.googleapis.com/auth/blogger"]
AUTOBLOG_FEED_URL = "https://www.autoblog.com.uy/feeds/posts/default?alt=json&max-results=50"
AUTOBLOG_HOME_URL = "https://www.autoblog.com.uy"

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/html",
    "Accept-Language": "es-UY,es;q=0.9",
}

FALLBACK_GALLERY = [
    "assets/img/dongfeng-nammi-box/01-vista-isometrica-frontal-3-4-dongfeng-nammi-box-430-ev-auto-electrico-ev-servicioti-uruguay.webp",
    "assets/img/byd-dolphin-gs/01-vista-isometrica-frontal-3-4-byd-dolphin-gs-hatchback-auto-electrico-ev-servicioti-uruguay.webp",
    "assets/img/volvo-ex30/01-vista-isometrica-frontal-3-4-volvo-ex30-single-motor-extende-auto-electrico-ev-servicioti-uruguay.webp",
    "assets/img/jac-e-js1/01-vista-isometrica-frontal-3-4-jac-e-js1-city-luxury-ev-auto-electrico-ev-servicioti-uruguay.webp",
]

CRONICAS_EDITORIALES: List[Dict[str, Any]] = [
    {
        "id": "cronica-byd-liderazgo-2026", "slug": "byd-seagull-surf", "vehicle_id": "byd-seagull-surf",
        "titulo": "BYD consolida su liderazgo en Uruguay: el Seagull encabeza las ventas de vehículos 100% eléctricos",
        "marcas": "BYD", "fecha": "2026-10-15T12:00:00",
        "resumen": "El mercado uruguayo de vehículos livianos atraviesa una transformación histórica: más del 15% de los empadronamientos totales de cero kilómetros ya corresponden a modelos 100% eléctricos a batería (BEV), liderados contundentemente por la gama Ocean de BYD a través de su representante oficial SADAR S.A.",
        "specs": {
            "Líder absoluto": "BYD Seagull (EV300, EV400 GS y Surf) con más de 2.060 unidades registradas.",
            "SUV más vendido": "BYD Yuan Pro EV 380 con 3.362 unidades empadronadas.",
            "Tecnología de celdas": "Blade LFP (Fosfato de Hierro y Litio) Cell-to-Body.",
            "Costo de recarga": "Aproximadamente $0,37 UYU/km en Tarifa Inteligente UTE (Valle).",
        },
    },
    {
        "id": "cronica-chevrolet-ultium-uruguay", "slug": "chevrolet-blazer-ev", "vehicle_id": "chevrolet-blazer-ev",
        "titulo": "General Motors desembarca con su arquitectura Ultium: Blazer EV y Equinox EV aceleran la plaza",
        "marcas": "Chevrolet", "fecha": "2026-10-18T10:00:00",
        "resumen": "General Motors Uruguay ha puesto en marcha su mayor ofensiva tecnológica hasta la fecha: el despliegue comercial de sus SUVs eléctricos de última generación sobre la plataforma modular Ultium, integrando las nuevas Blazer EV y Equinox EV en la red oficial de concesionarios.",
        "specs": {
            "Capacidad de batería": "Packs de 85 kWh a 102 kWh útiles con química NCMA.",
            "Potencia máxima": "Hasta 565 CV en modo Wide Open Watts (WOW) e-AWD.",
            "Autonomía homologada": "Más de 480 km en ciclo mixto uruguayo.",
            "Carga ultrarrápida": "Soporte DC hasta 190 kW (120 km recuperados en 10 min).",
        },
    },
    {
        "id": "cronica-volvo-ex30-uruguay", "slug": "volvo-ex30", "vehicle_id": "volvo-ex30",
        "titulo": "Volvo EX30: anatomía del SUV compacto de lujo que batió récords de matriculación",
        "marcas": "Volvo", "fecha": "2026-10-20T14:30:00",
        "resumen": "Importado por Danissa S.A. y comercializado a través de su red oficial en Montevideo y Car One, el Volvo EX30 se ha transformado en el vehículo eléctrico premium más vendido del país, combinando la huella de carbono más reducida en la historia del fabricante sueco con prestaciones de superdeportivo.",
        "specs": {
            "Extended Range": "272 CV, batería NMC de 69 kWh, 476 km de autonomía homologada URSEA.",
            "Performance Ultra": "428 CV, tracción integral AWD, 0 a 100 km/h en 3,6 segundos.",
            "Sustentabilidad": "25% de aluminio reciclado, 17% de acero reciclado y biomateriales.",
        },
    },
    {
        "id": "cronica-red-ute-mueve-expansion", "slug": "dongfeng-nammi-box", "vehicle_id": "dongfeng-nammi-box",
        "titulo": "La Red UTE Mueve expande sus cargadores ultrarrápidos de corriente continua a todo el país",
        "marcas": "UTE Mueve", "fecha": "2026-10-22T09:15:00",
        "resumen": "Con más de 300 puntos de carga operativos a lo largo de las rutas nacionales 1, 2, 3, 5, 8, 9 e Interbalnearia, la empresa estatal UTE consolida una de las redes de carga pública más densas de América Latina por habitante, garantizando un punto de recarga cada menos de 60 kilómetros.",
        "specs": {
            "Conectores estándar": "GB/T y CCS2 de 50 kW a 120 kW en corriente continua.",
            "Gestión móvil": "Activación y cobro instantáneo mediante app UTE Mueve y tarjeta RFID.",
            "Tarifa oficial": "$11,80 UYU por kWh en postes DC de alta velocidad.",
        },
    },
    {
        "id": "cronica-micromovilidad-ebikes-motos", "slug": "loop-bikes-slim-pro", "vehicle_id": "loop-bikes-slim-pro",
        "titulo": "Revolución urbana sobre dos ruedas: e-bikes de ingeniería nacional y scooters lideran la movilidad diaria",
        "marcas": "Loop Bikes, Sunra, Yadea", "fecha": "2026-10-24T16:00:00",
        "resumen": "La Rambla de Montevideo y las principales avenidas del interior han adoptado masivamente las bicicletas asistidas y motocicletas 100% eléctricas. Empresas nacionales como Loop Bikes y VoltBike, junto a referentes globales como Sunra y Yadea, han demostrado que la transición ecológica es accesible y enormemente rentable.",
        "specs": {
            "Costo de recarga": "Menos de $15 UYU por recarga completa doméstica (40 a 70 km).",
            "Mantenimiento": "Cero filtros, bujías o aceites; baterías de litio extraíbles Schuko 220V.",
        },
    },
    {
        "id": "cronica-beneficios-fiscales-sucive", "slug": "jac-e-js1", "vehicle_id": "jac-e-js1",
        "titulo": "Régimen fiscal y exoneración de patente SUCIVE: el beneficio económico de pasarse a cero emisiones",
        "marcas": "SUCIVE, DGI, MIEM", "fecha": "2026-10-26T11:00:00",
        "resumen": "Uruguay cuenta con uno de los marcos de incentivos fiscales más favorables de la región para la adquisición y posesión de vehículos 100% eléctricos a batería. Analizamos los beneficios tributarios directos fijados por el Congreso de Intendentes (SUCIVE), la DGI y el Ministerio de Economía y Finanzas (MEF).",
        "specs": {
            "Patente SUCIVE": "Alícuota reducida del 3% sin IVA (40% menor que combustión al 5%).",
            "IMESI": "0% para vehículos 100% eléctricos frente a 23%-46% en nafteros.",
            "COMAP": "Desgravación de IRAE para proyectos de movilidad corporativa.",
        },
    },
    {
        "id": "cronica-hongqi-ehs5-uruguay", "slug": "hongqi-ehs5", "vehicle_id": None,
        "titulo": "Lanzamiento oficial en Uruguay: Hongqi EHS5, el SUV 100% eléctrico de lujo con tracción integral y batería de 82 kWh",
        "marcas": "Hongqi", "fecha": "2026-11-10T11:31:00",
        "resumen": "La prestigiosa firma Hongqi hace su estreno en el mercado uruguayo presentando el EHS5, un SUV premium 100% eléctrico a batería que combina arquitectura de alta tensión, interiores confeccionados en cuero Nappa y una autonomía homologada superior a los 500 kilómetros.",
        "specs": {
            "Batería y química": "82,5 kWh útiles de iones de litio de alta densidad energética.",
            "Tracción y potencia": "Doble motor eléctrico e-AWD con 485 CV combinados.",
            "Tiempo de recarga": "Carga rápida DC 10% a 80% en 28 minutos con conector GB/T y CCS2.",
            "Respaldo oficial": "Garantía de 8 años en batería y servicio posventa integral en Car One.",
        },
    },
    {
        "id": "cronica-tesla-model-3-performance-uruguay", "slug": "tesla-model-3-performance", "vehicle_id": "tesla-model-3-performance",
        "titulo": "Tesla Model 3 Highland Performance en Uruguay: un muscle car de la era 100% eléctrica",
        "marcas": "Tesla", "fecha": "2026-11-05T15:20:00",
        "resumen": "Ensayamos en ruta y circuito uruguayo la variante más radical del sedán eléctrico más vendido del planeta: el nuevo Tesla Model 3 Performance con amortiguación adaptativa y aceleración de 0 a 100 km/h en apenas 3,1 segundos.",
        "specs": {
            "Aceleración 0-100": "3,1 segundos con tracción integral Dual Motor de 627 CV.",
            "Batería": "Packs de 85 kWh con soporte de Supercarga Tesla hasta 250 kW.",
            "Autonomía WLTP": "528 km en ciclo mixto.",
            "Precio en plaza": "Desde USD $49.990 homologado ante URSEA.",
        },
    },
]


def _http_get_text(url: str, timeout: int = 8) -> str:
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def fetch_autoblog_bev_news() -> List[Dict[str, Any]]:
    scraped: List[Dict[str, Any]] = []
    seen_ids = set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_feed = pool.submit(_http_get_text, AUTOBLOG_FEED_URL, 8)
        f_home = pool.submit(_http_get_text, AUTOBLOG_HOME_URL, 8)

        # 1. Feed JSON
        try:
            data = json.loads(f_feed.result())
            for e in data.get("feed", {}).get("entry", []):
                title_raw = e.get("title", {}).get("$t", "")
                categories = [c.get("term", "") for c in e.get("category", [])]
                content_html = e.get("content", {}).get("$t", "")
                published = e.get("published", {}).get("$t", datetime.now().isoformat())
                link = next((l.get("href", "") for l in e.get("link", []) if l.get("rel") == "alternate"), "")
                thumb = re.sub(r"/s[0-9]+(-c)?/", "/s1600/", e.get("media$thumbnail", {}).get("url", ""))
                soup = BeautifulSoup(content_html, "html.parser")
                snippet = soup.get_text(separator=" ", strip=True)[:450]

                ok, _ = is_strictly_100_percent_bev(title_raw, categories, snippet, content_html)
                if not ok:
                    continue
                aid = hashlib.md5(link.encode("utf-8")).hexdigest()
                seen_ids.add(aid)
                title_clean = sanitize_text(title_raw)
                snippet_clean = sanitize_text(snippet)
                scraped.append({
                    "id": aid, "titulo": title_clean, "resumen": snippet_clean,
                    "marcas": detect_brands(f"{title_clean} {snippet_clean}"),
                    "fecha_publicacion": published, "imagen_portada": thumb,
                    "content_html": sanitize_text(content_html),
                })
        except Exception as e:
            print(f"[Noticias] Aviso feed JSON: {e}")

        # 2. Portada HTML
        try:
            soup_home = BeautifulSoup(f_home.result(), "html.parser")
            for post in soup_home.find_all("div", class_="post"):
                t_tag = post.find(["h2", "h3"], class_=re.compile(r"post-title|entry-title"))
                a_tag = t_tag.find("a") if t_tag else None
                if not a_tag:
                    continue
                p_title = a_tag.get_text(strip=True)
                p_link = a_tag.get("href", "")
                p_id = hashlib.md5(p_link.encode("utf-8")).hexdigest()
                if p_id in seen_ids:
                    continue
                s_tag = post.find("div", class_=re.compile(r"post-body|entry-content|snippet"))
                p_snippet = s_tag.get_text(strip=True)[:350] if s_tag else ""
                ok, _ = is_strictly_100_percent_bev(p_title, (), p_snippet)
                if not ok:
                    continue
                img_tag = post.find("img")
                p_img = re.sub(r"/w[0-9]+-h[0-9]+/", "/s1600/", img_tag.get("src", "")) if img_tag else ""
                seen_ids.add(p_id)
                scraped.append({
                    "id": p_id, "titulo": sanitize_text(p_title), "resumen": sanitize_text(p_snippet),
                    "marcas": detect_brands(p_title), "fecha_publicacion": datetime.now().isoformat(),
                    "imagen_portada": p_img, "content_html": sanitize_text(p_snippet),
                })
        except Exception as e:
            print(f"[Noticias] Aviso portada web: {e}")

    return scraped


def ensure_local_article_gallery(
    slug: str,
    vehicle_id: Optional[str],
    candidate_images: Optional[List[str]] = None,
    conn=None,
) -> List[str]:
    if vehicle_id and conn is not None:
        row = conn.execute("SELECT galeria_json FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
        if row and row["galeria_json"]:
            try:
                g = json.loads(row["galeria_json"])
                if len(g) >= 4:
                    return g[:4]
            except Exception:
                pass

    model_dir = BASE_DIR / "assets" / "img" / slug
    if model_dir.exists():
        photos = [p for p in sorted(model_dir.glob("*.webp")) if "badge" not in p.name and "pixel-art" not in p.name]
        if len(photos) >= 4:
            return [f"assets/img/{slug}/{p.name}" for p in photos[:4]]

    if candidate_images:
        saved: List[str] = []
        for u in candidate_images[:6]:
            try:
                req = urllib.request.Request(u, headers=_HEADERS)
                with urllib.request.urlopen(req, timeout=8) as resp:
                    im = Image.open(io.BytesIO(resp.read())).convert("RGB")
                fname = f"0{len(saved) + 1}-{slug}-foto-{len(saved) + 1}.webp"
                if MetadataImageService.guardar_con_metadatos(
                    im, model_dir / fname, titulo=f"{slug} - Fotografía {len(saved) + 1}", calidad=85
                ):
                    saved.append(f"assets/img/{slug}/{fname}")
                if len(saved) >= 4:
                    return saved
            except Exception:
                pass

    return list(FALLBACK_GALLERY)


def build_editorial_html(title: str, summary: str, specs_box: Dict[str, str]) -> str:
    specs_li = "".join(f"<li><strong>{k}:</strong> {v}</li>\n" for k, v in specs_box.items())
    return (
        "<div style=\"font-family:system-ui,-apple-system,sans-serif;color:#1e293b;line-height:1.8;font-size:16px;\">"
        f"<p style=\"font-size:18px;color:#475569;font-weight:500;\">{summary}</p>"
        "<div style=\"background:#f8fafc;border-left:4px solid #0284c7;padding:18px 24px;margin:24px 0;border-radius:0 8px 8px 0;\">"
        "<h4 style=\"margin:0 0 8px;color:#0369a1;font-size:17px;\">⚡ Ficha Técnica &amp; Cifras Homologadas (Uruguay)</h4>"
        f"<ul style=\"margin:0;padding-left:20px;color:#334155;\">{specs_li}</ul></div>"
        "<p>Los vehículos 100% eléctricos tributan 3% de Patente SUCIVE sobre valor sin IVA (40% menos que combustión), "
        "IMESI 0% y recarga doméstica en horario Valle UTE por debajo de $40 UYU cada 100 km.</p>"
        "<div style=\"text-align:center;margin:30px 0;\">"
        "<a href=\"https://ev.servicioti.com.uy\" target=\"_blank\" rel=\"noopener noreferrer\" "
        "style=\"display:inline-block;background:#0f172a;color:#fff;text-decoration:none;padding:14px 28px;border-radius:6px;font-weight:700;\">"
        "⚡ Consultar Catálogo y Simulador TCO en EV Uruguay →</a></div></div>"
    )


def sync_articles_to_blogger(articles: List[Dict[str, Any]], existing_db_urls: Dict[str, str]) -> Dict[str, str]:
    """Sincroniza crónicas con Blogger paginando resultados existentes para nunca duplicar entradas."""
    published_map = dict(existing_db_urls)
    if not TOKEN_PATH.exists():
        return published_map

    # Solo consultar Blogger si alguna crónica aún no tiene URL oficial de servicioti.com.uy
    pending = [a for a in articles if "servicioti.com.uy/" not in (published_map.get(a["id"]) or "")]
    if not pending:
        return published_map

    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)
        service = build("blogger", "v3", credentials=creds)

        # Paginar hasta cubrir todas las entradas existentes (evita duplicados _0393106121.html)
        title_to_post: Dict[str, Dict[str, Any]] = {}
        page_token = None
        for _ in range(10):
            res = service.posts().list(
                blogId=BLOG_ID, maxResults=100, pageToken=page_token,
                fetchBodies=False, fields="items(id,title,url),nextPageToken",
            ).execute()
            for p in res.get("items", []):
                title_to_post[p["title"].strip().lower()] = p
            page_token = res.get("nextPageToken")
            if not page_token:
                break

        for art in pending:
            matched = title_to_post.get(art["titulo"].strip().lower())
            body = {
                "kind": "blogger#post",
                "title": art["titulo"],
                "content": art["html"],
                "labels": ["Movilidad Eléctrica", "Autos Eléctricos Uruguay", "ServicioTI", art.get("marcas", "BEV")],
            }
            try:
                if matched:
                    service.posts().patch(blogId=BLOG_ID, postId=matched["id"], body=body).execute()
                    published_map[art["id"]] = matched["url"]
                else:
                    new_p = service.posts().insert(blogId=BLOG_ID, body=body, isDraft=False).execute()
                    published_map[art["id"]] = new_p["url"]
            except Exception as pe:
                print(f"[Blogger] Aviso en '{art['titulo'][:35]}': {pe}")
    except Exception as e:
        print(f"[Blogger] Conexión omitida: {e}")

    return published_map


def run_auto_news_update(
    db_path: Path = DB_PATH,
    offline: bool = False,
    export: bool = True,
    sanitize: bool = True,
    quiet: bool = False,
) -> Dict[str, Any]:
    init_db(db_path)
    conn = get_connection(db_path)
    cur = conn.cursor()

    scraped_news = [] if offline else fetch_autoblog_bev_news()
    if scraped_news:
        cur.executemany(
            """
            INSERT INTO market_news_feed (id, medio, titulo, url, fecha_publicacion, resumen, marcas_mencionadas, imagen_portada, contenido_html)
            VALUES (?, 'Crónica EV Uruguay', ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET
                titulo=excluded.titulo, resumen=excluded.resumen,
                marcas_mencionadas=excluded.marcas_mencionadas,
                imagen_portada=COALESCE(excluded.imagen_portada, market_news_feed.imagen_portada),
                contenido_html=excluded.contenido_html
            """,
            [
                (
                    it["id"], it["titulo"], f"https://ev.servicioti.com.uy/noticias/{it['id']}",
                    it["fecha_publicacion"], it["resumen"], it["marcas"], it["imagen_portada"], it["content_html"],
                )
                for it in scraped_news
            ],
        )

    existing_urls = dict(cur.execute("SELECT id, url FROM news_articles").fetchall())
    prepared = []
    for c in CRONICAS_EDITORIALES:
        item = dict(c)
        gal = ensure_local_article_gallery(c["slug"], c.get("vehicle_id"), None, conn=conn)
        item["galeria"] = gal
        item["imagen_portada"] = gal[0]
        item["html"] = build_editorial_html(c["titulo"], c["resumen"], c["specs"])
        prepared.append(item)

    blogger_urls = existing_urls if offline else sync_articles_to_blogger(prepared, existing_urls)

    news_rows = [
        (
            c["id"], c["titulo"],
            blogger_urls.get(c["id"]) or f"https://ev.servicioti.com.uy/noticias/{c['id']}",
            c["fecha"], c["resumen"], c["marcas"], c["imagen_portada"],
            json.dumps(c["galeria"], ensure_ascii=False), c["html"],
        )
        for c in prepared
    ]
    existing_news = {
        tuple(r)
        for r in cur.execute(
            "SELECT id, titulo, url, resumen, marcas_mencionadas, "
            "imagen_portada, galeria_json, contenido_html FROM news_articles"
        )
    }
    expected_cmp = {(r[0], r[1], r[2], r[4], r[5], r[6], r[7], r[8]) for r in news_rows}
    if scraped_news or existing_news != expected_cmp:
        cur.executemany(
            """
            INSERT INTO news_articles (id, medio, titulo, url, fecha_publicacion, resumen, marcas_mencionadas, imagen_portada, galeria_json, contenido_html)
            VALUES (?, 'Crónica EV Uruguay', ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                titulo=excluded.titulo, url=excluded.url, resumen=excluded.resumen,
                marcas_mencionadas=excluded.marcas_mencionadas, imagen_portada=excluded.imagen_portada,
                galeria_json=excluded.galeria_json, contenido_html=excluded.contenido_html
            """,
            news_rows,
        )
        conn.commit()
    total_cronicas = len(news_rows)
    total_feed = cur.execute("SELECT COUNT(*) FROM market_news_feed").fetchone()[0]
    conn.close()

    if sanitize:
        sanitize_database(db_path=db_path, quiet=quiet)
    if export:
        from export_to_json import export_db_to_json
        export_db_to_json(db_path=db_path, quiet=quiet)

    if not quiet:
        print(f"[Noticias] {total_cronicas} crónicas editoriales | {total_feed} noticias BEV sincronizadas.")
    return {"status": "success", "total_cronicas": total_cronicas, "total_feed": total_feed}


if __name__ == "__main__":
    run_auto_news_update(offline="--offline" in sys.argv)
