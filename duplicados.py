"""Detecta documentos casi duplicados (mismo contenido, distinto archivo) usando el índice.

Uso:  python duplicados.py [--umbral 0.6] [--out results/duplicados.csv]

La deduplicación por SHA-256 solo une archivos idénticos byte a byte. Un mismo
documento escaneado o descargado dos veces tiene hash distinto y cuenta doble en
cualquier recuento. Aquí se comparan los conjuntos de palabras (similitud de
Jaccard) y se agrupan los documentos parecidos. Solo informa: no borra ni fusiona.
"""
import argparse, collections, csv, itertools, re, sqlite3
from pathlib import Path


def vocabularios(db: Path) -> dict[str, set[str]]:
    docs: dict[str, set[str]] = collections.defaultdict(set)
    con = sqlite3.connect(db)
    for d, t in con.execute("SELECT doc_id, contenido FROM texto"):
        docs[d].update(re.findall(r"[a-z]{5,}", t.lower()))
    con.close()
    return docs


def grupos(docs: dict[str, set[str]], umbral: float = 0.6, min_palabras: int = 80):
    """(pares con similitud, grupos de documentos casi idénticos con >1 miembro)."""
    pares = []
    for a, b in itertools.combinations(sorted(docs), 2):
        A, B = docs[a], docs[b]
        if min(len(A), len(B)) < min_palabras:
            continue
        j = len(A & B) / len(A | B)
        if j >= umbral:
            pares.append((round(j, 3), a, b))
    padre = {d: d for d in docs}

    def raiz(x):
        while padre[x] != x:
            padre[x] = padre[padre[x]]
            x = padre[x]
        return x

    for _, a, b in pares:
        padre[raiz(a)] = raiz(b)
    miembros = collections.defaultdict(list)
    for d in docs:
        miembros[raiz(d)].append(d)
    return sorted(pares, reverse=True), [sorted(v) for v in miembros.values() if len(v) > 1]


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--db", type=Path, default=Path("results/indice.sqlite"))
    a.add_argument("--umbral", type=float, default=0.6)
    a.add_argument("--out", type=Path, default=Path("results/duplicados.csv"))
    args = a.parse_args()
    docs = vocabularios(args.db)
    pares, gr = grupos(docs, args.umbral)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["similitud", "doc_a", "doc_b"])
        w.writerows(pares)
    distintos = len(docs) - sum(len(g) - 1 for g in gr)
    print(f"{len(docs)} documentos; {len(gr)} grupos de casi duplicados; ~{distintos} documentos distintos. Detalle en {args.out}")
