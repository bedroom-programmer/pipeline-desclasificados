"""Construye un índice de búsqueda (SQLite FTS5) desde el OCR por página.

Uso:
  python indexar_texto.py [--ocr results/ocr-tesseract] [--db results/indice.sqlite]
  python indexar_texto.py --buscar "paramilitares Urabá" [--db ...]

Cada resultado indica doc_id y página. Las páginas con poco texto se marcan
`revisar=1`: el OCR puede haber fallado (página en blanco, tachada o manuscrita).
El texto es OCR sin verificar; no es transcripción ni evidencia histórica verificada.
"""
import argparse, json, re, sqlite3, sys
from pathlib import Path

MIN_CARACTERES = 40
INDICE_LOCAL = Path("results/indice.sqlite")
DATOS_CONSULTA = Path(__file__).resolve().parent / "data" / "consulta"
INDICE_INCLUIDO = DATOS_CONSULTA / "indice.sqlite"
CATALOGO_INCLUIDO = DATOS_CONSULTA / "fuentes.json"


def indice_para_consulta(db: Path | None) -> Path:
    if db is None:
        db = INDICE_LOCAL if INDICE_LOCAL.is_file() else INDICE_INCLUIDO
    if not db.is_file():
        sys.exit(f"No existe el índice {db}. Crearlo con: python procesar.py (o python indexar_texto.py).")
    return db


def cargar_catalogo(ruta: Path) -> dict[str, str]:
    return json.loads(ruta.read_text(encoding="utf-8"))


def fuentes_de_consulta() -> dict[str, str]:
    return cargar_catalogo(CATALOGO_INCLUIDO) if CATALOGO_INCLUIDO.is_file() else {}


_CONFUSOS = str.maketrans({"z": "2", "o": "0", "5": "0", "s": "0", "b": "8", "i": "1", "l": "1"})


def canon(token: str) -> str | None:
    """Forma canónica tolerante a confusiones típicas del OCR en códigos.

    Solo para tokens con dígitos y letras (p. ej. `271749Z`, `25X1`); los números
    puros y las palabras se comparan exactos. Z->2, O/5/S->0, B->8, I/L->1.
    Devuelve None si el token no es un código.
    """
    t = token.lower()
    if t.isdigit() or t.isalpha() or not t.isalnum():
        # un código leído como solo dígitos (271749Z -> 2717492) se compara por el otro lado
        return None
    return t.translate(_CONFUSOS)


def canon_digitos(token: str) -> str | None:
    """Para un token solo de dígitos: su forma canónica si pudo ser un código mal leído."""
    t = token.lower()
    return t.translate(_CONFUSOS) if t.isdigit() and len(t) >= 5 else None


def tokens_canonicos(texto: str) -> str:
    """Tokens canónicos del texto, para la columna `canon` del índice."""
    out = []
    for t in re.findall(r"[^\W_]+", texto.lower()):
        c = canon(t) or canon_digitos(t)
        if c:
            out.append("k" + c)
    return " ".join(out)


def paginas(fuentes: list[Path]) -> list[Path]:
    """Une varias carpetas de OCR; para cada (documento, página) gana la primera fuente."""
    elegidas = {}
    for fuente in fuentes:
        for p in sorted(fuente.glob("*/p*.json")):
            elegidas.setdefault((p.parent.name, p.name), p)
    return [elegidas[k] for k in sorted(elegidas)]


def construir(ocr, db: Path, *, documentos: set[str] | None = None) -> None:
    fuentes = [ocr] if isinstance(ocr, Path) else list(ocr)
    pages = paginas(fuentes)
    if documentos is not None:
        pages = [p for p in pages if p.parent.name in documentos]
        faltantes = documentos - {p.parent.name for p in pages}
        if faltantes:
            sys.exit(f"Sin OCR para documentos del catálogo: {', '.join(sorted(faltantes))}")
    if not pages:
        sys.exit(f"Sin páginas OCR en {fuentes}")
    db.parent.mkdir(parents=True, exist_ok=True)
    tmp = db.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.execute("CREATE TABLE paginas(doc_id, pagina INT, sha256, caracteres INT, revisar INT, estado, motor, confianza)")
    con.execute("CREATE VIRTUAL TABLE texto USING fts5(doc_id UNINDEXED, pagina UNINDEXED, contenido, canon, tokenize='unicode61 remove_diacritics 2')")
    for p in pages:
        r = json.loads(p.read_text())
        if documentos is not None and r["doc_id"] != p.parent.name:
            sys.exit(f"El identificador en {p} no coincide con su carpeta")
        ok = r.get("estado") == "ok"
        chars = r.get("caracteres", 0) if ok else 0
        revisar = int(not ok or chars < MIN_CARACTERES)
        con.execute("INSERT INTO paginas VALUES(?,?,?,?,?,?,?,?)", (r["doc_id"], r["pagina"], r["sha256"], chars, revisar, r.get("estado"), r.get("motor", "tesseract"), r.get("confianza")))
        if ok:
            con.execute("INSERT INTO texto VALUES(?,?,?,?)", (r["doc_id"], r["pagina"], r["texto"], tokens_canonicos(r["texto"])))
    con.commit()
    n, rev = con.execute("SELECT count(*), sum(revisar) FROM paginas").fetchone()
    con.close()
    tmp.replace(db)
    print(f"{n} páginas indexadas; {rev} marcadas para revisión")


def consulta_fts(consulta: str) -> str:
    """Cada término exacto; si parece un código/número largo, también su forma canónica."""
    partes = []
    for t in consulta.split():
        t = t.replace('"', "")
        c = canon(t) or canon_digitos(t)
        partes.append(f'(contenido:"{t}" OR canon:"k{c}")' if c else f'contenido:"{t}"')
    return " ".join(partes)


def buscar(db: Path, consulta: str, limite: int = 15) -> None:
    con = sqlite3.connect(db)
    q = consulta_fts(consulta)
    fuentes = fuentes_de_consulta()
    for doc, pag, frag in con.execute(
        "SELECT doc_id, pagina, snippet(texto, 2, '[', ']', ' … ', 18) FROM texto WHERE texto MATCH ? ORDER BY rank LIMIT ?",
        (q, limite),
    ):
        print(f"{doc} p.{pag}: {' '.join(frag.split())}")
        if doc in fuentes:
            print(f"    National Security Archive: {fuentes[doc]}#page={pag}")


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--ocr", type=Path, nargs="+", default=[Path("results/ocr-vision"), Path("results/ocr-avanzado"), Path("results/ocr-tesseract")], help="Carpetas de OCR por prioridad (la primera gana)")
    a.add_argument("--db", type=Path, help="ruta del índice SQLite")
    a.add_argument("--catalogo", type=Path, help="indexar solo los doc_id del catálogo JSON")
    a.add_argument("--buscar")
    args = a.parse_args()
    if args.buscar:
        buscar(indice_para_consulta(args.db), args.buscar)
    else:
        documentos = set(cargar_catalogo(args.catalogo)) if args.catalogo else None
        construir(args.ocr, args.db or INDICE_LOCAL, documentos=documentos)
