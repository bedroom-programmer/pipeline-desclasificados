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
| 6 | Contrastar citas con el texto | `auditar_ocr.py` | Con el OCR propio (`revisar.py`): 92 de 96 literales, 3 con errores menores de OCR y 1 que el OCR omitió y se confirmó leyendo la imagen |
| 7 | Revisión humana | `revisar.py` (`pendientes`, `ver`, `verificar`, `rechazar`) | Funciona por línea de comandos; registro de auditoría en `data/revisiones.jsonl`; 0 documentos verificados |
| 8 | Consultar el texto | `indexar_texto.py`, `preguntar.py` | Índice por página (SQLite FTS5); `preguntar.py` acepta preguntas en español y devuelve páginas con cita; falta dataset consolidado |

## Páginas de mala calidad: qué se probó y qué funciona

- **Detector calibrado.** La proporción de palabras reconocidas usa el vocabulario de Tesseract en inglés y español, el diccionario del sistema y el corpus, sobre palabras de 4+ letras. Una primera versión solo con vocabulario inglés marcó de más: los documentos en español y las páginas de códigos de enrutamiento parecían "malas". Con el detector calibrado, de 741 páginas con texto: mediana 0,98; 32 bajo 0,85; 16 bajo 0,80; 5 bajo 0,70. **La estimación anterior de "90 a 180 páginas malas" era errónea.**
- Tesseract con variantes (columnas, tapar anotaciones marginales, reescalado) no mejora los escaneos de impresora matricial muy degradados (~60 %): ahí hace falta un modelo de visión (`ocr_avanzado.py` queda como segunda pasada).
- `ocr_vision.py`: cola de páginas dudosas -> transcripción con modelo de visión -> `importar` compara con Tesseract y asigna `confianza`. Cola actual: 32 páginas. Transcritas: 26 (leídas por Claude en sesión; 27 importadas contando una fuera de cola), con confianza alta 6, media 19, baja 2. Las páginas con confianza media/baja son borradores sin verificar (`revision_humana: pendiente`). Quedan 6 sin transcribir, todas del mismo documento (`nsarchive-auto-23ed61397eb11ccad6f1`, listas de lugares/mapas, probables falsos positivos); se pueden completar con `python ocr_vision.py ejecutar` y una clave de API.
- **Usar API para el resto:** `python llm.py` muestra qué falta (clave, SDK). Configurar `ANTHROPIC_API_KEY` u `OPENAI_API_KEY` (variable de entorno o `.env`), `pip install -r requirements-llm.txt`, y `python ocr_vision.py ejecutar [--backend anthropic|openai]`, luego `importar` e `indexar_texto.py`. Envía imágenes a un tercero.
- Las transcripciones son borradores hasta revisión humana (`revision_humana: pendiente`).

## Comando único

```sh
.venv/bin/python procesar.py      # OCR -> índice -> results/revision_paginas.csv
.venv/bin/python indexar_texto.py --buscar "término"      # búsqueda literal
.venv/bin/python preguntar.py "¿qué dicen sobre Mapiripán?"   # pregunta en español, con cita (--contexto: texto completo)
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
7. **Consulta lista para usar**. `python preguntar.py "término"` y `python indexar_texto.py --buscar "término"` pueden leer el índice incluido en el repositorio.
8. **Alcance de la distribución**. El índice incluido contiene OCR de 96 documentos y enlaces a sus fuentes. El [catálogo](../data/consulta/fuentes.json) identifica los archivos incluidos. Cuatro archivos con documentos de empresas o artículos de prensa adjuntos solo se procesan en el corpus local.

## Orden recomendado

1. ~~OCR integral~~ hecho; evaluar precisión en una muestra.
2. Un comando que encadene etapas 1–6 de forma idempotente.
3. Etapa 4 reproducible, siempre como borrador.
4. Índice de búsqueda (texto + página).
5. Flujo de revisión humana.
6. Pruebas de extremo a extremo con un lote pequeño desde cero.

Regla de oro: nada se presenta como verificado hasta que un humano lo marque; toda afirmación debe poder rastrearse a documento y página.


## Precisión medida con muestra

Muestra aleatoria (semilla 2026) de 8 páginas con >=300 caracteres de texto, fuera de la cola de visión. Cada una se transcribió leyendo la imagen y se comparó palabra a palabra con Tesseract (proporción de palabras de la transcripción que Tesseract reproduce).

| Tipo de página | Acuerdo |
|---|---|
| Prosa limpia (informe, texto corrido) | 0,99 |
| Cables con redacciones o ruido moderado | 0,90 - 0,95 |
| Cables con tabla de distribución INFO o cabecera densa | 0,67 - 0,80 |

Media de las 8: 0,89 (0,90 sin contar tokens con dígitos). Es una muestra pequeña, hecha por una sola lectura (Claude), no verificación humana independiente: indica el orden de magnitud, no una cifra certificada. Las páginas de la cola de visión (las peores) ya están tratadas aparte.

Patrones de error (todos recurrentes, no aleatorios):
- **Fechas-hora y códigos**: la "Z" final se lee "2" (`271749Z` -> `2717492`); `25X1` -> `20X1`. Buscar por esos códigos debe tolerar Z/2.
- **Tablas y cabeceras**: columnas desordenadas (bloque INFO de los cables).
- **Texto sobre sombreado gris** (redacciones parciales) y tachaduras: se pierde o sale basura.
- **Caracteres cortados al borde** en escaneos recortados (`drugs` -> `jrugs`, `cross` -> `ross`).
- **Texto espaciado** ("C O N F I D E N T I A L") se parte en letras.

Consecuencia: las preguntas sobre narrativa (quién, qué, dónde) son fiables; fechas-hora, códigos, números de tabla y nombres en páginas degradadas deben verificarse contra la imagen.

**Búsqueda tolerante a confusiones de OCR.** `indexar_texto.py` guarda además una forma canónica de los códigos (Z->2, O/5/S->0, B->8, I/L->1; números puros exactos) en la columna `canon`. Buscar `271749Z` encuentra también `2717492`, y `25X1` encuentra `20X1`. Solo afecta a tokens que mezclan letras y dígitos, o a números de 5+ dígitos; las palabras se buscan exactas. Tras actualizar hay que reconstruir el índice (`python indexar_texto.py`).


## Mantenimiento del repositorio

Se retiraron scripts experimentales sin uso que dependían de librerías no declaradas en `requirements.txt` (OpenCV, EasyOCR, torch, scikit-image) y no se podían ejecutar desde un clon limpio: `benchmark_corpus.py`, `benchmark_despeckling.py`, `benchmark_preprocesamiento.py`, `benchmark_integral_ocr.py`, `ocr_easyocr.py` y `comparar_ocr.py` (comparaba contra los resultados de EasyOCR). Siguen en el historial de Git. La comparación Tesseract/EasyOCR citada arriba fue un experimento puntual; el adaptador EasyOCR de `ocr/adapters.py` y `benchmark.py` se conservan.

## Barrido temático y duplicados

- `python barrido.py` recorre 12 temas (masacres, paramilitares, vínculos fuerza pública–paramilitares, narcotráfico, corrupción, derechos humanos, guerrilla, pagos de empresas, ayuda de EE.UU., operaciones psicológicas, secuestro, golpe) y escribe `results/barrido_tematico.md` con recuentos y pasajes citados. Es una guía de lectura: una coincidencia no es una afirmación del documento sobre el tema.
- `python duplicados.py` detecta documentos casi idénticos con hash distinto. **Hallazgo:** los 100 documentos contienen 15 grupos de casi duplicados, es decir ~81 documentos distintos. La deduplicación por SHA-256 (etapa 2) solo une archivos idénticos byte a byte; los recuentos por documento están inflados hasta que se decida qué hacer con los duplicados. El script solo informa, no borra.


## Revisión de un registro

`python revisar.py ver DOC_ID --abrir` muestra el registro, cada cita entre `>> <<` dentro de su página (usando la mejor de las fuentes de OCR), indica si la coincidencia es literal, parecida o no encontrada, y abre las páginas citadas como imagen. Que una cita exista en la página no verifica el resumen, las entidades ni la traducción: eso lo decide la persona con `verificar` o `rechazar`.

Contraste de las 96 citas (15-12-2026): 92 literales; 3 difieren por errores de OCR (`GURBRRILLA`, `HOREST`, `IM`/`BEER`); 1 (`nsarchive-ebb778-20010312`, p.2) está sobre sombreado y Tesseract no la leyó: está en la imagen. Sustituye el recuento anterior de 64 de 96.
