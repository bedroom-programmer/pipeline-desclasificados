# Proceso y estado real del sistema

Objetivo: convertir documentos desclasificados sobre Colombia en datos consultables y verificables, con citas a documento y página. Los 100 documentos actuales son el banco de pruebas; el diseño debe servir para el corpus completo.

## Flujo previsto

| # | Etapa | Herramienta | Estado |
|---|---|---|---|
| 1 | Descubrir y descargar PDF por lote | `gestionar_lotes.py`, `scrapers/` | Funciona; cubierto parcialmente por pruebas |
| 2 | Organizar y deduplicar (SHA-256) | `gestionar_lotes.py` | Funciona |
| 3 | Extraer texto (nativo y OCR) | `ocr/`, `extract.py`, `ocr_*.py` | Solo probado en muestras; sin ejecución integral |
| 4 | Generar registro JSON (resumen, entidades, temas, citas) | **No automatizado en este repositorio** | Los 100 registros se produjeron fuera del código, como borradores `ai_draft` |
| 5 | Validar contra esquema y auditar | `auditar_corpus.py`, `schemas/` | Funciona (estructural) |
| 6 | Contrastar citas con el texto | `auditar_ocr.py`, `comparar_ocr.py` | 64 de 96 coinciden; 32 pendientes |
| 7 | Revisión humana (`ai_draft` → `human_verified`) | `schemas/review.py` | Sin interfaz utilizable; 0 verificados |
| 8 | Consolidar dataset y consultar | — | No existe |

## Repetir con un lote nuevo (hoy)

```sh
python -m pip install -r requirements-dev.txt
python -m pytest tests/ -q
python gestionar_lotes.py --help          # usar --simular primero
python auditar_corpus.py --root data/pdfs --expected N --schema schemas/document.schema.json
```

El gestor puede modificar archivos y usar la red: respaldar antes y usar `--simular`.

## Qué no es robusto todavía (brechas para "a prueba de errores")

1. **Etapa 4 sin código.** Falta un paso reproducible que, desde el texto OCR, genere el registro con un modelo y prompt versionados.
2. **Sin texto completo almacenado por documento y página.** Es la base de cualquier pregunta sobre el contenido. Falta ejecutar el OCR integral y guardar el resultado con su hash.
3. **Sin comando único.** Hoy son scripts sueltos y hay versiones antiguas del gestor; falta un `pipeline` con etapas idempotentes y reanudables.
4. **Pruebas insuficientes.** No cubren todas las rutas del gestor ni del auditor; tampoco Docker, clonación limpia ni reconstrucción desde cero.
5. **Sin control de calidad automático por página.** Las páginas con OCR vacío o pobre (sobre todo en b007) deben marcarse y enviarse a revisión, no pasar en silencio.
6. **Revisión humana sin flujo.** Falta una interfaz simple y registro de quién verificó qué.
7. **Sin consulta.** Falta un índice de búsqueda sobre el texto con citas.
8. **Derechos de redistribución** sin decidir (decisión del dueño del repositorio).

## Orden recomendado

1. Ejecutar y guardar OCR integral con indicador de calidad por página.
2. Un comando que encadene etapas 1–6 de forma idempotente.
3. Etapa 4 reproducible, siempre como borrador.
4. Índice de búsqueda (texto + página).
5. Flujo de revisión humana.
6. Pruebas de extremo a extremo con un lote pequeño desde cero.

Regla de oro: nada se presenta como verificado hasta que un humano lo marque; toda afirmación debe poder rastrearse a documento y página.
