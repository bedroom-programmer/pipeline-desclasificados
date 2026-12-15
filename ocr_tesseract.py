import argparse, concurrent.futures, hashlib, json, os, subprocess, tempfile
from pathlib import Path
import pymupdf

def digest(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def main():
    a=argparse.ArgumentParser(); a.add_argument('--workers',type=int,default=4); a.add_argument('--root',type=Path,default=Path('data/pdfs')); a.add_argument('--out',type=Path,default=Path('results/ocr-tesseract')); a.add_argument('--esperados',type=int,help='Si se indica, falla si el número de documentos difiere'); args=a.parse_args()
    version=subprocess.check_output(['tesseract','--version'],text=True).splitlines()[0]
    langs=subprocess.check_output(['tesseract','--list-langs'],text=True); assert {'eng','spa'} <= set(langs.splitlines())
    args.out.mkdir(parents=True,exist_ok=True); jobs=[]; ids=set()
    for m in sorted(args.root.glob('b*/manifest-current.json')):
        for r in json.loads(m.read_text()):
            p=m.parent/'pdfs'/r['filename']; h=digest(p)
            if h!=r['sha256'] or r['doc_id'] in ids: raise ValueError(f'Integridad: {p}')
            ids.add(r['doc_id'])
            with pymupdf.open(p) as d:
                for i in range(len(d)): jobs.append((p,r['doc_id'],h,i))
    if not jobs: raise ValueError('Sin PDF que procesar')
    if args.esperados is not None and len(ids)!=args.esperados: raise ValueError(f'Se esperaban {args.esperados} documentos y hay {len(ids)}')
    def run(job):
        p,id,h,i=job; folder=args.out/id; folder.mkdir(exist_ok=True); target=folder/f'p{i+1:04d}.json'
        meta=dict(doc_id=id,pagina=i+1,sha256=h,motor=version,dpi=300,idiomas='eng+spa',psm=3)
        if target.exists():
            old=json.loads(target.read_text());
            if all(old.get(k)==v for k,v in meta.items()) and old.get('estado')=='ok': return old
        import time
        start=time.monotonic()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                img=Path(tmp)/'page.png'
                with pymupdf.open(p) as d: d[i].get_pixmap(dpi=300,colorspace=pymupdf.csGRAY,alpha=False).save(img)
                env=dict(os.environ,OMP_THREAD_LIMIT='1')
                result=subprocess.run(['tesseract',str(img),'stdout','-l','eng+spa','--psm','3'],capture_output=True,text=True,timeout=300,env=env,check=True)
                meta.update(estado='ok',texto=result.stdout,caracteres=sum(c.isalnum() for c in result.stdout),advertencias=result.stderr)
        except Exception as e: meta.update(estado='error',error=str(e))
        meta['segundos']=round(time.monotonic()-start,2)
        tmp=target.with_suffix('.tmp'); tmp.write_text(json.dumps(meta,ensure_ascii=False,indent=2)); tmp.replace(target); return meta
    rows=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        for n,r in enumerate(pool.map(run,jobs),1):
            rows.append(r)
            if n%20==0 or n==len(jobs): print(f'{n}/{len(jobs)}',flush=True)
    summary=dict(documentos=len(ids),paginas=len(rows),ok=sum(r['estado']=='ok' for r in rows),errores=[{k:r[k] for k in ('doc_id','pagina','error')} for r in rows if r['estado']=='error'],texto_escaso=sum(r.get('caracteres',40)<40 for r in rows),motor=version,dpi=300,idiomas='eng+spa',precision='no evaluada')
    (args.out/'resumen.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)); print(json.dumps(summary,ensure_ascii=False,indent=2))
    return int(bool(summary['errores']))
if __name__=='__main__': raise SystemExit(main())
