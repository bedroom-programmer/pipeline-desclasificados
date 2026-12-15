"""OCR de segunda pasada, general y por capas, para páginas de mala calidad.

Para cada página genera varias lecturas candidatas con Tesseract (página completa,
columnas detectadas, anotaciones marginales tapadas, reescalado/umbral) y elige la
de mayor calidad léxica. La calidad se mide con un vocabulario construido a partir
del propio corpus y el diccionario del sistema; es un indicador, no una precisión.

  python ocr_avanzado.py [--paginas results/revision_paginas.csv] [--workers 8]

Escribe results/ocr-avanzado/<doc_id>/pNNNN.json (mismo formato que ocr-tesseract,
más `candidatos` y `motor_elegido`). Reanudable.
"""
import argparse, csv, hashlib, json, re, subprocess, tempfile, unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

OCR = Path("results/ocr-tesseract")
OUT = Path("results/ocr-avanzado")
ANOTACION = re.compile(r"\(b\)\(\d\)|\bUSC\b|^1\.4$|\b1\.4\s*\(|^424$|^[cd]\)", re.I)
PALABRA = re.compile(r"[^\W\d_]{3,}")


def lista_tessdata(idioma: str) -> set[str]:
    """Palabras válidas del propio modelo de Tesseract (eng, spa). Se cachea en results/vocab/."""
    cache = Path("results/vocab") / f"{idioma}.txt"
    if not cache.exists():
        import shutil, os
        origen = next((Path(d) / f"{idioma}.traineddata" for d in (os.environ.get("TESSDATA_PREFIX", ""), "/opt/homebrew/share/tessdata", "/usr/share/tesseract-ocr/5/tessdata", "/usr/share/tessdata") if d and (Path(d) / f"{idioma}.traineddata").exists()), None)
        if origen is None or not shutil.which("dawg2wordlist"):
            return set()
        with tempfile.TemporaryDirectory() as t:
            shutil.copy(origen, Path(t) / f"{idioma}.traineddata")
            subprocess.run(["combine_tessdata", "-u", f"{t}/{idioma}.traineddata", f"{t}/{idioma}."], capture_output=True)
            cache.parent.mkdir(parents=True, exist_ok=True)
            r = subprocess.run(["dawg2wordlist", f"{t}/{idioma}.lstm-unicharset", f"{t}/{idioma}.lstm-word-dawg", str(cache)], capture_output=True)
            if r.returncode or not cache.exists():
                return set()
    return {unicodedata.normalize("NFC", w).lower() for w in cache.read_text(errors="ignore").split() if len(w) >= 3}


def vocabulario(min_docs: int = 2, min_cuenta: int = 3) -> set[str]:
    cuenta, docs = Counter(), {}
    for p in OCR.glob("*/p*.json"):
        r = json.loads(p.read_text())
        if r.get("estado") != "ok":
            continue
        for w in set(PALABRA.findall(unicodedata.normalize("NFC", r["texto"]).lower())):
            docs.setdefault(w, set()).add(r["doc_id"])
        for w in PALABRA.findall(r["texto"].lower()):
            cuenta[w] += 1
    vocab = {w for w, c in cuenta.items() if c >= min_cuenta and len(docs[w]) >= min_docs}
    for idioma in ("eng", "spa"):
        vocab |= lista_tessdata(idioma)
    d = Path("/usr/share/dict/words")
    if d.exists():
        vocab |= {w.lower() for w in d.read_text(errors="ignore").split() if len(w) >= 3}
    return vocab


def puntaje(texto: str, vocab: set[str]) -> tuple[float, int]:
    """(fracción de palabras reconocidas, número de palabras). Elegimos por palabras reconocidas."""
    ws = [w for w in PALABRA.findall(texto.lower()) if len(w) >= 4]  # las de 3 letras acierten por azar
    return (round(sum(w in vocab for w in ws) / len(ws), 3), len(ws)) if ws else (0.0, 0)


def tess(img, psm: int, tmp: Path, nombre: str) -> str:
    ruta = tmp / f"{nombre}.png"
    img.save(ruta)
    r = subprocess.run(["tesseract", str(ruta), "stdout", "-l", "eng+spa", "--psm", str(psm)],
                       capture_output=True, text=True, timeout=300, env={"OMP_THREAD_LIMIT": "1", "PATH": "/usr/bin:/opt/homebrew/bin"})
    return r.stdout


def columnas(im, minimo: float = 0.012):
    """Detecta canales verticales vacíos en la zona central; devuelve límites x de cada columna."""
    from PIL import ImageOps
    W, H = im.size
    perfil = ImageOps.invert(im).point(lambda v: 255 if v > 110 else 0).resize((W // 6, 1), resample=2)
    tinta = list(perfil.getdata())
    n = len(tinta)
    lo, hi = int(n * 0.30), int(n * 0.70)
    mejor, run, ini = None, 0, 0
    for i in range(lo, hi):
        if tinta[i] < 8:
            if run == 0:
                ini = i
            run += 1
            if run >= max(3, int(n * minimo)) and (mejor is None or run > mejor[1]):
                mejor = (ini, run)
        else:
            run = 0
    if not mejor:
        return [(0, W)]
    corte = (mejor[0] + mejor[1] // 2) * 6
    return [(0, corte), (corte, W)]


def tapar_anotaciones(im, tmp: Path):
    from PIL import ImageDraw
    ruta = tmp / "full.png"; im.save(ruta)
    tsv = subprocess.run(["tesseract", str(ruta), "stdout", "-l", "eng", "--psm", "11", "tsv"],
                         capture_output=True, text=True, timeout=300, env={"OMP_THREAD_LIMIT": "1", "PATH": "/usr/bin:/opt/homebrew/bin"}).stdout
    out = im.copy(); d = ImageDraw.Draw(out); W = im.size[0]
    for fila in tsv.splitlines()[1:]:
        c = fila.split("\t")
        if len(c) == 12 and ANOTACION.search(c[11].strip()):
            x, y, w, h = map(int, c[6:10])
            if x < W * 0.20 or x > W * 0.88:  # solo márgenes
                d.rectangle([x - 6, y - 6, x + w + 6, y + h + 6], fill=255)
    return out


def candidatos(im, tmp: Path) -> dict[str, str]:
    from PIL import ImageFilter
    c = {"completa_psm3": tess(im, 3, tmp, "c3")}
    limpia = tapar_anotaciones(im, tmp)
    c["limpia_psm3"] = tess(limpia, 3, tmp, "l3")
    W, H = limpia.size
    cols = columnas(limpia)
    if len(cols) > 1:
        c["columnas_psm6"] = "\n\n".join(tess(limpia.crop((a, 0, b, H)), 6, tmp, f"k{i}") for i, (a, b) in enumerate(cols))
        c["columnas_psm4"] = "\n\n".join(tess(limpia.crop((a, 0, b, H)), 4, tmp, f"q{i}") for i, (a, b) in enumerate(cols))
        up = limpia.resize((W * 3 // 2, H * 3 // 2)).filter(ImageFilter.MedianFilter(3))
        U = up.size[0]; k = cols[0][1] * 3 // 2
        c["columnas_ampliada_psm6"] = "\n\n".join(tess(up.crop((a, 0, b, up.size[1])), 6, tmp, f"u{i}") for i, (a, b) in enumerate([(0, k), (k, U)]))
    else:
        c["limpia_psm4"] = tess(limpia, 4, tmp, "l4")
        up = limpia.resize((W * 3 // 2, H * 3 // 2)).filter(ImageFilter.MedianFilter(3))
        c["ampliada_psm6"] = tess(up, 6, tmp, "u6")
    return c


def procesar_pagina(job, vocab):
    import pymupdf
    pdf, doc_id, sha, pagina = job
    dest = OUT / doc_id / f"p{pagina:04d}.json"
    if dest.exists():
        return json.loads(dest.read_text())
    with pymupdf.open(pdf) as d:
        pix = d[pagina - 1].get_pixmap(dpi=300, colorspace=pymupdf.csGRAY, alpha=False)
    from PIL import Image
    im = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    with tempfile.TemporaryDirectory() as t:
        cands = candidatos(im, Path(t))
    base = json.loads((OCR / doc_id / f"p{pagina:04d}.json").read_text())["texto"]
    cands.setdefault("original", base)
    puntos = {k: puntaje(v, vocab) for k, v in cands.items()}
    # Se prefiere la lectura con más palabras reconocidas (no solo mayor proporción).
    elegido = max(puntos, key=lambda k: puntos[k][0] * puntos[k][1])
    r = dict(doc_id=doc_id, pagina=pagina, sha256=sha, estado="ok", motor="tesseract-avanzado", motor_elegido=elegido,
             texto=cands[elegido], caracteres=sum(ch.isalnum() for ch in cands[elegido]),
             candidatos={k: dict(palabras_reconocidas=v[0], palabras=v[1]) for k, v in puntos.items()})
    dest.parent.mkdir(parents=True, exist_ok=True); dest.write_text(json.dumps(r, ensure_ascii=False, indent=1))
    return r


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--paginas", type=Path, default=Path("results/revision_paginas.csv")); a.add_argument("--workers", type=int, default=6)
    a.add_argument("--todas", action="store_true", help="Procesar todas las páginas, no solo las marcadas")
    args = a.parse_args()
    manifiestos = {}
    for m in sorted(Path("data/pdfs").glob("b*/manifest-current.json")):
        for r in json.loads(m.read_text()):
            manifiestos[r["doc_id"]] = (m.parent / "pdfs" / r["filename"], r["sha256"])
    if args.todas:
        pags = [(d, int(p.stem[1:])) for d in manifiestos for p in (OCR / d).glob("p*.json")]
    else:
        with args.paginas.open() as f:
            pags = [(r["doc_id"], int(r["pagina"])) for r in csv.DictReader(f)]
    vocab = vocabulario()
    jobs = [(manifiestos[d][0], d, manifiestos[d][1], p) for d, p in pags]
    with ThreadPoolExecutor(args.workers) as ex:
        res = list(ex.map(lambda j: procesar_pagina(j, vocab), jobs))
    mejoras = sum(r["motor_elegido"] != "original" for r in res)
    print(f"{len(res)} páginas; {mejoras} mejoradas respecto al OCR original")


if __name__ == "__main__":
    main()
