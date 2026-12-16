"""Barrido temático: recorre el índice con una lista de temas y escribe un informe con citas.

Uso:  python barrido.py [--por-tema 8] [--out results/barrido_tematico.md]

Cada tema es una o más consultas (`preguntar.py`). El informe da, por tema, cuántos
documentos y páginas coinciden y los pasajes mejor clasificados (máximo 2 por
documento). Es una guía de lectura, no un hallazgo: el texto es OCR sin verificar, y
que una página mencione un tema no significa que afirme algo sobre él. Las
acusaciones son de los autores de cada documento, no hechos establecidos.
El informe es un derivado del corpus: queda en results/ (fuera de Git).
"""
import argparse, collections
from pathlib import Path
import preguntar

TEMAS = {
    "Masacres y ejecuciones": ["masacre", "massacre Mapiripan", "massacre Segovia", "Trujillo killings", "extrajudicial executions"],
    "Paramilitares / autodefensas": ["paramilitares", "autodefensas", "Castano ACCU", "AUC"],
    "Vínculos entre fuerzas armadas y paramilitares": ["military paramilitary collaboration", "army self-defense groups", "military death squads", "military ranchers paramilitary"],
    "Narcotráfico y carteles": ["cartel Medellin", "cartel Cali", "Escobar", "extradicion"],
    "Corrupción y sobornos": ["bribery", "bribes officials", "money laundering", "corruption"],
    "Derechos humanos": ["human rights violations", "desaparecidos", "Procuraduria human rights", "extrajudicial"],
    "Guerrilla": ["FARC", "ELN", "EPL"],
    "Empresas y pagos a grupos armados": ["Chiquita", "Banadex", "payments guerrilla", "extorsion"],
    "Ayuda y política de EE.UU.": ["assistance Colombia military", "DynCorp", "supplemental Colombia funding", "counternarcotics aid human rights"],
    "Operaciones psicológicas y propaganda": ["propaganda", "psychological operations", "black propaganda"],
    "Secuestro": ["kidnapping", "secuestro", "hostages"],
    "Golpe de Estado / riesgo institucional": ["coup", "military coup government"],
}


def barrer(db: Path, por_tema: int) -> str:
    out = ["# Barrido temático del corpus\n",
           "Guía de lectura generada con `barrido.py`. Texto OCR sin verificar; una coincidencia no es una afirmación del documento sobre el tema, y las acusaciones son de los autores de cada documento.\n"]
    for tema, consultas in TEMAS.items():
        paginas = {}
        for c in consultas:
            for r in preguntar.buscar(db, c, 3000, todos=True):
                paginas[(r["doc_id"], r["pagina"])] = r
        docs = collections.Counter(d for d, _ in paginas)
        out.append(f"\n## {tema}\n\n{len(docs)} documentos, {len(paginas)} páginas con coincidencias (consultas: {'; '.join(consultas)}).\n")
        # mejores pasajes: por consulta, hasta 2 por documento
        vistos, usados = collections.Counter(), 0
        for c in consultas:
            for r in preguntar.buscar(db, c, 60, todos=True):
                k = (r["doc_id"], r["pagina"])
                if vistos[r["doc_id"]] >= 2 or k in vistos:
                    continue
                vistos[r["doc_id"]] += 1; vistos[k] += 1; usados += 1
                out.append(f"- `{r['doc_id']}` p.{r['pagina']} ({preguntar.etiqueta(r)}): {r['fragmento']}")
                if usados >= por_tema:
                    break
            if usados >= por_tema:
                break
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--por-tema", type=int, default=8)
    a.add_argument("--out", type=Path, default=Path("results/barrido_tematico.md"))
    a.add_argument("--db", type=Path, default=preguntar.DB)
    args = a.parse_args()
    args.out.write_text(barrer(args.db, args.por_tema))
    print(f"Escrito {args.out}")
