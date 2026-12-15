"""Construye un índice de búsqueda (SQLite FTS5) desde el OCR por página.

Uso:
  python indexar_texto.py [--ocr results/ocr-tesseract] [--db results/indice.sqlite]
  python indexar_texto.py --buscar "paramilitares Urabá" [--db ...]

Cada resultado indica doc_id y página. Las páginas con poco texto se marcan
`revisar=1`: el OCR puede haber fallado (página en blanco, tachada o manuscrita).
El texto es OCR sin verificar; no es transcripción ni evidencia histórica verificada.
"""
import argparse, json, sqlite3, sys
from pathlib import Path

MIN_CARACTERES = 40


def construir(ocr: Path, db: Path) -> None:
    pages = sorted(ocr.glob("*/p*.json"))
    if not pages:
        sys.exit(f"Sin páginas OCR en {ocr}")
    db.parent.mkdir(parents=True, exist_ok=True)
    tmp = db.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.execute("CREATE TABLE paginas(doc_id, pagina INT, sha256, caracteres INT, revisar INT, estado)")
    con.execute("CREATE VIRTUAL TABLE texto USING fts5(doc_id UNINDEXED, pagina UNINDEXED, contenido, tokenize='unicode61 remove_diacritics 2')")
    for p in pages:
        r = json.loads(p.read_text())
        ok = r.get("estado") == "ok"
        chars = r.get("caracteres", 0) if ok else 0
        revisar = int(not ok or chars < MIN_CARACTERES)
        con.execute("INSERT INTO paginas VALUES(?,?,?,?,?,?)", (r["doc_id"], r["pagina"], r["sha256"], chars, revisar, r.get("estado")))
        if ok:
            con.execute("INSERT INTO texto VALUES(?,?,?)", (r["doc_id"], r["pagina"], r["texto"]))
    con.commit()
    n, rev = con.execute("SELECT count(*), sum(revisar) FROM paginas").fetchone()
    con.close()
    tmp.replace(db)
    print(f"{n} páginas indexadas; {rev} marcadas para revisión")


def buscar(db: Path, consulta: str, limite: int = 15) -> None:
    con = sqlite3.connect(db)
    q = " ".join(f'"{t}"' for t in consulta.split())
    for doc, pag, frag in con.execute(
        "SELECT doc_id, pagina, snippet(texto, 2, '[', ']', ' … ', 18) FROM texto WHERE texto MATCH ? ORDER BY rank LIMIT ?",
        (q, limite),
    ):
        print(f"{doc} p.{pag}: {' '.join(frag.split())}")


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--ocr", type=Path, default=Path("results/ocr-tesseract"))
    a.add_argument("--db", type=Path, default=Path("results/indice.sqlite"))
    a.add_argument("--buscar")
    args = a.parse_args()
    buscar(args.db, args.buscar) if args.buscar else construir(args.ocr, args.db)
