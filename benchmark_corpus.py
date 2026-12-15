#!/usr/bin/env python3
"""Benchmark reproducible de muestra OCR; ejecutar desde raíz del proyecto."""
import argparse,csv,json,hashlib,time,os,subprocess,sys
from pathlib import Path
import cv2 as cv
import numpy as np
import pymupdf
import benchmark_integral_ocr as b

def digest(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def write(p,obj):
    tmp=p.with_suffix('.tmp'); tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)); tmp.replace(p)
def main():
    p=argparse.ArgumentParser(); p.add_argument('--muestra',type=Path,default=Path('muestra_validacion_ocr.csv')); p.add_argument('--salida',type=Path,default=Path('results/ocr-corpus/prueba-001')); a=p.parse_args()
    cv.setNumThreads(2); os.environ['OMP_THREAD_LIMIT']='2'
    import torch,easyocr
    torch.set_num_threads(2); torch.set_num_interop_threads(1)
    sample=list(csv.DictReader(a.muestra.open())); assert len(sample)==77 and len({(r['doc_id'],r['pagina']) for r in sample})==77
    manifest={}
    for m in sorted(Path('data/pdfs').glob('b*/manifest-current.json')):
        for r in json.loads(m.read_text()):
            if r['doc_id'] in manifest: raise ValueError('ID duplicado')
            manifest[r['doc_id']]=(m.parent/'pdfs'/r['filename'],r['sha256'],m.parent.name)
    checked={}
    for r in sample:
        pdf,h,lote=manifest[r['doc_id']]; assert lote==r['lote']
        if pdf not in checked: checked[pdf]=digest(pdf)
        if checked[pdf]!=h: raise ValueError(f'Hash incorrecto: {pdf}')
        with pymupdf.open(pdf) as d:
            if not 1<=int(r['pagina'])<=len(d): raise ValueError(r)
    meta={'muestra':digest(a.muestra),'script':digest(Path(__file__)),'algoritmos':digest(Path(b.__file__)),'dpi':300,'torch':torch.__version__,'easyocr':easyocr.__version__,'opencv':cv.__version__,'numpy':np.__version__,'pymupdf':pymupdf.VersionBind,'tesseract':subprocess.check_output(['tesseract','--version'],text=True).splitlines()[0],'pesos':{f:digest(Path('models')/f) for f in ['craft_mlt_25k.pth','latin_g2.pth']},'pdfs':{str(k):v for k,v in checked.items()}}
    a.salida.mkdir(parents=True,exist_ok=True); mp=a.salida/'config.json'
    if mp.exists() and json.loads(mp.read_text())!=meta: raise ValueError('Configuración cambió: use otra salida')
    write(mp,meta)
    reader=easyocr.Reader(['en','es'],gpu=False,model_storage_directory='models',download_enabled=False)
    allrows=[]
    def tess(path,psm):
        return subprocess.run(['tesseract',str(path),'stdout','-l','eng+spa','--dpi','300','--psm',str(psm)],capture_output=True,text=True,timeout=120,check=True).stdout
    for i,r in enumerate(sample,1):
        folder=a.salida/r['doc_id']/f"p{int(r['pagina']):04d}"; folder.mkdir(parents=True,exist_ok=True); result=folder/'resultado.json'
        rows=[]
        if result.exists(): rows=json.loads(result.read_text())['resultados']
        done={x['modo'] for x in rows if x['estado']=='ok'}
        modes=['mediana_tess3','mediana_tess11','rectificada_tess7','rectificada_easy','original_easy']
        if set(modes)<=done:
            allrows.extend(rows); print(f'{i}/77 omitida (completa)',flush=True); continue
        try:
            pdf,h,_=manifest[r['doc_id']]
            with pymupdf.open(pdf) as d:
                pix=d[int(r['pagina'])-1].get_pixmap(dpi=300,colorspace=pymupdf.csGRAY,alpha=False); raw=np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width).copy()
            binary=raw if np.all((raw==0)|(raw==255)) else cv.threshold(raw,0,255,cv.THRESH_BINARY|cv.THRESH_OTSU)[1]
            vs,height=b.variants(binary); rect,angle,matrix=b.deskew(vs['area_25'],height); boxes=b.lines(rect,height)
            b.save(folder/'original.png',raw); b.save(folder/'mediana.png',vs['mediana']); b.save(folder/'rectificada.png',rect)
            audit=cv.cvtColor(rect,cv.COLOR_GRAY2BGR); crops=[]
            for j,(x0,y0,x1,y1) in enumerate(boxes):
                crop=cv.copyMakeBorder(rect[y0:y1,x0:x1],12,12,12,12,cv.BORDER_CONSTANT,value=255); f=folder/f'linea_{j:04d}.png'; b.save(f,crop); crops.append((f,crop)); cv.rectangle(audit,(x0,y0),(x1,y1),(0,0,255),2)
            b.save(folder/'segmentacion.png',audit); write(folder/'geometria.json',{'altura':height,'angulo':angle,'matriz':matrix,'cajas':boxes,'espacio':'rectificada','tinta_eliminada':int(np.sum((binary==0)&(vs['area_25']==255)))})
            def easy(im,line=False):
                v=reader.recognize(im,detail=1) if line else reader.readtext(im,detail=1,paragraph=False,canvas_size=3508)
                return '\n'.join(x[1] for x in v)
            funcs=[lambda:tess(folder/'mediana.png',3),lambda:tess(folder/'mediana.png',11),lambda:'\n'.join(tess(f,7).strip() for f,c in crops),lambda:'\n'.join(easy(c,True) for f,c in crops),lambda:easy(raw)]
            for mode,fn in zip(modes,funcs):
                if mode in done: continue
                start=time.monotonic(); row={'doc_id':r['doc_id'],'pagina':int(r['pagina']),'lote':r['lote'],'modo':mode,'estado':'ok','caracteres':0,'cer':None,'wer':None}
                try:
                    text=fn(); (folder/f'{mode}.txt').write_text(text,encoding='utf-8'); row['caracteres']=len(text); row['alfanumericos']=sum(c.isalnum() for c in text)
                    ref=r.get('referencia_humana','').strip()
                    if ref: row['cer']=b.distance(b.norm(ref),b.norm(text))/max(1,len(b.norm(ref))); row['wer']=b.distance(b.norm(ref).split(),b.norm(text).split())/max(1,len(b.norm(ref).split()))
                except Exception as e: row.update(estado='error',error=str(e))
                row['segundos']=round(time.monotonic()-start,3); rows=[x for x in rows if x['modo']!=mode]+[row]; write(result,{'resultados':rows}); print(f'{i}/77 {mode}: {row["estado"]} {row["caracteres"]}',flush=True)
            if all(x in {v['modo'] for v in rows if v['estado']=='ok'} for x in ['rectificada_tess7','rectificada_easy']):
                u,v=[b.norm((folder/f'{x}.txt').read_text()) for x in ['rectificada_tess7','rectificada_easy']]; write(folder/'comparacion.json',{'similitud':1-b.distance(u,v)/max(1,len(u),len(v)) if u or v else None})
        except Exception as e:
            write(folder/'error_pagina.json',{'error':str(e)}); print(f'{i}/77 ERROR {e}',flush=True)
        allrows.extend(rows)
        fields=['doc_id','pagina','lote','modo','estado','caracteres','alfanumericos','segundos','cer','wer','error']; tmp=a.salida/'resultados.tmp'
        with tmp.open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(allrows)
        tmp.replace(a.salida/'resultados.csv')
    write(a.salida/'resumen.json',{'esperadas':385,'ok':sum(x['estado']=='ok' for x in allrows),'errores':sum(x['estado']=='error' for x in allrows),'faltantes':385-len(allrows),'precision':'solo evaluable con referencia humana','resultados':allrows}); print(a.salida,flush=True)
if __name__=='__main__': main()
