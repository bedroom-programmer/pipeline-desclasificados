"""Blind-input benchmark: references never passed to the OCR adapter."""
import argparse,json,time,hashlib,tempfile,re
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont,ImageFilter
from ocr.adapters import Tesseract,EasyOCR,External

def score(raw,ref):
    valid=bool(re.fullmatch(r'\d+(?:[.,]\d{3})*',raw))
    return {'valid':valid,'correct':valid and raw.replace(',','').replace('.','')==ref}

def run(engine, cases, root):
    rows=[]
    for case in cases:
        p=root/case['image']
        if hashlib.sha256(p.read_bytes()).hexdigest()!=case['sha256']: raise ValueError('image hash mismatch')
        start=time.perf_counter()
        try: raw=engine.read(p,case['language']); error=None
        except Exception as e: raw=''; error=type(e).__name__
        rows.append(dict(id=case['id'],raw=raw,error=error,seconds=time.perf_counter()-start,**score(raw,case['reference'])))
    return dict(n=len(rows),correct=sum(r['correct'] for r in rows),valid=sum(r['valid'] for r in rows),errors=sum(r['error'] is not None for r in rows),seconds=sum(r['seconds'] for r in rows),rows=rows)

def synthetic(root):
    cases=[]
    for i,ref in enumerate(['1400','650000','0','94862756','300','13200000','20700000','1963']):
        for degraded in (False,True):
            im=Image.new('L',(320,75),255); d=ImageDraw.Draw(im)
            d.text((12,12),ref,font=ImageFont.truetype('DejaVuSansMono.ttf',32),fill=40)
            if degraded: im=im.resize((100,24)).resize((320,75)).filter(ImageFilter.GaussianBlur(2))
            name=f'{i}-{int(degraded)}.png'; p=root/name; im.save(p)
            cases.append(dict(id=name,image=name,reference=ref,language='eng',sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
    return cases

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('output',type=Path); p.add_argument('--engine',choices=['tesseract','easyocr','external'],default='tesseract'); p.add_argument('--model-dir'); p.add_argument('--executable'); p.add_argument('--manifest',type=Path); a=p.parse_args()
    engine=Tesseract() if a.engine=='tesseract' else EasyOCR(a.model_dir) if a.engine=='easyocr' else External(a.executable)
    with tempfile.TemporaryDirectory() as tmp:
        root=a.manifest.parent if a.manifest else Path(tmp); cases=json.loads(a.manifest.read_text()) if a.manifest else synthetic(root)
        result=run(engine,cases,root); result.update(engine=a.engine, corpus='external_manifest' if a.manifest else 'synthetic_not_historical')
        a.output.write_text(json.dumps(result,indent=2))
