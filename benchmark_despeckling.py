import argparse, hashlib, json
from pathlib import Path
import cv2
import numpy as np

def run(source, output):
    output.mkdir(parents=True, exist_ok=False)
    img=cv2.imread(str(source),cv2.IMREAD_GRAYSCALE)
    if img is None: raise ValueError('Imagen ilegible')
    if not np.all((img==0)|(img==255)): raise ValueError('Se requiere imagen binaria 0/255; no se aplica umbral automáticamente')
    ink=(img==0).astype(np.uint8)
    n, labels, stats, _=cv2.connectedComponentsWithStats(ink, connectivity=8)
    area=stats[:,cv2.CC_STAT_AREA]; area[0]=0
    # Protect pixels near substantial connected structures.
    anchor=(area[labels]>=40).astype(np.uint8)
    near=cv2.dilate(anchor,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(11,11)))>0
    protected=np.zeros(n,dtype=bool); protected[np.unique(labels[near & (ink>0)])]=True
    records=[]
    for limit in (3,8,15,25):
        remove=(area<=limit)&(~protected); remove[0]=False
        mask=remove[labels]; out=img.copy(); out[mask]=255
        name=f'area_{limit:02d}'
        overlay=cv2.cvtColor(img,cv2.COLOR_GRAY2BGR); overlay[mask]=(0,0,255)
        for suffix,data in [('limpia',out),('mascara',mask.astype(np.uint8)*255),('auditoria',overlay)]:
            if not cv2.imwrite(str(output/f'{name}_{suffix}.png'),data): raise IOError(name)
        records.append(dict(variante=name,pixeles_eliminados=int(mask.sum()),porcentaje_tinta_eliminada=round(100*mask.sum()/max(1,ink.sum()),3)))
    cv2.imwrite(str(output/'original.png'),img)
    (output/'resumen.json').write_text(json.dumps(dict(sha256=hashlib.sha256(source.read_bytes()).hexdigest(),opencv=cv2.__version__,ancla_area=40,radio_proteccion=5,resultados=records),indent=2))
    print(json.dumps(records,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('imagen',type=Path); p.add_argument('salida',type=Path); a=p.parse_args(); run(a.imagen,a.salida)
