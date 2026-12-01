# -*- coding: utf-8 -*-
"""Suite Exhaustiva E2E (Playwright Chromium Desktop + Mobile 390x844) — EV Uruguay (15 tests)."""
from __future__ import annotations

import sys
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright

from ev_domain import read_webp_xmp_fast
from storage import BASE_DIR, DB_PATH, audit_competitor_mentions, get_connection

if sys.platform.startswith("win"):
    sys.stdout.reconfigure(encoding="utf-8")

FILE_URL = (BASE_DIR / "index.html").as_uri()


def run_exhaustive_tests() -> None:
    print(f"🚀 SUITE E2E EV URUGUAY ({FILE_URL})\n")

    # Test 0: DB SQLite + Farizon + Marcas + 0 competidores
    with get_connection(DB_PATH) as conn:
        n_veh = conn.execute("SELECT COUNT(*) FROM vehicles").fetchone()[0]
        n_far = conn.execute("SELECT COUNT(*) FROM vehicles WHERE marca='Farizon'").fetchone()[0]
        n_br = conn.execute("SELECT COUNT(*) FROM brand_profiles").fetchone()[0]
    assert n_veh >= 96 and n_far == 4 and n_br >= 36
    assert audit_competitor_mentions(DB_PATH) == []
    print(f"✔ [0/15] DB SQLite: {n_veh} vehículos (4 Farizon), {n_br} marcas, 0 competidores")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(FILE_URL, wait_until="domcontentloaded")
        page.wait_for_selector("#top-sales-cards > div", timeout=15000)
        page.wait_for_selector("#catalog-grid > div", timeout=15000)

        # Test 1: Showcase Top Ventas ACAU
        top_cards = page.locator("#top-sales-cards > div")
        assert top_cards.count() >= 8 and "Yuan Pro" in top_cards.first.locator("h4").inner_text()
        assert "MÁS VENDIDO EN URUGUAY" in page.locator("#catalog-grid > div").first.locator(".bg-gradient-to-r").inner_text()
        print(f"✔ [1/15] Top Sales Showcase ({top_cards.count()} líderes, #1 Yuan Pro)")

        # Test 2: Filtros por categoría
        for cat, check in [("top_ventas", lambda n: n >= 10), ("triciclo", lambda n: n == 4),
                           ("moto", lambda n: n >= 6), ("bicicleta", lambda n: n >= 10), ("todos", lambda n: n >= 96)]:
            page.locator(f"button[data-cat='{cat}']").click()
            assert check(page.locator("#catalog-grid > div").count()), f"Fallo filtro {cat}"
        print("✔ [2/15] Filtros de categoría (top_ventas, triciclo, moto, bicicleta, todos)")

        # Test 3: Búsqueda dinámica
        inp = page.locator("#catalog-search")
        for q, check in [("Farizon", lambda n: n == 4), ("VoltBike", lambda n: n >= 3),
                         ("Himo Z20", lambda n: n == 1), ("Chevrolet", lambda n: n >= 4), ("Seagull Surf", lambda n: n == 1)]:
            inp.fill(q)
            assert check(page.locator("#catalog-grid > div").count()), f"Fallo búsqueda {q}"
        assert "Seagull" in page.locator("#catalog-grid > div").first.locator("h3").inner_text()
        inp.fill("")
        assert page.locator("#catalog-grid > div").count() >= 96
        print("✔ [3/15] Búsqueda dinámica (Farizon, VoltBike, Himo Z20, Chevrolet, Seagull Surf)")

        # Test 4: Modo de vista Fotos 4:5 vs Pixel Art 16-Bit
        page.locator("#view-mode-pixel").click()
        img1 = page.locator("#catalog-grid img").first
        assert "pixel-art-16bit" in img1.get_attribute("src") and "image-pixelated" in img1.get_attribute("class")
        page.locator("#view-mode-photo").click()
        assert "01-vista-isometrica-frontal-3-4" in page.locator("#catalog-grid img").first.get_attribute("src")
        print("✔ [4/15] Conmutador Fotos Estudio 4:5 / Pixel Art 16-Bit")

        # Test 5: Modal nativo <dialog>, 6 vistas + Pixel Art, TCO, Farizon y cierre Escape
        page.locator("#catalog-grid > div").first.click()
        modal = page.locator("#vehicle-modal")
        assert modal.is_visible() and "badge-circular" in page.locator("#modal-circular-badge").get_attribute("src")
        assert "01 • Vista Isométrica" in page.locator("#modal-view-title").inner_text()
        assert "Foto 1 de 6" in page.locator("#modal-view-counter").inner_text()
        thumbs = page.locator("#modal-thumbs > button")
        assert thumbs.count() == 7
        thumbs.nth(1).click()
        assert "02 • Vista Trasera" in page.locator("#modal-view-title").inner_text() and "02-vista-trasera" in page.locator("#modal-main-img").get_attribute("src")
        thumbs.nth(6).click()
        assert "Pixel Art 16-Bit" in page.locator("#modal-view-title").inner_text() and "image-pixelated" in page.locator("#modal-main-img").get_attribute("class")
        assert "km" in page.locator("#spec-range").inner_text() and "kWh" in page.locator("#spec-battery").inner_text()
        assert all("$" in page.locator(i).inner_text() for i in ("#modal-patente-val", "#modal-seguro-val", "#modal-service-val"))
        link = page.locator("#modal-official-link")
        assert link.get_attribute("target") == "_blank" and "noopener" in link.get_attribute("rel") and "noreferrer" in link.get_attribute("rel")
        page.evaluate("openVehicleModal('farizon-v6e')")
        assert "Santa Rosa" in page.locator("#modal-importer-name").inner_text()
        assert page.locator("#modal-brand-actions a[href*='instagram.com/farizonuruguay']").count() > 0
        assert "farizon-logo" in (page.locator("#modal-brand-logo").get_attribute("src") or "")
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        assert not modal.is_visible()
        print("✔ [5/15] Modal nativo <dialog>, 6 vistas + Pixel Art, TCO, Farizon y Escape")

        # Test 6: Mapa interactivo UTE Mueve (lazy Leaflet + SRI)
        page.locator("#cargadores").scroll_into_view_if_needed()
        page.wait_for_selector("#map.leaflet-container .leaflet-marker-icon", timeout=15000)
        markers_count = page.locator(".leaflet-marker-icon").count()
        assert markers_count >= 20
        page.evaluate("() => document.querySelector('.leaflet-marker-icon')?.click()")
        page.wait_for_selector(".leaflet-popup-content", timeout=5000)
        assert "Red: UTE Mueve" in page.locator(".leaflet-popup-content").inner_text()
        print(f"✔ [6/15] Mapa Leaflet UTE Mueve ({markers_count} cargadores, popup OK)")

        # Test 7: Calculadora multifactor + TCO 96 modelos
        assert page.locator("#slider-km").input_value() == "1200" and "1.200 km" in page.locator("#slider-val").inner_text()
        assert "$8.683" in page.locator("#calc-nafta").inner_text() and "$440" in page.locator("#calc-ute").inner_text() and "$8.243" in page.locator("#calc-saving").inner_text()
        page.locator("#btn-fuel-gasoil_50s").click()
        assert "$4.898" in page.locator("#calc-nafta").inner_text() and "$4.458" in page.locator("#calc-saving").inner_text()
        page.locator("#calc-ute-tariff").select_option("ute_doble_fuera_punta")
        assert "$831" in page.locator("#calc-ute").inner_text()
        page.locator("#btn-fuel-nafta_super_95").click(); page.locator("#calc-ute-tariff").select_option("ute_valle_trt")
        page.locator("button:has-text('2.000 km')").click()
        assert page.locator("#slider-val").inner_text() == "2.000 km"
        page.locator("button:has-text('1.200 km')").click()
        assert page.locator("#calc-vehicle-select option").count() >= 80
        page.evaluate("setCalcVehicle('byd-yuan-pro')")
        assert "yuan pro" in page.locator("#tco-ev-title").inner_text().lower()
        assert all("$" in page.locator(i).inner_text() for i in ("#tco-ev-monthly", "#tco-ice-monthly", "#tco-annual-saving-hero"))
        print("✔ [7/15] Calculadora multifactor y Simulador TCO (96 vehículos)")

        # Test 8 & 9: Radar de plaza y Crónicas editoriales
        assert page.locator("#market-grid > div").count() >= 15
        page.locator("#market-search").fill("Montevideo")
        assert page.locator("#market-grid > div").count() > 0
        cronicas = page.locator("#cronicas-grid article")
        assert cronicas.count() >= 6
        for i in range(cronicas.count()):
            art = cronicas.nth(i)
            assert art.locator("img").count() >= 4 and art.locator("a:has-text('Leer crónica completa')").count() > 0
        assert "text-white" in (page.locator("#top-sales-showcase h3").get_attribute("class") or "")
        assert page.locator("footer:has-text('ServicioTI')").count() == 1
        print(f"✔ [8-9/15] Radar de plaza + {cronicas.count()} crónicas editoriales")

        # Test 10: Cero imágenes rotas con scroll completo (incluyendo tarjetas cv-auto)
        page.evaluate("""async () => {
          for (let y = 0; y <= document.body.scrollHeight; y += 600) { window.scrollTo(0, y); await new Promise(r => setTimeout(r, 25)); }
          const imgs = [...document.querySelectorAll('img')];
          imgs.forEach(i => { i.loading = 'eager'; });
          await Promise.all(imgs.map(i => i.complete ? null : new Promise(r => { i.onload = i.onerror = r; setTimeout(r, 3000); })));
        }""")
        broken = page.evaluate("() => [...document.querySelectorAll('img')].filter(i => !i.complete || i.naturalWidth === 0).map(i => i.src)")
        assert not broken, f"Imágenes rotas: {broken[:5]}"
        print(f"✔ [10/15] Cero imágenes rotas ({page.locator('img').count()} auditadas)")

        # Test 11: Mobile 390x844
        mp = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
        mp.goto(FILE_URL, wait_until="domcontentloaded")
        mp.wait_for_selector("#catalog-grid > div", timeout=15000)
        assert mp.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1")
        mp.locator("#catalog-grid > div").first.click()
        assert mp.locator("#vehicle-modal").is_visible() and mp.locator("#modal-main-img").is_visible()
        print("✔ [11/15] Mobile-First 390x844 (0 scroll horizontal + modal OK)")

        # Test 12 & 14: Metadatos XMP en disco + BYD T3 furgón auténtico
        sample_img = BASE_DIR / "assets/img/byd-yuan-pro/01-vista-isometrica-frontal-3-4-byd-yuan-pro-ev-380-suv-auto-electrico-ev-servicioti-uruguay.webp"
        with Image.open(sample_img) as im:
            assert im.format == "WEBP"
        xmp = read_webp_xmp_fast(sample_img).decode("utf-8", errors="ignore")
        assert ("Andrés Franchi Ugartemendía" in xmp or "Andres Franchi Ugartemendia" in xmp) and "ev.servicioti.com.uy" in xmp and "ServicioTI" in xmp
        t3_files = sorted((BASE_DIR / "assets/img/byd-t3").glob("*.webp"))
        assert len(t3_files) >= 8
        t3_hero = next(f for f in t3_files if f.name.startswith("01-"))
        with Image.open(t3_hero) as im:
            assert im.size == (1200, 900)
        t3_xmp = read_webp_xmp_fast(t3_hero).decode("utf-8", errors="ignore").lower()
        assert "byd t3" in t3_xmp and "furg" in t3_xmp
        print("✔ [12 & 14/15] XMP ServicioTI en disco y BYD T3 furgón 1200x900 verificados")

        # Test 13 & 15: Barra de marcas (Tesla = 6) + Arquitectura profunda de baterías
        pb = browser.new_page()
        pb.goto(FILE_URL, wait_until="domcontentloaded")
        pb.wait_for_selector("#brand-pills-bar .brand-pill", timeout=15000)
        assert pb.locator("#brand-pills-bar .brand-pill").count() >= 20
        pb.locator("#brand-pills-bar button[data-brand='Tesla']").click()
        assert pb.locator("#catalog-grid > div").count() == 6 and "Tesla" in pb.locator("#active-brand-label").inner_text()
        pb.locator("#brand-filter-reset-container button").click()
        assert pb.locator("#catalog-grid > div").count() >= 96
        pb.evaluate("openVehicleModal('tesla-model-3-rwd')")
        assert "32.990" in pb.locator("#modal-price").inner_text() and "LFP" in pb.locator("#spec-bat-tipo").inner_text()
        assert "CATL" in pb.locator("#spec-bat-fabricante").inner_text() and "tesla-logo" in (pb.locator("#modal-brand-logo").get_attribute("src") or "")
        pb.evaluate("openVehicleModal('byd-seagull-surf')")
        assert "LFP" in pb.locator("#spec-bat-tipo").inner_text() and ("FinDreams" in pb.locator("#spec-bat-fabricante").inner_text() or "Blade" in pb.locator("#spec-bat-fabricante").inner_text())
        print("✔ [13 & 15/15] Selector marcas (Tesla=6) y arquitectura profunda de baterías")

        browser.close()
    print("\n🎉 ¡TODOS LOS 15 TESTS DE PRODUCCIÓN PASARON AL 100%!")


if __name__ == "__main__":
    run_exhaustive_tests()
