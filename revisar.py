"""Revisión humana de registros. No modifica los registros: añade un registro de auditoría.

  python revisar.py pendientes
  python revisar.py ver DOC_ID            # registro + texto OCR de las páginas citadas
  python revisar.py verificar DOC_ID --revisor NOMBRE [--nota TEXTO]
  python revisar.py rechazar  DOC_ID --revisor NOMBRE --nota TEXTO

Un registro cuenta como verificado solo si la última decisión es "verificado" y el
hash del registro no ha cambiado desde entonces. No autoriza publicación.
"""
import argparse, hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path

RECORDS = Path("data/pdfs/consolidated/records.json")
OCR = Path("results/ocr-tesseract")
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


def _cargar_records():
    if not RECORDS.exists():
        sys.exit(f"No existe {RECORDS}. Los registros no van en Git: regenerarlos (generar_registros.py o pipeline.py) o copiarlos ahí.")


def main(argv=None):
    _cargar_records()
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = a.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pendientes")
    sub.add_parser("ver").add_argument("doc_id")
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
        for q in r.get("key_quotes", []):
            print(f"\n--- Cita p.{q['page']}: {q.get('quote_en') or q.get('quote_es')}")
            f = OCR / args.doc_id / f"p{q['page']:04d}.json"
            print("    OCR:", " ".join(json.loads(f.read_text())["texto"].split())[:600] if f.exists() else "(sin OCR)")
        print("\nEstado:", estado(r, ult), "| Compárelo con el PDF antes de verificar.")
    else:
        e = registrar(args.doc_id, "verificado" if args.cmd == "verificar" else "rechazado", args.revisor, args.nota)
        print(f"{e['decision']}: {e['doc_id']} por {e['revisor']}")


if __name__ == "__main__":
    try: main()
    except (KeyError, ValueError) as e: sys.exit(str(e))
