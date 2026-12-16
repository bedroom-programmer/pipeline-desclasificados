"""Revisión humana de registros. No modifica los registros: añade un registro de auditoría.

  python revisar.py pendientes
  python revisar.py ver DOC_ID [--abrir]  # registro + citas en contexto; --abrir muestra las páginas
  python revisar.py verificar DOC_ID --revisor NOMBRE [--nota TEXTO]
  python revisar.py rechazar  DOC_ID --revisor NOMBRE --nota TEXTO

Un registro cuenta como verificado solo si la última decisión es "verificado" y el
hash del registro no ha cambiado desde entonces. No autoriza publicación.
"""
import argparse, difflib, hashlib, json, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

RECORDS = Path("data/pdfs/consolidated/records.json")
FUENTES_OCR = [Path("results/ocr-vision"), Path("results/ocr-avanzado"), Path("results/ocr-tesseract")]
PDFS = Path("data/pdfs")
RENDER = Path("results/revision")
LOG = Path("data/revisiones.jsonl")


def h(rec) -> str:
    return hashlib.sha256(json.dumps(rec, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def cargar(records=RECORDS):
    return {r["doc_id"]: r for r in json.loads(Path(records).read_text(encoding="utf-8"))}


def decisiones(log=LOG):
    ultimas = {}
    if Path(log).exists():
        for linea in Path(log).read_text(encoding="utf-8").splitlines():
            d = json.loads(linea)
            ultimas[d["doc_id"]] = d
    return ultimas


def estado(rec, ultimas) -> str:
    d = ultimas.get(rec["doc_id"])
    if d and d["registro_sha256"] == h(rec):
        return d["decision"]
    return "pendiente_obsoleta" if d else "pendiente"


def registrar(doc_id, decision, revisor, nota="", records=RECORDS, log=LOG):
    if not revisor.strip():
        raise ValueError("Revisor obligatorio")
    recs = cargar(records)
    if doc_id not in recs:
        raise KeyError(f"Documento desconocido: {doc_id}")
    if decision == "rechazado" and not nota.strip():
        raise ValueError("El rechazo requiere nota")
    entrada = dict(doc_id=doc_id, decision=decision, revisor=revisor.strip(), nota=nota,
                   registro_sha256=h(recs[doc_id]), fecha=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    Path(log).parent.mkdir(parents=True, exist_ok=True)
    with Path(log).open("a", encoding="utf-8") as f:
        f.write(json.dumps(entrada, ensure_ascii=False) + "\n")
    return entrada


def _normalizar(texto: str) -> tuple[str, list[int]]:
    """Solo letras y números en minúscula, con la posición original de cada carácter."""
    chars, pos = [], []
    for i, c in enumerate(texto):
        if c.isalnum():
            chars.append(c.lower()); pos.append(i)
        elif chars and chars[-1] != " ":
            chars.append(" "); pos.append(i)
    return "".join(chars), pos


def localizar(cita: str, texto: str, margen: int = 300) -> tuple[float, str]:
    """(proporción de la cita hallada en la página, fragmento con la cita entre >> <<).

    1.0 es coincidencia literal (ignorando puntuación, mayúsculas y saltos de línea).
    """
    q, _ = _normalizar(cita)
    t, pos = _normalizar(texto)
    q = q.strip()
    if not q or not t:
        return 0.0, ""
    i = t.find(q)
    if i >= 0:
        ini, fin, parte = i, i + len(q), 1.0
    else:
        bloque = difflib.SequenceMatcher(None, t, q, autojunk=False).find_longest_match()
        ini = max(0, bloque.a - bloque.b)
        fin = min(len(t), ini + len(q))
        ventana = t[max(0, ini - 30):fin + 30]
        comunes = difflib.SequenceMatcher(None, ventana, q, autojunk=False).get_matching_blocks()
        # bloques de 1-3 letras coinciden por azar y no cuentan
        parte = min(0.99, sum(b.size for b in comunes if b.size >= 4) / len(q))
    a, b = pos[ini], pos[min(fin, len(pos)) - 1] + 1
    fragmento = texto[max(0, a - margen):a] + ">>" + texto[a:b] + "<<" + texto[b:b + margen]
    return round(parte, 2), " ".join(fragmento.split())


def mejor_fuente(doc_id: str, pagina: int, cita: str, fuentes=None) -> tuple[float, str, str]:
    """Busca la cita en cada OCR disponible y devuelve (proporción, fragmento, carpeta)."""
    mejor = (0.0, "", "sin OCR")
    for fuente in fuentes or FUENTES_OCR:
        f = fuente / doc_id / f"p{pagina:04d}.json"
        if not f.exists():
            continue
        parte, frag = localizar(cita, json.loads(f.read_text(encoding="utf-8")).get("texto", ""))
        if mejor[2] == "sin OCR" or parte > mejor[0]:
            mejor = (parte, frag, fuente.name)
    return mejor


def ruta_pdf(doc_id: str, raiz: Path = None) -> Path | None:
    raiz = raiz or PDFS
    for m in sorted(raiz.glob("b*/manifest-current.json")):
        for r in json.loads(m.read_text(encoding="utf-8")):
            if r["doc_id"] == doc_id:
                return m.parent / "pdfs" / r["filename"]
    return None


def abrir(doc_id: str, paginas: list[int]) -> None:
    """Abre como imagen las páginas citadas (o el PDF completo si no hay citas)."""
    pdf = ruta_pdf(doc_id)
    if not pdf or not pdf.exists():
        print(f"No se encontró el PDF de {doc_id} en {PDFS}/")
        return
    rutas = [pdf]
    if paginas:
        import pymupdf
        destino = RENDER / doc_id
        destino.mkdir(parents=True, exist_ok=True)
        rutas = []
        with pymupdf.open(pdf) as doc:
            for n in paginas:
                if 1 <= n <= doc.page_count:
                    img = destino / f"p{n:04d}.png"
                    doc[n - 1].get_pixmap(dpi=150, alpha=False).save(img)
                    rutas.append(img)
    visor = "open" if sys.platform == "darwin" else "xdg-open"
    for r in rutas:
        try:
            subprocess.run([visor, str(r)], check=True)
        except (OSError, subprocess.CalledProcessError):
            print(f"Abrir a mano: {r.resolve()}")


def _cargar_records():
    if not RECORDS.exists():
        sys.exit(f"No existe {RECORDS}. Los registros no van en Git: regenerarlos (generar_registros.py o pipeline.py) o copiarlos ahí.")


def main(argv=None):
    _cargar_records()
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = a.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pendientes")
    ver = sub.add_parser("ver"); ver.add_argument("doc_id")
    ver.add_argument("--abrir", action="store_true", help="abrir las páginas citadas")
    for c in ("verificar", "rechazar"):
        p = sub.add_parser(c); p.add_argument("doc_id"); p.add_argument("--revisor", required=True); p.add_argument("--nota", default="")
    args = a.parse_args(argv)
    recs = cargar(); ult = decisiones()
    if args.cmd == "pendientes":
        n = 0
        for d, r in recs.items():
            e = estado(r, ult)
            if e != "verificado":
                n += 1; print(f"{e:20} {d}  {(r.get('title_es') or r.get('title_original') or '')[:70]}")
        print(f"{n} de {len(recs)} sin verificar")
    elif args.cmd == "ver":
        r = recs[args.doc_id]
        print(json.dumps({k: v for k, v in r.items() if k != "key_quotes"}, ensure_ascii=False, indent=2))
        citas = r.get("key_quotes", [])
        if not citas:
            print("\nEste registro no tiene citas: compare el resumen con el PDF completo.")
        for c in citas:
            texto = c.get("quote_en") or c.get("quote_es")
            parte, frag, fuente = mejor_fuente(args.doc_id, c["page"], texto)
            veredicto = "literal" if parte == 1.0 else "parecida, revisar" if parte >= 0.8 else "NO ENCONTRADA en el OCR, revisar contra la imagen"
            print(f"\n--- Cita p.{c['page']}: {texto}")
            if c.get("quote_es") and c.get("quote_en"):
                print(f"    Traducción: {c['quote_es']}")
            print(f"    Coincidencia: {veredicto} ({parte:.0%}, {fuente})")
            if parte >= 0.5:
                print(f"    Contexto: … {frag} …")
        print(f"\nPDF: {ruta_pdf(args.doc_id) or 'no encontrado'}")
        print("Estado:", estado(r, ult), "| Compárelo con el PDF antes de verificar.")
        if args.abrir:
            abrir(args.doc_id, sorted({c["page"] for c in citas}))
    else:
        e = registrar(args.doc_id, "verificado" if args.cmd == "verificar" else "rechazado", args.revisor, args.nota)
        print(f"{e['decision']}: {e['doc_id']} por {e['revisor']}")


if __name__ == "__main__":
    try: main()
    except (KeyError, ValueError) as e: sys.exit(str(e))
