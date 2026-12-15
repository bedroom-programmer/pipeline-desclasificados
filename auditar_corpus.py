#!/usr/bin/env python3
"""Auditoría local de solo lectura; no descarga ni modifica el corpus."""
import argparse, csv, hashlib, json, re, unicodedata
from pathlib import Path
from collections import Counter
import fitz
from jsonschema import Draft202012Validator


def load(p):
    return json.loads(p.read_text(encoding='utf-8'))


def norm(s):
    return ''.join(c for c in unicodedata.normalize('NFKC', s).casefold() if c.isalnum())


def audit(root, schema, expected):
    errors, warnings = [], []
    counts = Counter()
    def check(ok, message):
        if not ok: errors.append(message)
    def index(items, label):
        out = {}
        for r in items:
            d = r['doc_id']
            check(d not in out, f'{label}: ID duplicado {d}')
            out[d] = r
        return out
    validator = Draft202012Validator(load(schema))
    Draft202012Validator.check_schema(validator.schema)
    records = index(load(root/'consolidated/records.json'), 'consolidado')
    status = load(root/'consolidated/status.json')
    all_ids, selected, hashes, urls, batch_report = set(), {}, {}, {}, {}
    for folder in sorted(root.glob('b[0-9][0-9][0-9]')):
        prefix = f's00-fp-1986-2013-{folder.name}'
        invs = sorted(folder.glob(prefix+'-inventory-v*.csv'))
        if not invs:
            errors.append(f'{folder.name}: sin inventario'); continue
        with invs[-1].open(encoding='utf-8-sig', newline='') as f:
            inv = index(csv.DictReader(f), str(invs[-1]))
        manifest = index(load(folder/'manifest-current.json'), folder.name)
        check(set(inv)==set(manifest), f'{folder.name}: IDs inventario/manifiesto distintos')
        check(not all_ids.intersection(inv), f'{folder.name}: IDs repetidos entre lotes')
        all_ids.update(inv)
        chosen = {}
        for d in sorted(folder.glob(prefix+'-*')):
            m = re.fullmatch(re.escape(prefix)+r'-(draft|complete|records)-v(\d{3})', d.name)
            if not d.is_dir() or not m: continue
            rank = (int(m[2]), m[1]=='complete')
            for p in sorted(d.glob('data/processed/*.json')):
                r = load(p); doc = r.get('doc_id')
                if doc not in inv or doc != p.stem:
                    errors.append(f'Registro huérfano o nombre incorrecto: {p}'); continue
                if doc in chosen and rank == chosen[doc][0]:
                    check(r == chosen[doc][1], f'{doc}: conflicto de igual versión')
                if doc not in chosen or rank > chosen[doc][0]: chosen[doc] = (rank,r)
        check(set(chosen)==set(inv), f'{folder.name}: registros de lote incompletos')
        selected.update({k:v[1] for k,v in chosen.items()})
        ready = 0
        expected_files = set()
        for doc,m in manifest.items():
            check(m.get('status') in ('ready','reused'), f'{doc}: estado PDF inválido')
            name = m['filename']
            if name != doc+'.pdf' or Path(name).name != name:
                errors.append(f'{doc}: nombre PDF inválido'); continue
            expected_files.add(name)
            p = folder/'pdfs'/name
            if not p.is_file(): errors.append(f'{doc}: PDF ausente'); continue
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            check(h == m.get('sha256'), f'{doc}: SHA-256 manifiesto incorrecto')
            if inv.get(doc,{}).get('sha256'):
                check(h == inv[doc]['sha256'].lower(), f'{doc}: SHA-256 inventario incorrecto')
            check(h not in hashes, f'{doc}: PDF duplicado con {hashes.get(h)}')
            hashes[h] = doc
            u = m.get('source_url')
            check(bool(u) and u not in urls, f'{doc}: URL ausente o duplicada')
            urls[u] = doc
            if doc in records:
                check(records[doc].get('source_url') == u, f'{doc}: URL registro/manifiesto distinta')
            try:
                with fitz.open(p) as pdf:
                    check(pdf.is_pdf and pdf.page_count>0, f'{doc}: PDF inválido')
                    counts['pages'] += pdf.page_count
                    ready += 1
                    for q in records.get(doc,{}).get('key_quotes',[]):
                        counts['quotes'] += 1
                        page = q.get('page')
                        if not isinstance(page,int) or not 1<=page<=pdf.page_count:
                            errors.append(f'{doc}: página de cita inválida {page}'); continue
                        needle = norm(q.get('quote_en',''))
                        if needle and needle in norm(pdf[page-1].get_text()):
                            counts['quotes_native_match'] += 1
                        else:
                            warnings.append(f'{doc} p.{page}: cita requiere contraste OCR/visual')
            except Exception as e: errors.append(f'{doc}: lectura PDF: {e}')
        actual_files = {p.name for p in (folder/'pdfs').glob('*.pdf')}
        check(actual_files==expected_files, f'{folder.name}: archivos PDF faltantes o sobrantes')
        batch_report[folder.name] = dict(inventario=len(inv),pdf_listos=ready,json=len(chosen),pendientes=len(set(inv)-set(chosen)))
    for doc,r in records.items():
        for e in validator.iter_errors(r): errors.append(f'{doc}: esquema {list(e.path)}: {e.message}')
    check(set(records)==all_ids, 'IDs consolidado/inventarios distintos')
    check(records==selected, 'Contenido consolidado distinto de registros vigentes de lotes')
    check(len(records)==len(all_ids)==len(hashes)==expected, 'Total esperado no coincide')
    computed = dict(lotes=batch_report,identificados=len(all_ids),pdf_unicos=len(hashes),json=len(records),human_verified=sum(r.get('verification_status')=='human_verified' for r in records.values()),conflictos=[])
    check(status==computed, 'status.json no coincide con auditoría independiente')
    return dict(resultado='ERROR' if errors else 'APROBADO_ESTRUCTURAL', esperado=expected, **computed, metricas=dict(counts), errores=errors, advertencias=warnings, revision_historica='no realizada')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path('data/pdfs'))
    parser.add_argument('--schema',type=Path,required=True)
    parser.add_argument('--expected',type=int,default=100)
    args=parser.parse_args()
    try:
        result=audit(args.root,args.schema,args.expected)
    except Exception as e:
        result={'resultado':'ERROR','errores':[f'Auditoría interrumpida: {e}']}
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(1 if result['resultado']=='ERROR' else 0)
