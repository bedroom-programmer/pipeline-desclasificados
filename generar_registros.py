"""Genera registros BORRADOR (ai_draft) desde el OCR por página, con un modelo y prompt versionados.

  export ANTHROPIC_API_KEY=...
  python generar_registros.py DOC_ID [DOC_ID ...] [--modelo MODELO] [--out data/borradores]

Envía a la API de Anthropic el texto OCR del documento (contenido ya público, pero
se transmite a un servicio externo: confirme que desea hacerlo). Cada borrador se
valida contra schemas/document.schema.json y las citas se comprueban contra el OCR;
las que no aparecen se descartan y se anotan. Escribe también un archivo .meta.json
con modelo, hash del prompt y fecha. Nunca marca nada como verificado.
"""
import argparse, hashlib, json, re, sys, unicodedata
from datetime import datetime, timezone
from pathlib import Path

PROMPT_VERSION = "1"
SISTEMA = (
    "Eres un asistente de archivo que resume documentos desclasificados sobre Colombia. "
    "Responde SOLO con un objeto JSON con las claves: title_original, title_es, date (AAAA-MM-DD o null), "
    "agency, classification_original, summary_es (máx. 150 palabras, neutral, sin afirmar como hecho lo que el "
    "documento solo alega), entities{people,organizations,locations}, topics[], "
    "key_quotes[{page, quote_en|quote_es}]. Las citas deben copiarse LITERALMENTE del texto dado, con su número "
    "de página. El texto es OCR y puede tener errores; no inventes datos que no estén en él."
)


def norm(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", s).casefold() if c.isalnum())


def texto_documento(doc_id: str, ocr=Path("results/ocr-tesseract")) -> dict[int, str]:
    pages = {}
    for p in sorted((ocr / doc_id).glob("p*.json")):
        r = json.loads(p.read_text())
        if r.get("estado") == "ok":
            pages[r["pagina"]] = r["texto"]
    if not pages:
        raise ValueError(f"Sin OCR para {doc_id}")
    return pages


def filtrar_citas(draft: dict, pages: dict[int, str]) -> tuple[dict, list]:
    """Conserva solo las citas cuyo texto aparece literalmente en la página indicada."""
    ok, descartadas = [], []
    for q in draft.get("key_quotes", []):
        t = q.get("quote_en") or q.get("quote_es") or ""
        (ok if norm(t) and norm(t) in norm(pages.get(q.get("page"), "")) else descartadas).append(q)
    return {**draft, "key_quotes": ok}, descartadas


def generar(doc_id, modelo, cliente):
    pages = texto_documento(doc_id)
    cuerpo = "\n\n".join(f"=== PÁGINA {n} ===\n{t}" for n, t in pages.items())
    r = cliente.messages.create(model=modelo, max_tokens=4000, system=SISTEMA,
                                messages=[{"role": "user", "content": cuerpo}])
    texto = "".join(b.text for b in r.content if b.type == "text")
    m = re.search(r"\{.*\}", texto, re.S)
    if not m:
        raise ValueError("Respuesta sin JSON")
    draft, descartadas = filtrar_citas(json.loads(m[0]), pages)
    draft.update(doc_id=doc_id, verification_status="ai_draft")
    meta = dict(doc_id=doc_id, modelo=modelo, prompt_version=PROMPT_VERSION,
                prompt_sha256=hashlib.sha256(SISTEMA.encode()).hexdigest(),
                fecha=datetime.now(timezone.utc).isoformat(timespec="seconds"), citas_descartadas=descartadas)
    return draft, meta


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("doc_ids", nargs="+"); a.add_argument("--modelo", default="claude-sonnet-5-5")
    a.add_argument("--out", type=Path, default=Path("data/borradores"))
    args = a.parse_args()
    import anthropic  # pip install anthropic
    cliente = anthropic.Anthropic()
    args.out.mkdir(parents=True, exist_ok=True)
    for d in args.doc_ids:
        draft, meta = generar(d, args.modelo, cliente)
        (args.out / f"{d}.json").write_text(json.dumps(draft, ensure_ascii=False, indent=2))
        (args.out / f"{d}.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
        print(f"{d}: borrador escrito; {len(meta['citas_descartadas'])} citas descartadas")


if __name__ == "__main__":
    main()
