# 📦 EV Uruguay: Revista, Catálogo & Radar de Movilidad Eléctrica

> **Proyecto Antigravity / ServicioTI** | Última actualización: 01/12/2026 | Subdominio Oficial: `https://ev.servicioti.com.uy`

---

## 🏷️ Categoría
Plataforma Editorial Web / Directorio Exhaustivo 100% BEV / Inteligencia de Mercado / Verificación Formal (Z3 + Hypothesis)

## 📋 Descripción
Directorio centralizado y radar editorial de más del 98% de la movilidad **100% eléctrica a batería (BEV)** disponible en Uruguay (**96 modelos oficiales**: automóviles, SUVs, utilitarios comerciales, triciclos de carga, motocicletas y bicicletas eléctricas). Conecta fuentes oficiales (URSEA UNIT 1130:2020, SUCIVE, UTE Mueve, ACAU, MIEM/ANCAP), con verificación formal de invariantes y contraejemplos (Z3 SMT Solver), pruebas basadas en propiedades (Hypothesis) y auditoría E2E en Chromium (Playwright).

## 🛠️ Arquitectura Consolidada (-50.2% LOC: 6.187 → 3.084 líneas, 21 módulos consolidados en 5)
- **Núcleo de Dominio (`scripts/ev_domain.py`):** Única fuente de verdad para fórmulas TCO con redondeo `round_half_up` idéntico a JS `Math.round()` (elimina divergencia con banker's rounding en casos reales como `omoda-e5` a 750 km), filtro estricto 100% BEV, sanitizador idempotente URL-first con límites de palabra `\bel\s+pais\b` (preserva `"el país"` y `"el paisaje"`), validación null-safe de ranking ACAU 1..10 y escáner binario RIFF `seek()` para XMP WebP (~100× menos I/O y resistente a chunks truncados).
- **Almacenamiento, Sanitización & Exportación (`scripts/storage.py`):** SQLite WAL (`data/ev_uruguay.db`, 10 tablas, 6 índices), auditoría/sanitización in-process sobre motor C de SQLite con fingerprinting, y exportación compacta dual (`data/ev_data.json`, `data/ev_data.js`, `data/brand_profiles.json`, 328 KB).
- **Pipeline Unificado (`scripts/pipeline.py` & `scripts/auto_news_updater.py`):** CLI única (`all`, `rankings`, `tariffs`, `tco`, `chargers`, `ursea`, `mlu`, `audit`, `sanitize`, `export`) con selección de ofertas de plaza invariante a permutaciones, 29 estaciones UTE Mueve en **19/19 departamentos**, 11 homologaciones URSEA, 10 líderes ACAU, 36 talleres oficiales de marca y sincronización Blogger paginada.
- **Motor Visual & Metadatos (`scripts/media.py`):** Inyección XMP UTF-8 + EXIF Unicode ServicioTI en memoria, auditoría RIFF paralela (939/939 `.webp` al 100%), compositor editorial de estudio, badges circulares y Pixel Art 16-Bit.
- **Frontend Modern Web Guidance (`index.html` + `assets/css/app.css`):**
  - CSS Tailwind v3.4.17 compilado estáticamente (30.8 KB en disco, elimina compilador JIT CDN de ~400 KB), Google Fonts no bloqueante (`preload`) y Leaflet 1.9.4 diferido con `IntersectionObserver` + SRI `sha384-` + `crossorigin="anonymous"` + `referrerpolicy="no-referrer"`.
  - Modal nativo `<dialog id="vehicle-modal" closedby="any">` en Top Layer con `overscroll-behavior: contain`, animaciones `@starting-style` + `transition-behavior: allow-discrete` respetando `prefers-reduced-motion`, fallback Safari/Firefox y `content-visibility: auto` (`.cv-auto`) en tarjetas fuera de pantalla.
  - `fetchpriority="high"` en imagen LCP, `.toSorted(byRankThenPrice)` con orden estricto débil y `fmt(n)` seguro para negativos/miles de millones.
- **Verificación Formal & Calidad:**
  - `scripts/verify_invariants_z3.py`: **39/39** invariantes verificados (27 demostraciones UNSAT + 2 contraejemplos formales SAT en Z3 + 10 invariantes de sistema).
  - `scripts/test_properties.py`: **16** propiedades generativas Hypothesis cubriendo cada bug histórico y contraejemplo descubierto.
  - `scripts/test_exhaustive_production.py`: **15/15** pruebas E2E Playwright (desktop + mobile 390×844, 0 imágenes rotas).

## ⏰ Automatizaciones de Windows (`scripts/tareas_programadas.ps1`)
- Script único basado en API COM `Schedule.Service` (corrige el error de `-Monthly` inexistente en `New-ScheduledTaskTrigger`) con resiliencia `-StartWhenAvailable`, `-WakeToRun` y reintentos para las 5 tareas (`EV_Uruguay_Auto_News_Updater`, `EV_Uruguay_Inteligencia_Mercado`, `EV_Uruguay_Sync_TCO_Mensual`, `EV_Uruguay_Sync_Mensual_Combustibles`, `EV_Uruguay_Top_Ventas_Mensual`).
- Lanzadores rápidos: `ejecutar_colectores.bat` (`pipeline.py all`), `actualizar_ranking_mensual.bat` (`pipeline.py rankings`), `abrir_web.bat`.

---
*ServicioTI · Soluciones Tecnológicas & Movilidad Eléctrica · https://ev.servicioti.com.uy*
