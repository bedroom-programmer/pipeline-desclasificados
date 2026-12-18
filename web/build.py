"""Prepara los archivos estáticos para GitHub Pages."""

import json
import shutil
import sqlite3
import sys
from pathlib import Path

from indexar_texto import CATALOGO_INCLUIDO, INDICE_INCLUIDO, cargar_catalogo
from preguntar import GLOSARIO, PARASITAS


def construir(destino: Path) -> None:
    web = Path(__file__).resolve().parent
    destino.mkdir(parents=True, exist_ok=True)
    for nombre in ("index.html", "estilos.css", "buscador.js"):
        shutil.copyfile(web / nombre, destino / nombre)
    shutil.copyfile(INDICE_INCLUIDO, destino / "indice.sqlite")

    paquete = web / "node_modules" / "@sqlite.org" / "sqlite-wasm" / "dist"
    sqlite = destino / "sqlite"
    sqlite.mkdir(exist_ok=True)
    for archivo in (paquete / "index.mjs", paquete / "LICENSE.md", *paquete.glob("sqlite3*")):
        shutil.copyfile(archivo, sqlite / archivo.name)

    fuentes = cargar_catalogo(CATALOGO_INCLUIDO)
    with sqlite3.connect(f"{INDICE_INCLUIDO.as_uri()}?mode=ro", uri=True) as db:
        paginas = db.execute("SELECT count(*) FROM texto").fetchone()[0]
        documentos = {doc for (doc,) in db.execute("SELECT DISTINCT doc_id FROM texto")}
    if documentos != fuentes.keys():
        raise ValueError("El catálogo de fuentes y el índice contienen documentos distintos")
    config = dict(paginas=paginas, documentos=len(documentos), fuentes=fuentes,
                  glosario=GLOSARIO, stopwords=sorted(PARASITAS))
    (destino / "config.json").write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    construir(Path(sys.argv[1]))
