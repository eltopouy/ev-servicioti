# 📦 EV Uruguay: Revista, Catálogo & Radar de Movilidad Eléctrica

> **Proyecto Antigravity / ServicioTI** | Última actualización: 30/11/2026 | Subdominio Oficial: `https://ev.servicioti.com.uy`

---

## 🏷️ Categoría
Plataforma Editorial Web / Directorio Exhaustivo 100% BEV / Inteligencia de Mercado / Verificación Formal (Z3 + Hypothesis)

## 📋 Descripción
Directorio centralizado y radar editorial de más del 98% de la movilidad **100% eléctrica a batería (BEV)** disponible en Uruguay (**96 modelos oficiales**: automóviles, SUVs, utilitarios comerciales, triciclos de carga, motocicletas y bicicletas eléctricas). Conecta fuentes oficiales (URSEA UNIT 1130:2020, SUCIVE, UTE Mueve, ACAU, MIEM/ANCAP), con verificación formal de invariantes (Z3 SMT Solver), pruebas basadas en propiedades (Hypothesis) y auditoría E2E en Chromium (Playwright).

## 🛠️ Arquitectura Consolidada (Refactorizada — -68% LOC, hasta >1000x más rápida)
- **Núcleo de Dominio Unificado (`scripts/ev_domain.py`):** Única fuente de verdad para fórmulas TCO (SUCIVE 3% vs 5% sin IVA, Seguro BSE 15% bonificación verde, Service Oficial proporcional a km), clasificador estricto 100% BEV (excluye MHEV/PHEV/REEV/combustión), sanitizador idempotente URL-first, resolución determinista de marcas, validación biyectiva Top 10 ACAU y escáner binario RIFF WebP para metadatos XMP.
- **Base de Datos (`scripts/db_manager.py`):** SQLite en modo WAL (`data/ev_uruguay.db`) con 10 tablas completas, 6 índices de rendimiento y creación segura no destructiva (`init_db(reset=False)`).
- **Exportación Compacta Dual (`scripts/export_to_json.py`):** Genera `data/ev_data.json`, `data/ev_data.js` (`window.EV_DATA`) y `data/brand_profiles.json` en una sola serialización compacta (~328 KB vs 841 KB previos, -61%), con gating incremental por fingerprint SQLite+WAL (<0.1 ms sin cambios).
- **Pipeline de Inteligencia (`scripts/orchestrator_ev_intelligence.py` & `scripts/run_all_collectors.py`):**
  - Colectores de red en paralelo (`ThreadPoolExecutor`): `auto_news_updater.py` (con paginación Blogger sin duplicados) y `collector_mercadolibre.py` (27 ofertas 100% BEV deduplicadas con filtro anti-anticipos/híbridos).
  - Sincronizaciones diferenciales en batch: `collector_ursea_homologaciones.py`, `monitor_price_drops_and_news.py` (cruce exacto O(1) por `vehicle_id`), `sync_fuel_tariffs.py`, `sync_acau_rankings.py`, `sync_tco_parameters.py` (soporte completo para `auto`, `utilitario`, `moto`, `triciclo`, `bicicleta`), `map_chargers_sync.py` (29 estaciones en **19/19 departamentos**).
  - Sanitización in-process sobre motor C de SQLite (`scripts/sanitize_db.py`) y auditor (`scripts/verify_clean_brands.py`).
- **Motor Visual y Metadatos (`scripts/metadata_image_service.py`, `scripts/gemini_studio_pipeline.py`, `scripts/pixel_art_generator.py`):** Inyección en memoria de XMP UTF-8 + EXIF Unicode oficial de ServicioTI (939/939 archivos WebP verificados al 100% vía `os.scandir` + RIFF parser paralelo).
- **Frontend de Alto Rendimiento (`index.html`):** DOM Node Pooling con buckets pre-indexados por categoría/marca, delegación única de eventos, símbolo SVG compartido (`#ic-ig`), hidratación de marcas O(1), conmutador instantáneo Fotos 4:5 / Pixel Art 16-Bit (>200x más rápido) y Simulador TCO unificado con los 96 modelos (incluyendo los 4 utilitarios Farizon).
- **Verificación Formal & Calidad:**
  - `scripts/verify_invariants_z3.py`: 21 demostraciones formales Z3 SMT (UNSAT) + 9 invariantes de sistema (30/30).
  - `scripts/test_properties.py`: 14 propiedades generativas Hypothesis sobre cada bug histórico y contraejemplo descubierto.
  - `scripts/test_exhaustive_production.py`: 15 pruebas E2E Playwright (desktop + mobile 390×844, 0 imágenes rotas).

## ⏰ Automatizaciones de Windows (Resiliencia `-StartWhenAvailable` / `-WakeToRun`)
- `scripts/tarea_automatizacion_noticias_ev.ps1` → `scripts/auto_news_updater.py` (Tarea `EV_Uruguay_Auto_News_Updater`).
- `scripts/tarea_inteligencia_mercado_ev.ps1` → `scripts/orchestrator_ev_intelligence.py`.
- `scripts/tarea_mensual_rankings.ps1` / `actualizar_ranking_mensual.bat` → `scripts/sync_acau_rankings.py`.
- `scripts/tarea_mensual_combustibles.ps1` → `scripts/sync_fuel_tariffs.py`.
- `scripts/tarea_mensual_tco.ps1` → `scripts/sync_tco_parameters.py`.
- `ejecutar_colectores.bat` → `scripts/run_all_collectors.py`.

---
*ServicioTI · Soluciones Tecnológicas & Movilidad Eléctrica · https://ev.servicioti.com.uy*
