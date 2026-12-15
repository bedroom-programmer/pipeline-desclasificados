"""Transcripción con modelo de visión para las páginas que Tesseract no lee bien.

Flujo (tres pasos; los dos primeros son locales):
  1. python ocr_vision.py preparar [--umbral 0.80]
       Elige páginas con baja proporción de palabras reconocidas y guarda su imagen
       en results/ocr-vision/cola/ junto con INSTRUCCIONES.md y cola.csv.
  2. Transcribir cada imagen con un modelo de visión, de una de estas formas:
       a) python ocr_vision.py ejecutar --backend anthropic|openai   (requiere clave de API)
       b) A mano o con un agente (p. ej. Claude Code): leer cada imagen y escribir
          results/ocr-vision/respuestas/<doc_id>/pNNNN.txt siguiendo INSTRUCCIONES.md.
  3. python ocr_vision.py importar
       Valida cada transcripción, la compara con Tesseract (acuerdo de palabras) y
       escribe results/ocr-vision/<doc_id>/pNNNN.json con `confianza`:
       alta (acuerdo >= 0.80), media (>= 0.50), baja (<0.50: probable alucinación o
       lectura Tesseract pésima; requiere revisión humana).

Las páginas transcritas tienen prioridad en indexar_texto.py. Nada queda verificado:
una transcripción de modelo es un borrador hasta que una persona la revise.
"""
import argparse, base64, csv, hashlib, json, re, sys, unicodedata
from difflib import SequenceMatcher
from pathlib import Path

BASE = Path("results/ocr-vision")
COLA, RESP = BASE / "cola", BASE / "respuestas"
OCR = Path("results/ocr-tesseract")
PROMPT = """Transcribe LITERALMENTE todo el texto visible en esta página escaneada de un documento oficial desclasificado.
Reglas:
- Copia el texto tal cual (inglés o español), respetando el orden de lectura; si hay dos columnas, primero la izquierda y luego la derecha.
- No resumas, no traduzcas, no corrijas ortografía, no completes palabras que no se vean.
- Recuadros negros o grises de censura: [REDACTADO]. Texto ilegible: [ilegible]. Notas escritas a mano: [manuscrito: ...].
- Etiquetas al margen (p. ej. "(b)(3):10 USC 424", "1.4 (c)"): transcríbelas entre corchetes, p. ej. [margen: (b)(3):10 USC 424].
- Texto tachado: ~~texto~~.
- Responde SOLO con la transcripción, sin comentarios."""
PALABRA = re.compile(r"[^\W\d_]{2,}")


def norm_palabras(t: str) -> list[str]:
    return PALABRA.findall(unicodedata.normalize("NFKC", t).casefold())


def acuerdo(a: str, b: str) -> float:
    x, y = norm_palabras(a), norm_palabras(b)
    if not x or not y:
        return 0.0
    m = sum(bl.size for bl in SequenceMatcher(None, x, y, autojunk=False).get_matching_blocks())
    return round(m / max(len(x), len(y)), 3)


def preparar(umbral: float, min_palabras: int):
    import pymupdf, ocr_avanzado as o
    vocab = o.vocabulario()
    manifiestos = {}
    for m in sorted(Path("data/pdfs").glob("b*/manifest-current.json")):
        for r in json.loads(m.read_text()):
            manifiestos[r["doc_id"]] = m.parent / "pdfs" / r["filename"]
    elegidas = []
    for p in sorted(OCR.glob("*/p*.json")):
        r = json.loads(p.read_text())
        s, n = o.puntaje(r["texto"], vocab)
        if (n >= min_palabras and s < umbral) or r.get("estado") != "ok":
            elegidas.append((s, n, r["doc_id"], r["pagina"]))
    elegidas.sort()
    COLA.mkdir(parents=True, exist_ok=True)
    (COLA / "INSTRUCCIONES.md").write_text("# Instrucciones de transcripción\n\n" + PROMPT + "\n\nGuardar cada transcripción en results/ocr-vision/respuestas/<doc_id>/pNNNN.txt\n")
    with (COLA / "cola.csv").open("w", newline="") as f:
        w = csv.writer(f); w.writerow(["doc_id", "pagina", "palabras_reconocidas", "palabras", "imagen"])
        for s, n, d, pag in elegidas:
            img = COLA / d / f"p{pag:04d}.png"
            img.parent.mkdir(parents=True, exist_ok=True)
            if not img.exists():
                with pymupdf.open(manifiestos[d]) as doc:
                    doc[pag - 1].get_pixmap(dpi=200, colorspace=pymupdf.csGRAY, alpha=False).save(img)
            w.writerow([d, pag, s, n, str(img)])
    print(f"{len(elegidas)} páginas en la cola -> {COLA}/cola.csv")


def pendientes():
    with (COLA / "cola.csv").open() as f:
        for r in csv.DictReader(f):
            if not (RESP / r["doc_id"] / f"p{int(r['pagina']):04d}.txt").exists():
                yield r


def transcribir(backend: str, modelo: str, imagen: Path) -> str:
    datos = base64.standard_b64encode(imagen.read_bytes()).decode()
    if backend == "anthropic":
        import anthropic
        r = anthropic.Anthropic().messages.create(model=modelo, max_tokens=8000, messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": datos}}, {"type": "text", "text": PROMPT}]}])
        return "".join(b.text for b in r.content if b.type == "text")
    if backend == "openai":
        import openai
        r = openai.OpenAI().chat.completions.create(model=modelo, messages=[{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + datos}}, {"type": "text", "text": PROMPT}]}])
        return r.choices[0].message.content
    raise ValueError("backend desconocido")


def ejecutar(backend, modelo):
    defecto = {"anthropic": "claude-sonnet-5-5", "openai": "gpt-4o"}
    modelo = modelo or defecto[backend]
    n = 0
    for r in pendientes():
        t = transcribir(backend, modelo, Path(r["imagen"]))
        dest = RESP / r["doc_id"] / f"p{int(r['pagina']):04d}.txt"
        dest.parent.mkdir(parents=True, exist_ok=True); dest.write_text(t, encoding="utf-8")
        (dest.with_suffix(".meta")).write_text(json.dumps(dict(backend=backend, modelo=modelo, prompt_sha256=hashlib.sha256(PROMPT.encode()).hexdigest())))
        n += 1
    print(f"{n} transcripciones escritas")


def importar():
    n = 0; resumen = {"alta": 0, "media": 0, "baja": 0}
    for t in sorted(RESP.glob("*/p*.txt")):
        doc, pag = t.parent.name, int(t.stem[1:])
        base = json.loads((OCR / doc / f"p{pag:04d}.json").read_text())
        texto = t.read_text(encoding="utf-8").strip()
        if len(texto) < 20:
            print(f"AVISO {doc} p.{pag}: transcripción vacía, se omite"); continue
        a = acuerdo(texto, base["texto"])
        conf = "alta" if a >= 0.80 else "media" if a >= 0.50 else "baja"
        meta = json.loads(t.with_suffix(".meta").read_text()) if t.with_suffix(".meta").exists() else {"backend": "manual/agente"}
        out = dict(doc_id=doc, pagina=pag, sha256=base["sha256"], estado="ok", motor="vision", texto=texto,
                   caracteres=sum(c.isalnum() for c in texto), acuerdo_tesseract=a, confianza=conf,
                   revision_humana="pendiente", **meta)
        d = BASE / doc / f"p{pag:04d}.json"; d.parent.mkdir(parents=True, exist_ok=True)
        d.write_text(json.dumps(out, ensure_ascii=False, indent=1)); n += 1; resumen[conf] += 1
    print(f"{n} páginas importadas; confianza {resumen}")


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = a.add_subparsers(dest="cmd", required=True)
    p = s.add_parser("preparar"); p.add_argument("--umbral", type=float, default=0.80); p.add_argument("--min-palabras", type=int, default=30)
    e = s.add_parser("ejecutar"); e.add_argument("--backend", required=True, choices=["anthropic", "openai"]); e.add_argument("--modelo")
    s.add_parser("importar")
    args = a.parse_args()
    if args.cmd == "preparar": preparar(args.umbral, args.min_palabras)
    elif args.cmd == "ejecutar": ejecutar(args.backend, args.modelo)
    else: importar()
