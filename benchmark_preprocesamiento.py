import argparse, hashlib, json, subprocess, time
from pathlib import Path
import cv2, numpy as np, pymupdf, easyocr, torch, skimage
from skimage.filters import threshold_sauvola

def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def variants(a):
    yield 'v00_original', a, {}
    h,w=a.shape; x,y=round(w*.035),round(h*.025)
    b=a.copy(); b[:y,:]=255; b[-y:,:]=255; b[:,:x]=255; b[:,-x:]=255
    yield 'v01_bordes',b,{'mask_x':x,'mask_y':y}
    m=cv2.medianBlur(b,3)
    yield 'v02_mediana',m,{'median':3}
    yield 'v03_nlm',cv2.fastNlMeansDenoising(b,None,12,7,21),{'h':12,'template':7,'search':21}
    bg=cv2.GaussianBlur(b,(0,0),21)
    n=cv2.divide(b,np.maximum(bg,1),scale=245)
    yield 'v04_fondo',n,{'sigma':21,'scale':245}
    for name,img in [('v05_sauvola',b),('v06_mediana_sauvola',m),('v07_fondo_sauvola',n)]:
        yield name,np.where(img>threshold_sauvola(img,window_size=41,k=.2),255,0).astype('uint8'),{'window':41,'k':.2}

def main():
    p=argparse.ArgumentParser(); p.add_argument('--doc',default='nsarchive-ebb649-19980306'); p.add_argument('--page',type=int,default=17); args=p.parse_args()
    matches=[(m.parent/'pdfs'/r['filename'],r) for m in Path('data/pdfs').glob('b*/manifest-current.json') for r in json.loads(m.read_text()) if r['doc_id']==args.doc]
    if len(matches)!=1: raise ValueError('Documento no identificado de forma única')
    pdf,r=matches[0]; digest=sha(pdf)
    if digest!=r['sha256']: raise ValueError('SHA-256 incorrecto')
    with pymupdf.open(pdf) as d:
        if not 1<=args.page<=len(d): raise ValueError('Página inválida')
        pix=d[args.page-1].get_pixmap(dpi=300,colorspace=pymupdf.csGRAY,alpha=False)
        a=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width)
    out=Path('results/ocr-preprocesamiento')/args.doc/f'p{args.page:04d}'/time.strftime('%Y%m%d-%H%M%S'); out.mkdir(parents=True)
    reader=easyocr.Reader(['en','es'],gpu=True,model_storage_directory='models',download_enabled=False)
    if str(reader.device)!='mps': raise RuntimeError('MPS no disponible')
    meta=dict(doc_id=args.doc,pagina=args.page,sha256=digest,dpi=300,opencv=cv2.__version__,skimage=skimage.__version__,numpy=np.__version__,torch=str(torch.__version__),easyocr=easyocr.__version__,tesseract=subprocess.check_output(['tesseract','--version'],text=True).splitlines()[0],modelos={p.name:sha(p) for p in Path('models').glob('*.pth')},dispositivo=str(reader.device),precision='no evaluada')
    rows=[]
    for name,img,params in variants(a):
        f=out/(name+'.png')
        if not cv2.imwrite(str(f),img): raise IOError(f)
        for engine in ['tesseract_psm3','tesseract_psm6','tesseract_psm11','easyocr']:
            start=time.monotonic(); row=dict(variante=name,motor=engine,parametros=params,imagen_sha256=sha(f))
            try:
                if engine=='easyocr':
                    parts=reader.readtext(img,detail=1,paragraph=False,batch_size=1,workers=0,canvas_size=3508,mag_ratio=1)
                    row['fragmentos']=[dict(coordenadas=[[float(x),float(y)] for x,y in box],texto=t,confianza=float(c)) for box,t,c in parts]; txt='\n'.join(t for _,t,_ in parts)
                else:
                    run=subprocess.run(['tesseract',str(f),'stdout','-l','eng+spa','--psm',engine.split('psm')[1]],capture_output=True,text=True,timeout=300,check=True); txt=run.stdout; row['advertencias']=run.stderr
                row.update(estado='ok',texto=txt,caracteres=sum(c.isalnum() for c in txt))
            except Exception as e: row.update(estado='error',error=str(e))
            row['segundos']=round(time.monotonic()-start,2); rows.append(row)
            (out/f'{name}-{engine}.json').write_text(json.dumps(dict(meta,**row),ensure_ascii=False,indent=2)); print(name,engine,row.get('caracteres',row.get('error')),flush=True)
    summary=dict(meta,resultados=[{k:v for k,v in r.items() if k not in ('texto','fragmentos','advertencias')} for r in rows]); (out/'resumen.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)); print(out)
if __name__=='__main__': main()
