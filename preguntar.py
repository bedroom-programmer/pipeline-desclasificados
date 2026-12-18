"""Hacer preguntas sobre el contenido: devuelve las páginas más relevantes con cita.

Uso:
  python preguntar.py "¿qué dicen los cables sobre paramilitares en Urabá?"
  python preguntar.py "masacre Mapiripán" --max 8 --contexto     # texto completo de las páginas
  python preguntar.py "Castaño" --doc nsarchive-ebb649-19980306  # limitar a un documento

No inventa respuestas: recupera pasajes del OCR con documento y página para que se
lean (o se los pase a un modelo de lenguaje para que redacte con citas). Los textos
están en inglés en su mayoría; la pregunta puede ir en español: se expanden los
términos con un glosario es->en y se buscan por raíz (paramilitar* encuentra
paramilitary y paramilitares). La descarga incluye un índice listo para consultar.
El texto es OCR sin verificar.
"""
import argparse, re, sqlite3, sys, unicodedata
from pathlib import Path

from indexar_texto import INDICE_LOCAL, fuentes_de_consulta, indice_para_consulta

DB = INDICE_LOCAL

PARASITAS = set("""a al algo ante con contra cual cuales cuando de del desde donde dos el ella ellos en entre es esta estan este
esto estos fue fueron ha han hay la las le les lo los mas me mi muy no nos o para pero por que quien quienes se sin sobre son su sus
te tu un una uno unos y ya dice dicen documentos documento cables cable textos texto mencionan menciona hablan habla sido ser
the and for with that this from what which who about are was were has have been into their there they them than then of in on to is it by as at or an""".split())

# glosario es -> en (raíces): los documentos están sobre todo en inglés
GLOSARIO = {
    "paramilitar": ["paramilitary", "self-defense", "autodefensas"], "autodefensa": ["self-defense", "paramilitary"],
    "masacre": ["massacre", "killings"], "asesinato": ["murder", "assassination", "killing"], "desaparecido": ["disappeared", "disappearance"],
    "desaparicion": ["disappearance"], "guerrilla": ["guerrilla", "insurgents"], "militar": ["military", "army"], "ejercito": ["army", "military"],
    "policia": ["police"], "narcotrafico": ["narcotics", "trafficking", "drug"], "narcotraficante": ["trafficker", "narcotics"],
    "droga": ["drug", "narcotics", "cocaine"], "cocaina": ["cocaine"], "soborno": ["bribe", "bribery", "bribes"], "corrupcion": ["corruption", "bribes"],
    "derechos": ["rights"], "humanos": ["human"], "violacion": ["violation", "violations", "abuses"], "secuestro": ["kidnapping", "kidnap", "hostage"],
    "extorsion": ["extortion"], "presidente": ["president"], "gobierno": ["government"], "embajada": ["embassy"], "embajador": ["ambassador"],
    "estados": ["united"], "unidos": ["states"], "ayuda": ["assistance", "aid"], "bananera": ["banana", "banadex", "chiquita"], "finca": ["farm", "ranch"],
    "ganadero": ["rancher", "ranchers"], "terrorista": ["terrorist", "terrorism"], "carcel": ["prison", "jail"], "juez": ["judge", "judges"], "juece": ["judge", "judges"], "fiscal": ["prosecutor", "attorney"],
    "golpe": ["coup"], "propaganda": ["propaganda"], "psicologic": ["psychological", "psyops", "propaganda"], "brigada": ["brigade"], "batallon": ["battalion"],
    "pago": ["payment", "payments", "paid"], "dinero": ["money", "funds"], "lavado": ["laundering", "laundered"], "extradicion": ["extradition", "extraditables"],
}


def sin_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def terminos(pregunta: str) -> list[str]:
    """Palabras de contenido de la pregunta (sin tildes, minúsculas, sin vacías)."""
    palabras = re.findall(r"[\w'-]+", sin_tildes(pregunta).lower())
    return [p for p in palabras if p not in PARASITAS and len(p) > 2]


def raiz(p: str) -> str:
    """Raíz tosca para búsqueda por prefijo (paramilitares -> paramilitar)."""
    return p[:-2] if len(p) >= 8 else p[:-1] if len(p) >= 6 else p


def consulta_fts(pregunta: str, todos: bool = False) -> str | None:
    """Consulta FTS5: cada término OR sus equivalentes en inglés, por prefijo.

    Entre términos distintos es OR (más recuperación); con todos=True es AND (más precisión).
    """
    grupos = []
    for t in terminos(pregunta):
        variantes = {raiz(t)}
        for clave, ingles in GLOSARIO.items():
            if t.startswith(clave[:max(5, len(clave) - 2)]):
                variantes.update(raiz(x) for x in ingles)
        grupos.append(" OR ".join(f'contenido:"{v}"*' if v.isalpha() else f'contenido:"{v}"' for v in sorted(variantes)))
    return (" AND " if todos else " OR ").join(f"({g})" for g in grupos) if grupos else None


def buscar(db: Path, pregunta: str, maximo: int = 10, doc: str | None = None, todos: bool = False) -> list[dict]:
    q = consulta_fts(pregunta, todos)
    if not q:
        return []
    con = sqlite3.connect(db)
    sql = ("SELECT t.doc_id, t.pagina, snippet(texto, 2, '[', ']', ' … ', 24), bm25(texto), p.motor, p.confianza, p.revisar, t.contenido "
           "FROM texto t JOIN paginas p ON p.doc_id = t.doc_id AND p.pagina = t.pagina WHERE texto MATCH ?")
    args: list = [q]
    if doc:
        sql += " AND t.doc_id = ?"
        args.append(doc)
    sql += " ORDER BY bm25(texto) LIMIT ?"
    args.append(maximo)
    filas = con.execute(sql, args).fetchall()
    con.close()
    return [dict(doc_id=d, pagina=p, fragmento=" ".join(f.split()), motor=m, confianza=c, revisar=bool(r), texto=txt)
            for d, p, f, _s, m, c, r, txt in filas]


def etiqueta(r: dict) -> str:
    if r["motor"] == "vision":
        return f"transcripción visual, confianza {r['confianza']}, sin verificar"
    return "OCR Tesseract" + (", poco texto: verificar contra la imagen" if r["revisar"] else "") + ", sin verificar"


def main(argv=None) -> None:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("pregunta")
    a.add_argument("--max", type=int, default=10, help="páginas a mostrar (10)")
    a.add_argument("--doc", help="limitar a un doc_id")
    a.add_argument("--todos", action="store_true", help="exigir todos los términos en la página (más preciso)")
    a.add_argument("--contexto", action="store_true", help="imprimir el texto completo de cada página")
    a.add_argument("--db", type=Path, help="ruta del índice SQLite")
    args = a.parse_args(argv)
    res = buscar(indice_para_consulta(args.db), args.pregunta, args.max, args.doc, args.todos)
    if not res:
        sys.exit("Sin resultados. Probar con otras palabras (los textos están en inglés) o menos términos.")
    fuentes = fuentes_de_consulta()
    print(f"{len(res)} páginas relevantes para: {args.pregunta}\n")
    for i, r in enumerate(res, 1):
        print(f"[{i}] {r['doc_id']}  p.{r['pagina']}  ({etiqueta(r)})")
        if r["doc_id"] in fuentes:
            print(f"    National Security Archive: {fuentes[r['doc_id']]}#page={r['pagina']}")
        if args.contexto:
            print(r["texto"].strip(), end="\n\n")
        else:
            print(f"    {r['fragmento']}\n")


if __name__ == "__main__":
    main()
