import json, sys
from pathlib import Path
from dataclasses import asdict
from ocr.quality import compare_reference
from ocr.normalization import propose, preview

def main():
    source=json.loads(Path(sys.argv[1]).read_text()); refs=json.loads(Path(sys.argv[2]).read_text()); out=[]
    for p in source['pages']:
        raw=p['ocr']['text']; ref=refs[str(p['page'])]; proposal=propose(raw)
        # Reference is a visually transcribed excerpt, not a full-page gold standard.
        start=raw.index(ref['ocr_start']); end=raw.rindex(ref['ocr_end'],start)+len(ref['ocr_end']); excerpt=raw[start:end]
        normalized=preview(excerpt,propose(excerpt))
        out.append(dict(page=p['page'],scope=ref['scope'],raw=asdict(compare_reference(ref['text'],excerpt)),normalized=asdict(compare_reference(ref['text'],normalized)),proposal=proposal,preview=preview(raw,proposal)))
    Path(sys.argv[3]).write_text(json.dumps(dict(source=source['source'],reference_status='ai_visual_transcription_unverified',pages=out),ensure_ascii=False,indent=2))



def benchmark(pdf_dir, output):
    import fitz,subprocess,tempfile,os,json,concurrent.futures,re,time
    from collections import Counter
    from pathlib import Path
    root=Path(pdf_dir); cases=[('1963','02-19630327-177-10001-10305.pdf',19,'eng',(.08,.12,.92,.85),['400','100','65','235','37']),('1983','01.pdf',5,'eng',(.63,.355,.71,.54),['1,400','1,000','300','300']),('1992a','Document-01-Compania-Frutera-de-Sevilla.pdf',9,'spa',(.48,.30,.70,.42),['76.350.000','7.000.000','6.512.000','5.000.000','94.862.756']),('1992b','Document-01-Compania-Frutera-de-Sevilla.pdf',11,'spa',(.65,.69,.88,.82),['42.500.000','650.000','20.000.000','13.200.000'])]
    def run(j):
     (name,f,p,lang,b,ref),dpi,psm,region=j; t=time.monotonic()
     with fitz.open(root/f) as doc,tempfile.TemporaryDirectory() as tmp:
      page=doc[p-1]; r=page.rect; clip=fitz.Rect(b[0]*r.width,b[1]*r.height,b[2]*r.width,b[3]*r.height) if region else None; path=tmp+'/p.png'; page.get_pixmap(dpi=dpi,clip=clip,colorspace=fitz.csGRAY).save(path)
      s=subprocess.check_output(['tesseract',path,'stdout','-l',lang,'--psm',str(psm)],stderr=subprocess.DEVNULL,env={**os.environ,'OMP_THREAD_LIMIT':'1'},timeout=60).decode(); tokens=re.findall(r'(?<!\w)\d+(?:[.,]\d+)*(?!\w)',s); return dict(case=name,dpi=dpi,psm=psm,region=region,reference=ref,box=b if region else None,hits=sum((Counter(tokens)&Counter(ref)).values()),total=len(ref),tokens=tokens,seconds=round(time.monotonic()-t,2))
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex: results=list(ex.map(run,[(c,d,p,r) for c in cases for d,p,r in [(300,3,False),(400,3,False),(300,6,True),(400,6,True)]]))
    Path(output).write_text(json.dumps(results,indent=2)); print([(x['case'],x['dpi'],x['region'],x['hits'],x['total']) for x in results])

# Pilot regions in rendered reference pixels (918/919 x 1188).
def cell_benchmark(root, output):
    import fitz, hashlib, subprocess, tempfile, re, os, concurrent.futures
    from pathlib import Path
    files={'83':'01.pdf','92':'Document-01-Compania-Frutera-de-Sevilla.pdf','63':'02-19630327-177-10001-10305.pdf'}
    # Each row: reference label, reference digits, label box, numeric box.
    cases=[]
    def rows(key,page,labels,values,ys,lx,nx):
        for label,value,(y0,y1) in zip(labels,values,ys):
            cases.append((key,page,label,value,(lx[0],y0,lx[1],y1),(nx[0],y0,nx[1],y1)))
    rows('83',5,['FARC','M-19','ELN','EPL'],['1400','1000','300','300'],[(426,477),(480,548),(550,601),(604,651)],(468,566),(580,650))
    rows('92',9,['GRUPOS','HONORARIOS','VIATICOS','EJERCITO','TOTAL'],['76350000','7000000','6512000','5000000','94862756'],[(454,474),(474,489),(489,504),(504,521),(532,554)],(178,475),(478,594))
    rows('92',10,['GUERRILLA','HONORARIOS','VIATICOS','EJERCITO'],['76350','7000','6512','5000'],[(239,285),(290,318),(318,342),(344,374)],(101,169),(751,801))
    rows('92',11,['ELN','CRS','FARC','EJERCITO POPULAR','ESPERANZA','TOTAL'],['42500000','650000','0','20000000','13200000','76350000'],[(920,941),(941,956),(956,972),(972,987),(987,1003),(1009,1035)],(210,660),(674,783))
    rows('92',12,['ELN','CRS','CARABALLO','ESPERANZA','FARC'],['42500','650','20000','13200','0'],[(245,273),(273,300),(301,331),(331,355),(365,400)],(85,155),(760,810))
    def digits(s):
        s=s.strip(); return re.sub(r'[^0-9]','',s) if re.fullmatch(r"[\s$.,'’\-0-9]+",s) and re.search(r'\d',s) else None
    def labelnorm(s): return re.sub(r'[^A-Z0-9]','',s.upper())
    def run(c):
        key,p,label,ref,lb,nb=c
        with fitz.open(Path(root)/files[key]) as d,tempfile.TemporaryDirectory() as tmp:
            page=d[p-1]; r=page.rect
            def read(box,dpi,psm,lang):
                x0,y0,x1,y1=box; clip=fitz.Rect(x0*r.width/918,y0*r.height/1188,x1*r.width/918,y1*r.height/1188); path=tmp+'/cell.png'; page.get_pixmap(dpi=dpi,clip=clip,colorspace=fitz.csGRAY).save(path)
                return subprocess.check_output(['tesseract',path,'stdout','-l',lang,'--psm',str(psm)],stderr=subprocess.DEVNULL,timeout=30,env={**os.environ,'OMP_THREAD_LIMIT':'1'}).decode().strip()
            lang='eng' if key=='83' else 'spa'; text=read(lb,400,6,lang); a=read(nb,300,7,lang); b=read(nb,400,8,lang); da,db=digits(a),digits(b)
            return dict(document=key,page=p,label_reference=label,reference=ref,label_box=lb,number_box=nb,label_ocr=text,readings=[a,b],digits=[da,db],agreement=da is not None and da==db,correct_a=da==ref,correct_b=db==ref,label_match=labelnorm(label) in labelnorm(text),publication=False)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex: results=list(ex.map(run,cases))
    hashes={k:hashlib.sha256((Path(root)/v).read_bytes()).hexdigest() for k,v in files.items()}
    Path(output).write_text(json.dumps(dict(hashes=hashes,cells=results,reference_status='ai_visual_unverified',coordinate_basis=[918,1188]),indent=2,ensure_ascii=False))


def arithmetic_check(parts, total):
    """No imputation: missing or disputed cells prevent calculation."""
    if total is None or any(x is None for x in parts):
        return {'status':'unresolved'}
    calculated=sum(int(x) for x in parts)
    return {'status':'match' if calculated==int(total) else 'discrepancy','calculated':calculated,'recorded':int(total),'difference':int(total)-calculated}



def preprocessing_benchmark(root, reference_path, output):
    import fitz, hashlib, subprocess, tempfile, os, re, time, concurrent.futures
    from PIL import Image, ImageOps
    root=Path(root); ref=json.loads(Path(reference_path).read_text())
    files={'83':'01.pdf','92':'Document-01-Compania-Frutera-de-Sevilla.pdf','63':'02-19630327-177-10001-10305.pdf'}
    hashes={k:hashlib.sha256((root/v).read_bytes()).hexdigest() for k,v in files.items()}
    if hashes != ref['hashes'] or len(ref['cells']) != 24: raise ValueError('Reference mismatch')
    modes=['baseline','contrast','binary','upscale']
    def run(job):
        i,c,mode=job; start=time.monotonic()
        with fitz.open(root/files[c['document']]) as doc,tempfile.TemporaryDirectory() as tmp:
            p=doc[c['page']-1]; r=p.rect; x0,y0,x1,y1=c['number_box']; w,h=ref['coordinate_basis']
            pix=p.get_pixmap(dpi=300,clip=fitz.Rect(x0*r.width/w,y0*r.height/h,x1*r.width/w,y1*r.height/h),colorspace=fitz.csGRAY)
            im=Image.frombytes('L',(pix.width,pix.height),pix.samples)
            if mode=='contrast': im=ImageOps.autocontrast(im,cutoff=1)
            elif mode=='binary': im=ImageOps.autocontrast(im,cutoff=1).point(lambda x: 255 if x>=160 else 0)
            elif mode=='upscale': im=ImageOps.autocontrast(im,cutoff=1).resize((im.width*2,im.height*2),Image.Resampling.LANCZOS)
            path=Path(tmp)/'cell.png'; im.save(path,dpi=(300,300))
            s=subprocess.check_output(['tesseract',str(path),'stdout','-l','eng' if c['document']=='83' else 'spa','--psm','7'],stderr=subprocess.DEVNULL,timeout=30,env={**os.environ,'OMP_THREAD_LIMIT':'1'}).decode().strip()
        d=re.sub(r'[^0-9]','',s) if re.fullmatch(r"[\s$.,'’\-0-9]+",s) and re.search(r'\d',s) else None
        return dict(cell=i,document=c['document'],page=c['page'],label=c['label_reference'],reference=c['reference'],box=c['number_box'],mode=mode,raw=s,digits=d,correct=d==c['reference'],seconds=round(time.monotonic()-start,4))
    start=time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex: results=list(ex.map(run,[(i,c,m) for i,c in enumerate(ref['cells']) for m in modes]))
    summary={}
    for m in modes:
        rows=[r for r in results if r['mode']==m]; valid=sum(r['digits'] is not None for r in rows); correct=sum(r['correct'] for r in rows)
        summary[m]=dict(correct=correct,valid=valid,wrong_valid=valid-correct,invalid=24-valid,seconds=sum(r['seconds'] for r in rows))
    out=dict(hashes=hashes,reference_sha256=hashlib.sha256(Path(reference_path).read_bytes()).hexdigest(),reference_status=ref['reference_status'],summary=summary,results=results,wall_seconds=time.monotonic()-start,workers=4,multimodal='not_run',tesseract=subprocess.check_output(['tesseract','--version']).decode().splitlines()[0])
    Path(output).write_text(json.dumps(out,indent=2,ensure_ascii=False)); print(summary)

if __name__=='__main__':
    if len(sys.argv)==4 and sys.argv[1]=='--cells': cell_benchmark(*sys.argv[2:])
    elif len(sys.argv)==5 and sys.argv[1]=='--preprocess': preprocessing_benchmark(*sys.argv[2:])
    elif len(sys.argv)==4 and sys.argv[1]=='--benchmark': benchmark(*sys.argv[2:])
    elif len(sys.argv)==4: main()
    else: sys.exit('Usage: evaluate.py [--cells|--benchmark|--preprocess] ...')
