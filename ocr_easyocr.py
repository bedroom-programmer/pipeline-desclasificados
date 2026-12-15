import argparse, hashlib, json, time
from pathlib import Path
import pymupdf
import easyocr
import torch
import numpy as np

def digest(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def save(p,r):
    tmp=p.with_suffix('.tmp'); tmp.write_text(json.dumps(r,ensure_ascii=False,indent=2)); tmp.replace(p)

def main():
    a=argparse.ArgumentParser(); a.add_argument('--root',type=Path,default=Path('data/pdfs')); a.add_argument('--out',type=Path,default=Path('results/ocr-easyocr')); a.add_argument('--models',type=Path,default=Path('models')); a.add_argument('--limit',type=int); args=a.parse_args()
    jobs=[]; ids=set()
    for m in sorted(args.root.glob('b*/manifest-current.json')):
        for r in json.loads(m.read_text()):
            p=m.parent/'pdfs'/r['filename']; h=digest(p); id=r['doc_id']
            if h!=r['sha256'] or id in ids: raise ValueError(f'Integridad: {p}')
            ids.add(id)
            with pymupdf.open(p) as d:
                jobs.extend((p,id,h,i) for i in range(len(d)))
    if (len(ids),len(jobs))!=(100,862): raise ValueError('Inventario inesperado')
    if not torch.backends.mps.is_available(): raise RuntimeError('MPS no disponible')
    models={p.name:digest(p) for p in sorted(args.models.glob('*.pth'))}
    reader=easyocr.Reader(['en','es'],gpu=True,model_storage_directory=str(args.models),download_enabled=False)
    if str(reader.device)!='mps': raise RuntimeError(f'Dispositivo inesperado: {reader.device}')
    args.out.mkdir(parents=True,exist_ok=True); rows=[]
    selected=jobs[:args.limit] if args.limit is not None else jobs
    for n,(p,id,h,i) in enumerate(selected,1):
        folder=args.out/id; folder.mkdir(exist_ok=True); target=folder/f'p{i+1:04d}.json'
        meta=dict(doc_id=id,pagina=i+1,sha256=h,motor=f'easyocr {easyocr.__version__}',torch=str(torch.__version__),dispositivo=str(reader.device),dpi=300,idiomas='en+es',modelos=models,canvas_size=3508,mag_ratio=1)
        old=json.loads(target.read_text()) if target.exists() else {}
        if old.get('estado')=='ok' and all(old.get(k)==v for k,v in meta.items()): r=old
        else:
            start=time.monotonic(); r=dict(meta)
            try:
                with pymupdf.open(p) as d:
                    pix=d[i].get_pixmap(dpi=300,colorspace=pymupdf.csGRAY,alpha=False)
                    arr=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width)
                fragments=reader.readtext(arr,detail=1,paragraph=False,batch_size=1,workers=0,canvas_size=3508,mag_ratio=1)
                parts=[dict(coordenadas=[[float(x),float(y)] for x,y in box],texto=t,confianza=float(c)) for box,t,c in fragments]
                text='\n'.join(f['texto'] for f in parts)
                r.update(estado='ok',texto=text,caracteres=sum(c.isalnum() for c in text),fragmentos=parts,ancho=pix.width,alto=pix.height)
            except Exception as e: r.update(estado='error',error=str(e))
            r['segundos']=round(time.monotonic()-start,2); save(target,r)
        rows.append(r)
        if n%10==0 or n==len(selected): print(f'{n}/{len(selected)}',flush=True)
    summary=dict(documentos=len(ids),paginas=len(rows),paginas_corpus=len(jobs),ok=sum(r['estado']=='ok' for r in rows),errores=[{k:r[k] for k in ('doc_id','pagina','error')} for r in rows if r['estado']=='error'],texto_escaso=sum(r['estado']=='ok' and r['caracteres']<40 for r in rows),motor=f'easyocr {easyocr.__version__}',dpi=300,dispositivo=str(reader.device),precision='no evaluada')
    save(args.out/('resumen.json' if args.limit is None else 'resumen-prueba.json'),summary); print(json.dumps(summary,ensure_ascii=False,indent=2)); return int(bool(summary['errores']))
if __name__=='__main__': raise SystemExit(main())
