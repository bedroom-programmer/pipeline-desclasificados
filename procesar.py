"""Comando único: OCR por página -> índice de búsqueda -> informe de calidad.

Uso:  python procesar.py [--workers 8]
Es reanudable: las páginas ya procesadas con el mismo hash se reutilizan.
Escribe results/revision_paginas.csv con las páginas que un humano debe revisar.
El texto es OCR sin verificar.
"""
import argparse, csv, json, re, subprocess, sys
from pathlib import Path

OCR = Path("results/ocr-tesseract")


def verificar_entorno(root: Path = Path("data/pdfs")) -> list[str]:
    """Problemas que impiden procesar, con la acción concreta para resolverlos."""
    import shutil
    problemas = []
    if not shutil.which("tesseract"):
        problemas.append("Falta Tesseract. Instalar: brew install tesseract tesseract-lang (macOS) o apt install tesseract-ocr tesseract-ocr-spa tesseract-ocr-eng (Linux).")
    else:
        langs = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout.split()
        faltan = {"eng", "spa"} - set(langs)
        if faltan:
            problemas.append(f"Tesseract no tiene los idiomas {sorted(faltan)}. Instalar los paquetes de idioma.")
    if not any(root.glob("**/manifest-current.json")) and not any(root.glob("**/*.pdf")):
        problemas.append(f"No hay PDFs en {root}/. Los PDFs no van en Git: colocarlos ahí (ver docs/PROCESO.md) o usar --root.")
    return problemas


def calidad(texto: str) -> tuple[float, float]:
    """(proporción de caracteres alfanuméricos/espacio, proporción de palabras de >=3 letras)."""
    if not texto.strip():
        return 0.0, 0.0
    limpio = sum(c.isalnum() or c.isspace() for c in texto) / len(texto)
    palabras = re.findall(r"\S+", texto)
    buenas = sum(bool(re.fullmatch(r"[^\W\d_]{3,}[.,;:]?", w)) for w in palabras)
    return round(limpio, 3), round(buenas / len(palabras), 3)


def informe() -> int:
    filas = []
    for p in sorted(OCR.glob("*/p*.json")):
        r = json.loads(p.read_text())
        motivos = []
        if r.get("estado") != "ok":
            motivos.append("error_ocr")
        else:
            chars = r["caracteres"]
            limpio, buenas = calidad(r["texto"])
            if chars < 40:
                motivos.append("texto_escaso")
            elif limpio < 0.85 or buenas < 0.35:
                motivos.append("posible_ruido")
        if motivos:
            filas.append((r["doc_id"], r["pagina"], r.get("caracteres", 0), "+".join(motivos), "pendiente"))
    out = Path("results/revision_paginas.csv")
    with out.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["doc_id", "pagina", "caracteres", "motivo", "estado_revision"])
        w.writerows(filas)
    print(f"{len(filas)} páginas para revisar -> {out}")
    return len(filas)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--workers", default="8")
    args = a.parse_args()
    problemas = verificar_entorno()
    if problemas:
        sys.exit("No se puede procesar:\n- " + "\n- ".join(problemas))
    py = sys.executable
    subprocess.run([py, "ocr_tesseract.py", "--workers", args.workers, "--out", str(OCR)], check=True)
    subprocess.run([py, "indexar_texto.py"], check=True)
    informe()
