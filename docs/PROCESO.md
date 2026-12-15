# Proceso y estado real del sistema

Objetivo: convertir documentos desclasificados sobre Colombia en datos consultables y verificables, con citas a documento y página. Los 100 documentos actuales son el banco de pruebas; el diseño debe servir para el corpus completo.

## Flujo previsto

| # | Etapa | Herramienta | Estado |
|---|---|---|---|
| 1 | Descubrir y descargar PDF por lote | `gestionar_lotes.py`, `scrapers/` | Funciona; cubierto parcialmente por pruebas |
| 2 | Organizar y deduplicar (SHA-256) | `gestionar_lotes.py` | Funciona |
| 3 | Extraer texto (nativo y OCR) | `ocr/`, `extract.py`, `ocr_*.py` | `ocr_tesseract.py` ejecutado en las 862 páginas (Tesseract 5.5.5, eng+spa, 300 dpi, sin errores); precisión no evaluada; 16 páginas con texto escaso |
| 4 | Generar registro JSON (resumen, entidades, temas, citas) | `generar_registros.py` | Escrito y probado solo en sus partes locales; **no ejecutado contra la API**. Descarta citas que no aparecen literalmente en el OCR. Los 100 registros actuales se produjeron fuera del código |
| 5 | Validar contra esquema y auditar | `auditar_corpus.py`, `schemas/` | Funciona (estructural) |
| 6 | Contrastar citas con el texto | `auditar_ocr.py`, `comparar_ocr.py` | 64 de 96 coinciden; 32 pendientes |
| 7 | Revisión humana | `revisar.py` (`pendientes`, `ver`, `verificar`, `rechazar`) | Funciona por línea de comandos; registro de auditoría en `data/revisiones.jsonl`; 0 documentos verificados |
| 8 | Consultar el texto | `indexar_texto.py` | Índice de búsqueda por página (SQLite FTS5); falta dataset consolidado |

## Páginas de mala calidad: qué se probó y qué funciona

- Tesseract (varias variantes: columnas, tapar anotaciones marginales, reescalado) se queda en ~60 % de palabras reconocidas en escaneos de impresora matricial degradados. No es una cuestión de ajuste: hace falta un modelo de visión.
- `ocr_avanzado.py`: segunda pasada con variantes de Tesseract y elección por calidad léxica. Mejora páginas moderadas.
- `ocr_vision.py`: transcripción con modelo de visión (Anthropic/OpenAI por API, o a mano/agente), con acuerdo contra Tesseract y nivel de `confianza`. Cola actual: 45 páginas con <80 % de palabras reconocidas; 1 transcrita como prueba (`nsarchive-ebb649-19890309` p.1), 44 pendientes.
- Para completarlas sin supervisión: instalar `anthropic` u `openai`, definir la clave de API y ejecutar `python ocr_vision.py ejecutar --backend anthropic`, luego `importar` e `indexar_texto.py`. Esto envía imágenes a un servicio externo.
- Hallazgo: la página de prueba dice que el Ejército detuvo sus programas de "propaganda negra" tras un fallo de la Corte Suprema; esa página no aparecía en búsquedas por el OCR original.

## Comando único

```sh
.venv/bin/python procesar.py      # OCR -> índice -> results/revision_paginas.csv
.venv/bin/python indexar_texto.py --buscar "término"
```

Reanudable. El informe marca 35 de 862 páginas para revisión humana (16 con texto escaso, 19 con posible ruido). La heurística de ruido es simple y no detecta todos los errores de OCR.

## Repetir con un lote nuevo (hoy)

```sh
python -m pip install -r requirements-dev.txt
python -m pytest tests/ -q
python gestionar_lotes.py --help          # usar --simular primero
python auditar_corpus.py --root data/pdfs --expected N --schema schemas/document.schema.json
```

El gestor puede modificar archivos y usar la red: respaldar antes y usar `--simular`.

## Qué no es robusto todavía (brechas para "a prueba de errores")

1. **Etapa 4 sin ejecutar.** `generar_registros.py` existe pero necesita clave de API y no se ha probado con el servicio real.
2. ~~Texto completo por página~~ Hecho en local (`results/ocr-tesseract`, con hash por página). Falta evaluar su precisión y revisar las 16 páginas de texto escaso.
3. **Comando único parcial** (`procesar.py`: OCR, índice, informe). Falta integrar descarga, auditoría y registros; `ocr_tesseract.py` ya acepta cualquier cantidad de documentos (`--esperados N` opcional).
4. **Pruebas insuficientes.** No cubren todas las rutas del gestor ni del auditor; tampoco Docker, clonación limpia ni reconstrucción desde cero.
5. **Evaluación aproximada del OCR (sin referencia humana).** Frente a la capa de texto incrustada (596 páginas), la coincidencia de palabras tiene mediana 0,91 y 87 páginas quedan bajo 0,6; la capa nativa suele ser OCR ruidoso del archivo de origen, así que no es verdad de referencia. Tesseract vs EasyOCR: 845 de 862 páginas con texto suficiente en ambos; 177 de prioridad alta (`results/ocr-comparacion/`). Sigue sin CER/WER certificable.
5b. **Control de calidad por página básico** (`results/revision_paginas.csv`). Falta afinarlo y evaluar el OCR contra transcripciones humanas.
6. **Revisión humana: solo línea de comandos.** Quien verifique debe comparar con el PDF; una verificación se invalida si el registro cambia.
7. **Consulta básica hecha** (`python indexar_texto.py --buscar "término"`). Falta una interfaz de preguntas.
8. **Derechos de redistribución** sin decidir (decisión del dueño del repositorio).

## Orden recomendado

1. ~~OCR integral~~ hecho; evaluar precisión en una muestra.
2. Un comando que encadene etapas 1–6 de forma idempotente.
3. Etapa 4 reproducible, siempre como borrador.
4. Índice de búsqueda (texto + página).
5. Flujo de revisión humana.
6. Pruebas de extremo a extremo con un lote pequeño desde cero.

Regla de oro: nada se presenta como verificado hasta que un humano lo marque; toda afirmación debe poder rastrearse a documento y página.
