# Desclasificados — pipeline experimental y corpus de 100 documentos

Proyecto experimental, no apto para producción ni publicación automática de evidencia histórica.

## Buscar apenas descargues el repositorio

También puedes consultar el índice directamente en el [buscador web de Desclasificados](https://bedroom-programmer.github.io/pipeline-desclasificados/). La página ejecuta la búsqueda en el navegador y admite preguntas por tema, palabras, códigos y filtros por documento.

Ejecuta este comando desde la carpeta del repositorio.

```sh
python preguntar.py "¿Qué dicen los cables sobre Mapiripán?"
```

El archivo `data/consulta/indice.sqlite` incluido en la descarga contiene el texto extraído de **833 páginas de 96 documentos**. Solo necesitas Python 3.10 o posterior con SQLite FTS5, incluido en las distribuciones habituales de Python. La búsqueda funciona sin descargar los PDF, instalar paquetes, ejecutar OCR ni configurar una API. Los resultados muestran un fragmento, el número de página y un enlace al documento original. Añade `--contexto` para leer el texto extraído de la página completa.

Los documentos proceden del [National Security Archive](https://nsarchive.gwu.edu/). El [catálogo de fuentes](data/consulta/fuentes.json) identifica el original de cada documento incluido. Se dejaron fuera cuatro archivos que contienen documentos de empresas o artículos de prensa adjuntos. El texto que se muestra proviene de OCR sin verificar.

## Estado al 14 de diciembre de 2026

El gestor de lotes v005 permitió construir un corpus local de 100 PDF únicos y 100 registros JSON en siete lotes (862 páginas). La auditoría estructural local fue aprobada sin errores; las 96 citas se localizaron en su página (92 literales en el OCR, 4 con diferencias de OCR; ver docs/PROCESO.md); eso no verifica resúmenes ni traducciones. Todos los registros son borradores `ai_draft`; ninguno tiene verificación humana. Véase [AUDIT.md](AUDIT.md) y [CHANGELOG.md](CHANGELOG.md).

## Instalación y pruebas del código

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip check
python -m pytest tests/ -q
```

Probado en macOS ARM64 con Python 3.13. La búsqueda funciona desde un clon limpio con el índice incluido. `procesar.py` y `revisar.py` requieren los PDF o los registros locales, según el comando.

## Opciones de búsqueda

### Buscar palabras, nombres o códigos

```sh
python indexar_texto.py --buscar "paramilitary Uraba"
python indexar_texto.py --buscar "271749Z"
```

Esta búsqueda exige que todos los términos aparezcan en la misma página, en cualquier orden. Ignora mayúsculas y tildes, y admite confusiones habituales del OCR en códigos, como `Z` por `2`. Devuelve hasta 15 páginas con el identificador del documento (`doc_id`), el número de página (`p.N`) y un fragmento. Los corchetes señalan las palabras resaltadas en el texto.

### Buscar por tema o hacer una pregunta en español

```sh
python preguntar.py "¿Qué dicen los cables sobre paramilitares en Urabá?"
python preguntar.py "masacre Mapiripán" --todos --max 5 --contexto
python preguntar.py "Castaño" --doc nsarchive-ebb649-19980306
```

`preguntar.py` devuelve pasajes del OCR ordenados por relevancia. Usa un glosario para buscar también equivalentes en inglés, el idioma de la mayoría de los documentos. Por defecto basta con que aparezca alguno de los términos y se muestran hasta 10 páginas.

- `--todos` exige que cada término relevante o una de sus variantes aparezca en la misma página.
- `--max N` fija cuántas páginas se muestran y `--contexto` muestra el OCR completo de cada página.
- `--doc DOC_ID` limita la búsqueda a un documento. Ambos comandos aceptan `--db /ruta/indice.sqlite` para usar otro índice.

Si hay pocos resultados, prueba con menos palabras o con el término en inglés. Para comprobar un hallazgo, abre el enlace del resultado y compara el texto con la imagen de esa página del PDF. El OCR puede omitir o confundir palabras.

### Responder con un modelo

Con `--natural`, Claude o GPT propone términos de búsqueda y redacta una respuesta en español a partir de las páginas recuperadas. Las referencias como `[1]` apuntan al documento y la página que aparecen debajo de la respuesta. La búsqueda de páginas sigue usando el índice de texto SQLite.

Instala `requirements-llm.txt` y configura `ANTHROPIC_API_KEY` u `OPENAI_API_KEY` en tu entorno o en un archivo local `.env`. El comando `python llm.py` comprueba la configuración.

```sh
python -m pip install -r requirements-llm.txt
python preguntar.py --natural --backend openai "¿Qué denuncias sobre vínculos con paramilitares aparecen en los cables de Urabá?"
```

Usa `--backend anthropic` para Claude y `--modelo` para elegir un modelo concreto. `--max` admite entre 1 y 20 páginas para la respuesta. Este modo necesita internet y envía la pregunta y el texto seleccionado al proveedor. Está disponible en la CLI. El buscador de GitHub Pages consulta el índice local al navegador, sin enviar la consulta a un modelo.

### Usar el OCR en otras herramientas

En cualquier lector de SQLite, abre `data/consulta/indice.sqlite`. La tabla `texto` contiene `doc_id`, `pagina` y `contenido`, con el texto extraído de cada página. Si tienes el programa `sqlite3`, puedes exportar esas tres columnas a un CSV con este comando.

```sh
sqlite3 -header -csv data/consulta/indice.sqlite \
  'SELECT doc_id, pagina, contenido FROM texto ORDER BY doc_id, pagina' > texto-por-pagina.csv
```

### Crear un índice con tus propios PDF u OCR

- Si tienes los JSON de OCR por página, ejecuta `python indexar_texto.py` para generar `results/indice.sqlite`. Para cada página se prioriza `results/ocr-vision`, seguido de `results/ocr-avanzado` y `results/ocr-tesseract`.
- Si partes de los PDF, necesitas los lotes locales con sus manifiestos en `data/pdfs/` y Tesseract con los idiomas `eng` y `spa`. Después de instalar las dependencias de Python, ejecuta `python procesar.py`. Consulta [el proceso del corpus](docs/PROCESO.md).
- Cuando existe `results/indice.sqlite`, los dos comandos de búsqueda lo usan por defecto. Con `--db data/consulta/indice.sqlite` puedes volver a consultar la copia incluida.
- Con el OCR original disponible, se puede regenerar la copia publicada con `python indexar_texto.py --catalogo data/consulta/fuentes.json --db data/consulta/indice.sqlite`.

## Gestor de lotes y auditoría local

El gestor `gestionar_lotes.py` corresponde a v005 y es independiente del piloto descrito más abajo. La auditoría requiere los siete lotes locales, sus inventarios, manifiestos, PDF, registros y consolidado.

```sh
python gestionar_lotes.py --help
python auditar_corpus.py --root data/pdfs --expected 100 --schema schemas/document.schema.json > auditoria_corpus.json
```

El auditor es de solo lectura. El gestor puede modificar archivos y realizar solicitudes de red; revisar sus opciones y respaldar los datos antes de usarlo. No ejecutar el gestor para repetir una auditoría. La instalación del código no reconstruye por sí sola el corpus: los paquetes de registros generados externamente son insumos locales.

## Distribución y seguridad

La licencia MIT cubre el software. El índice de consulta contiene OCR de los documentos del catálogo, con atribución al National Security Archive según sus [condiciones de uso](https://nsarchive.gwu.edu/about/guide-researchers-outside-gwu#terms-and-conditions). Los PDF, recortes, pesos de modelos y registros de trabajo quedan fuera de la distribución de consulta. Los hashes comprueban integridad binaria, no autenticidad histórica. No ejecutar PDF no confiables: los límites de recursos no son un sandbox.

## Documentación del piloto anterior (1.0–1.5)

### Piloto 1.0

Candidato local, no producción. Procesa únicamente tres PDF conocidos y diez páginas seleccionadas. No descarga, no publica ni autentica revisores. No ejecutar PDF no confiables: los límites de recursos no son un sandbox.

## Instalación
Linux, Python 3.13 (probado con 3.13.5), Tesseract con eng y spa (probado con 5.5.0). En Ubuntu: `sudo apt-get install tesseract-ocr tesseract-ocr-eng tesseract-ocr-spa`. Las versiones del sistema y modelos OCR no están fijadas por este comando.

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m unittest discover -s tests -v
```

## Ejecución
Coloque los originales fuera del repositorio, con nombres `02-19630327-177-10001-10305.pdf`, `01.pdf`, `Document-01-Compania-Frutera-de-Sevilla.pdf`.

```sh
python -m pipeline run /ruta/pdfs run-pilot
```

La carpeta de salida no debe existir. Contiene CAS privado, OCR, afirmaciones, métricas y `review/review.html`. Abra el HTML localmente y exporte decisiones. No suba salidas ni PDF al repositorio. Si falla una etapa, la carpeta parcial se conserva; use otra carpeta para repetir.

```sh
python -m pipeline validate run-pilot/review/queue.json decisions.json
python -m pipeline publish # siempre falla
```

Los hashes no autentican personas ni prueban origen oficial. Las decisiones son declarativas y no autorizan publicación. Las referencias de cifras son preliminares, las regiones manuales y la extracción de 1963 depende de hashes exactos de fragmentos. No hay índice de búsqueda ni exportación pública. Las pruebas existentes no constituyen una auditoría histórica de PDF privados.

## Reproducibilidad experimental
`evaluate.py` conserva los experimentos anteriores, separados de la CLI. `python evaluate.py --cells /ruta/pdfs cells.json` y `python evaluate.py --preprocess /ruta/pdfs cells.json metrics.json`. Los tiempos y las lecturas pueden variar por versión de OCR y modelos. Dependencias Python fijadas por versión, sin hashes de ruedas ni imagen de sistema fijada.

### 1.1 — Validación adversarial
Se verifican todos los hashes individuales, incluso sin decisiones; se rechazan IDs duplicados, campos inesperados, tipos incorrectos y aprobaciones numéricas ambiguas. Para cifras con separadores o símbolos, registrar una corrección explícita en formato `entidad | dígitos`. Los hashes no autentican al revisor ni impiden que un atacante recalcule toda la cadena. Publicación deshabilitada. La interfaz modificada no ha sido probada en navegador.

## 1.2: candidatos literales generalizables
`python -m extract PDF OCR_JSON OUTPUT_JSON` no requiere identificador ni anclas predefinidas. Emite fragmentos literales (no traducciones ni afirmaciones verificadas), offsets, hashes, tokens y abstención semántica. El campo heredado `statement_es` contiene texto original. La comparación de observaciones requiere alcance explícitamente revisado; no detecta contradicciones automáticamente. El piloto integrado conserva selección de páginas y tablas específica de los tres documentos. Los resultados 1.2 reutilizan OCR 1.0 y no certifican exactitud. Publicación bloqueada.

### 1.3: experimental reporting-cue detector
`python hybrid.py /mnt/data metricas.json` reuses the three pilot OCR files in `run-1.0`. It emits literal reporting-cue candidates, never infers speakers, and always abstains. The synthetic benchmark is not independent historical validation. No second OCR engine or multimodal model is included. This is a separate experimental CLI, not a replacement for pipeline.py.

## 1.4: adaptadores OCR y evaluación
`python benchmark.py resultado.json` ejecuta un corpus sintético de 16 imágenes.
`--manifest archivo.json` acepta una lista de casos con id, image (ruta relativa), sha256, reference y language. Las referencias no se pasan al motor. `--engine easyocr --model-dir /ruta` requiere instalación y pesos locales; no descarga automáticamente. `--engine external --executable /ruta` permite un motor externo con argumentos imagen e idioma y salida textual UTF-8. No hay sustitución silenciosa. Los adaptadores no están integrados en el flujo de publicación. EasyOCR y PaddleOCR no pudieron instalarse en el entorno de prueba. El corpus sintético no mide calidad histórica independiente.

## 1.5: evaluación externa
Generar recortes con `python prepare_corpus.py /ruta/pdfs metricas-0.7.json corpus`.
El corpus conserva referencias preliminares, no independientes. El tercer PDF se verifica por hash, pero no aporta celdas.
Construir en un equipo con Docker e internet: `docker build -f Dockerfile.ocr -t desclasificados-ocr .`.
Preparar pesos EasyOCR en una carpeta local mediante el procedimiento oficial del proyecto; registrar hashes y licencias antes de evaluar. El adaptador deshabilita descargas.
Ejecutar: `docker run --rm --network none -v "$PWD/corpus:/corpus:ro" -v "$PWD/models:/models:ro" -v "$PWD/results:/results" desclasificados-ocr /results/easyocr.json --engine easyocr --model-dir /models --manifest /corpus/manifest.json`.
Crear previamente results y models. Repetir con `--engine tesseract` para la línea base. La imagen Docker no fue construida ni probada aquí; dependencias transitivas e imagen base no están fijadas por hash. No redistribuir recortes sin revisar permisos. No se autoriza publicación.
