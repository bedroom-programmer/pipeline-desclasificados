"""Inventario de cobertura textual por página; no ejecuta OCR ni modifica fuentes."""
import argparse, collections, csv, hashlib, importlib.util, json, re, shutil, subprocess
from pathlib import Path
import fitz


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', type=Path, default=Path('data/pdfs'))
    ap.add_argument('--output', type=Path, default=Path('results/ocr-cobertura'))
    args = ap.parse_args()
    rows, errors, unmatched = [], [], []
    counts = collections.Counter()
    docs = set()
    for manifest in sorted(args.root.glob('b*/manifest-current.json')):
        batch = manifest.parent
        candidates = collections.defaultdict(list)
        for p in batch.rglob('*.txt'):
            if 'ocr' not in p.relative_to(batch).parts[:-1]:
                continue
            m = re.fullmatch(r'(.+)-(\d+)\.txt', p.name)
            if m:
                candidates[(m[1], int(m[2]))].append(p)
        for record in json.loads(manifest.read_text()):
            doc = record['doc_id']
            if doc in docs:
                errors.append(f'ID duplicado: {doc}')
            docs.add(doc)
            try:
                with fitz.open(batch/'pdfs'/record['filename']) as pdf:
                    for i, page in enumerate(pdf, 1):
                        native = page.get_text()
                        n = sum(c.isalnum() for c in native)
                        images = len(page.get_image_info())
                        files = candidates.pop((doc,i), [])
                        texts = [p.read_text(encoding='utf-8', errors='replace') for p in files]
                        hashes = {hashlib.sha256(t.encode()).hexdigest() for t in texts}
                        ocr = max((sum(c.isalnum() for c in t) for t in texts), default=0)
                        # Umbral exploratorio, no medida de exactitud.
                        native_ok, ocr_ok = n >= 40, ocr >= 40
                        if native_ok and ocr_ok: status = 'ambas_fuentes'
                        elif native_ok: status = 'solo_nativo_suficiente'
                        elif ocr_ok: status = 'solo_txt_suficiente'
                        else: status = 'texto_escaso_o_ausente'
                        counts[status] += 1
                        counts['paginas'] += 1
                        counts['paginas_con_imagen'] += bool(images)
                        counts['paginas_con_txt'] += bool(files)
                        counts['paginas_con_txt_divergente'] += len(hashes)>1
                        counts['paginas_con_imagen_y_texto_nativo'] += bool(images) and native_ok
                        rows.append(dict(lote=batch.name,doc_id=doc,pagina=i,caracteres_nativos=n,imagenes=images,archivos_txt=len(files),max_caracteres_txt=ocr,variantes_txt=len(hashes),estado=status,rutas_txt=' | '.join(str(p) for p in files)))
            except Exception as e:
                errors.append(f'{doc}: {e}')
        unmatched.extend(str(p) for paths in candidates.values() for p in paths)
    engines = {'tesseract': shutil.which('tesseract'), 'easyocr_instalado': importlib.util.find_spec('easyocr') is not None, 'paddleocr_instalado': importlib.util.find_spec('paddleocr') is not None}
    if engines['tesseract']:
        for key, flag in [('version','--version'),('idiomas','--list-langs')]:
            try:
                r = subprocess.run([engines['tesseract'],flag],capture_output=True,text=True,timeout=15)
                engines[key] = r.stdout.strip().splitlines()
            except Exception as e: engines[key] = str(e)
    if len(docs)!=100 or len(rows)!=862: errors.append('Total distinto de la linea base: 100 documentos, 862 paginas')
    args.output.mkdir(parents=True, exist_ok=True)
    if rows:
        with (args.output/'paginas.csv').open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    report=dict(resultado='ERROR' if errors else 'INVENTARIO_COMPLETO',documentos=len(docs),metricas=dict(counts),motores=engines,txt_sin_asociar=unmatched,errores=errors,umbral_exploratorio=40,precision='no evaluada')
    (args.output/'resumen.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return bool(errors)

if __name__=='__main__':
    raise SystemExit(main())
