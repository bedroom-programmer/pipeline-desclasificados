#!/usr/bin/env python3
"""Benchmark experimental, no modifica originales. Coordenadas en imagen de trabajo."""
import argparse, csv, hashlib, json, os, re, subprocess, time
from datetime import datetime
from pathlib import Path
import cv2 as cv
import numpy as np

def save(p, im):
    if not cv.imwrite(str(p), im): raise IOError(p)

def distance(a,b):
    prev=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        cur=[i]
        for j,y in enumerate(b,1): cur.append(min(cur[-1]+1,prev[j]+1,prev[j-1]+(x!=y)))
        prev=cur
    return prev[-1]

def norm(s): return ' '.join(s.split())

def components(im):
    n,l,s,c=cv.connectedComponentsWithStats((im==0).astype('uint8'),8)
    return l,s,c

def variants(im):
    l,s,c=components(im); area=s[:,4].copy(); area[0]=0
    near=cv.dilate((area[l]>=40).astype('uint8'),cv.getStructuringElement(cv.MORPH_ELLIPSE,(11,11)))>0
    protected=np.zeros(len(s),bool); protected[np.unique(l[near & (im==0)])]=True
    out={'original':im}
    for limit in (8,15,25,40):
        rm=(area<=limit)&~protected; rm[0]=False
        v=im.copy(); v[rm[l]]=255; out[f'area_{limit:02}']=v
    good=(s[:,3]>=12)&(s[:,3]<=100)&(s[:,2]>=3)&(s[:,2]<=100)&(area>=40)
    h=float(np.median(s[good,3])) if good.any() else 25.
    limit=max(3,round(h*h*.045)); radius=max(2,round(h*.18))
    near=cv.dilate((area[l]>=max(20,round(h*h*.10))).astype('uint8'),cv.getStructuringElement(cv.MORPH_ELLIPSE,(2*radius+1,2*radius+1)))>0
    prot=np.zeros(len(s),bool); prot[np.unique(l[near & (im==0)])]=True
    rm=(area<=limit)&~prot; rm[0]=False
    v=im.copy(); v[rm[l]]=255; out['adaptativa']=v
    out['mediana']=cv.medianBlur(im,3)
    opened=cv.morphologyEx(255-im,cv.MORPH_OPEN,cv.getStructuringElement(cv.MORPH_CROSS,(3,3)))
    out['apertura_selectiva']=np.where((out['area_15']==0)&((opened>0)|protected[l]),0,255).astype('uint8')
    return out,h

def deskew(im,h):
    # Estimate small skew using horizontal projection; reject weak improvement.
    mask=(im==0).astype('uint8'); H,W=mask.shape
    mask=mask[round(H*.05):round(H*.95),round(W*.05):round(W*.95)]
    mask=cv.resize(mask,None,fx=.5,fy=.5,interpolation=cv.INTER_AREA)
    def score(a):
        M=cv.getRotationMatrix2D((mask.shape[1]/2,mask.shape[0]/2),a,1)
        p=cv.warpAffine(mask.astype('float32'),M,(mask.shape[1],mask.shape[0])).sum(1)
        return float(np.var(p))
    angles=np.arange(-3,3.01,.25); scores=[score(a) for a in angles]; a=float(angles[np.argmax(scores)])
    if max(scores)<score(0)*1.05 or abs(a)==3: a=0.
    M=cv.getRotationMatrix2D((W/2,H/2),a,1)
    return cv.warpAffine(im,M,(W,H),flags=cv.INTER_NEAREST,borderValue=255),a,M.tolist()

def lines(im,h):
    l,s,c=components(im); H,W=im.shape
    good=(s[:,3]>=max(5,h*.35))&(s[:,3]<=h*2.3)&(s[:,2]>=2)&(s[:,2]<=h*4)&(s[:,4]>=max(8,h*.6)); good[0]=False
    mask=good[l].astype('uint8'); p=mask.sum(1).astype('float32')
    p=np.convolve(p,np.ones(max(1,round(h*.2)))/max(1,round(h*.2)),mode='same')
    active=p>=max(3,h*.35,float(np.percentile(p,95))*.10)
    edges=np.flatnonzero(np.diff(np.r_[False,active,False].astype('int8')))
    boxes=[]
    for y0,y1 in zip(edges[::2],edges[1::2]):
        if y1-y0<max(3,h*.2): continue
        pad=round(h*.22); y0=max(0,y0-pad); y1=min(H,y1+pad)
        xs=np.where(mask[y0:y1].any(0))[0]
        if len(xs)<max(5,h*.3): continue
        boxes.append([max(0,int(xs[0])-round(h)),int(y0),min(W,int(xs[-1])+round(h)+1),int(y1)])
    return boxes

def main():
    p=argparse.ArgumentParser(); p.add_argument('imagen',type=Path); p.add_argument('salida',type=Path); p.add_argument('--modelos',default='models'); p.add_argument('--referencia',type=Path); p.add_argument('--sin-easyocr',action='store_true'); p.add_argument('--idiomas',default='eng+spa'); p.add_argument('--dpi',type=int,default=300); a=p.parse_args()
    cv.setNumThreads(2); os.environ['OMP_THREAD_LIMIT']='2'
    raw=cv.imread(str(a.imagen),0)
    if raw is None: raise ValueError('Imagen ilegible')
    out=a.salida/datetime.now().strftime('%Y%m%d-%H%M%S-%f'); out.mkdir(parents=True)
    save(out/'fuente.png',raw)
    binary=raw if np.all((raw==0)|(raw==255)) else cv.threshold(raw,0,255,cv.THRESH_BINARY|cv.THRESH_OTSU)[1]
    vs,h=variants(binary); vs['original']=raw
    vs['area_25_rectificada'],angle,matrix=deskew(vs['area_25'],h)
    ref=norm(a.referencia.read_text(encoding='utf-8')) if a.referencia else None
    rows=[]; errors=[]; texts={}; reader=None
    meta={'fuente':str(a.imagen),'sha256':hashlib.sha256(a.imagen.read_bytes()).hexdigest(),'opencv':cv.__version__,'numpy':np.__version__,'altura_estimada':h,'angulo':angle,'matriz_rectificacion':matrix,'dpi':a.dpi,'idiomas':a.idiomas,'tesseract':subprocess.check_output(['tesseract','--version'],text=True).splitlines()[0]}
    if not a.sin_easyocr:
        import torch,easyocr
        torch.set_num_threads(2); torch.set_num_interop_threads(1)
        reader=easyocr.Reader(['en','es'],gpu=False,model_storage_directory=a.modelos,download_enabled=False)
        meta.update(torch=torch.__version__,easyocr=easyocr.__version__)
    def record(name,mode,fn):
        start=time.perf_counter(); key=f'{name}__{mode}'
        try:
            text,conf=fn(); texts[key]=text; (out/f'{key}.txt').write_text(text,encoding='utf-8')
            row={'variante':name,'modo':mode,'caracteres':len(text),'confianza_media':conf,'segundos':round(time.perf_counter()-start,3),'cer':None,'wer':None}
            if ref is not None:
                t=norm(text); row['cer']=distance(ref,t)/max(1,len(ref)); row['wer']=distance(ref.split(),t.split())/max(1,len(ref.split()))
            rows.append(row); print(key,row['caracteres'],row['segundos'],flush=True)
        except Exception as e: errors.append({'prueba':key,'error':str(e)}); print(key,'ERROR',e,flush=True)
        finally: (out/'avance.json').write_text(json.dumps({'resultados':rows,'errores':errors},indent=2))
    def tess(path,psm):
        r=subprocess.run(['tesseract',str(path),'stdout','-l',a.idiomas,'--dpi',str(a.dpi),'--psm',str(psm)],capture_output=True,text=True,timeout=120)
        if r.returncode: raise RuntimeError(r.stderr)
        return r.stdout,None
    def easy(im,recognize=False):
        r=reader.recognize(im,detail=1) if recognize else reader.readtext(im,detail=1,paragraph=False,canvas_size=3508)
        return '\n'.join(x[1] for x in r),[float(x[2]) for x in r]
    for name,im in vs.items():
        path=out/f'{name}.png'; save(path,im)
        if name not in ('original','area_25_rectificada'):
            overlay=cv.cvtColor(binary,cv.COLOR_GRAY2BGR); overlay[(binary==0)&(im==255)]=(0,0,255); overlay[(binary==255)&(im==0)]=(255,0,0); save(out/f'{name}_auditoria.png',overlay)
        for psm in (3,6,11): record(name,f'tess{psm}',lambda path=path,psm=psm:tess(path,psm))
        if reader:
            def page_easy():
                t,c=easy(im); return t,float(np.mean(c)) if c else None
            record(name,'easy_pagina',page_easy)
        if name not in ('original','area_15','area_25','adaptativa','area_25_rectificada'): continue
        # Original uses cleaned geometry to avoid noise-driven segmentation.
        geom=vs['area_25'] if name=='original' else im
        boxes=lines(geom,h); folder=out/f'{name}_lineas'; folder.mkdir(); audit=cv.cvtColor(im,cv.COLOR_GRAY2BGR); crops=[]
        for i,(x0,y0,x1,y1) in enumerate(boxes):
            crop=cv.copyMakeBorder(im[y0:y1,x0:x1],12,12,12,12,cv.BORDER_CONSTANT,value=255); f=folder/f'{i:04}.png'; save(f,crop); crops.append((f,crop)); cv.rectangle(audit,(x0,y0),(x1,y1),(0,0,255),2)
        save(out/f'{name}_segmentacion.png',audit); (folder/'coordenadas.json').write_text(json.dumps({'espacio':name,'cajas_xyxy':boxes},indent=2))
        def line_tess(): return '\n'.join(tess(f,7)[0].strip() for f,c in crops),None
        record(name,'tess7_lineas',line_tess)
        if reader:
            def line_easy():
                ts=[]; cs=[]
                for f,c in crops:
                    t,v=easy(c,True); ts.append(t); cs.extend(v)
                return '\n'.join(ts),float(np.mean(cs)) if cs else None
            record(name,'easy_lineas',line_easy)
    comparisons=[]
    for name in vs:
        for x,y in [('tess6','easy_pagina'),('tess7_lineas','easy_lineas')]:
            k,j=f'{name}__{x}',f'{name}__{y}'
            if k in texts and j in texts:
                u,v=norm(texts[k]),norm(texts[j]); comparisons.append({'variante':name,'modos':[x,y],'distancia_normalizada':distance(u,v)/max(1,len(u),len(v))})
    with (out/'resultados.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['variante','modo','caracteres','confianza_media','segundos','cer','wer']); w.writeheader(); w.writerows(rows)
    (out/'resumen.json').write_text(json.dumps({'metadata':meta,'resultados':rows,'comparaciones':comparisons,'errores':errors},indent=2)); print('RESULTADOS:',out,flush=True)
if __name__=='__main__': main()
