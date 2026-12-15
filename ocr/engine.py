"""Minimal local integration slice. Run only trusted test PDFs outside a sandbox."""
import subprocess,tempfile,csv,io,sys,json,os,signal,re

def parse_tsv(raw):
    # Tesseract TSV is line-delimited; literal quotes are not CSV quoting.
    return [r for r in csv.DictReader(io.StringIO(raw),delimiter="\t",quoting=csv.QUOTE_NONE) if r["level"]=="5" and r.get("text") and r["text"].strip()]
from pathlib import Path
from types import SimpleNamespace
from schemas.evidence import EvidenceModel,BoundingBox
from pydantic import Field
class Quality(EvidenceModel):
    mean_ocr_confidence:float|None=None
class Layer(EvidenceModel):
    method:str
    text:str
    quality:Quality
    reading_order:str='ambiguous'
    warnings:tuple[str,...]=()
    boxes:tuple[BoundingBox,...]=()
class PageResult(EvidenceModel):
    page:int=Field(ge=1)
    status:str
    native:Layer|None=None
    ocr:Layer|None=None
    regions:tuple[str,...]=()
    warnings:tuple[str,...]=()
def denied_marker(text):
    return bool(re.search(r"\bpage\s+denied\b|\bpage\s*\(s\)\s+in\s+document\s+denied\b", text, re.I))

def diagonal_denial(pix, languages, tmp):
    # Candidate only: never infer missing content or certify a page as safe.
    from PIL import Image
    im=Image.frombytes('L',(pix.width,pix.height),pix.samples)
    im.thumbnail((1275,1650))
    w,h=im.size
    im=im.crop((int(w*.15),int(h*.22),int(w*.85),int(h*.8)))
    im=im.rotate(-45,expand=True,fillcolor=255)
    path=Path(tmp)/'diagonal.png'; im.save(path)
    text=subprocess.check_output(['tesseract',str(path),'stdout','-l',languages,'--psm','11'],stderr=subprocess.DEVNULL,timeout=20).decode()
    return denied_marker(text)

def worker(path,dpi,max_pixels,languages,max_pages,selected):
    import fitz
    with fitz.open(path) as doc:
        if doc.needs_pass or not 1<=len(doc)<=max_pages: raise ValueError('PDF rejected')
        if not doc.is_pdf: raise ValueError("Not PDF")
        if selected and any(i>len(doc) for i in selected): raise ValueError("Page out of range")
        for i in selected or range(1,len(doc)+1):
            p=doc[i-1]
            if (p.rect.width*dpi/72+2)*(p.rect.height*dpi/72+2)>max_pixels: raise ValueError('Pixel limit')
            with tempfile.TemporaryDirectory() as tmp:
                image=Path(tmp)/'page.png'; pix=p.get_pixmap(dpi=dpi,colorspace=fitz.csGRAY); pix.save(image)
                out=subprocess.check_output(['tesseract',str(image),'stdout','-l',languages,'--psm','3','tsv'],stderr=subprocess.DEVNULL,timeout=60)
                rows=parse_tsv(out.decode())
                words=[]; boxes=[]; conf=[]; previous=None
                for r in rows:
                    x,y,w,h=(int(r[k]) for k in ('left','top','width','height'))
                    if w<=0 or h<=0: continue
                    boxes.append(BoundingBox(x0=x/pix.width,y0=y/pix.height,x1=min(1,(x+w)/pix.width),y1=min(1,(y+h)/pix.height)))
                    line=tuple(r[k] for k in ('block_num','par_num','line_num'))
                    separator='' if previous is None else (' ' if line==previous else ('\n' if line[:2]==previous[:2] else '\n\n'))
                    words.append(separator+r['text']); previous=line; conf.append(float(r['conf']))
                layer=Layer(method='tesseract',text=''.join(words),quality=Quality(mean_ocr_confidence=sum(conf)/len(conf) if conf else None),boxes=tuple(boxes))
                if denied_marker(layer.text) or (len(words)<80 and diagonal_denial(pix,languages,tmp)):
                    print(PageResult(page=i,status='needs_review',regions=('denied_page_candidate',),warnings=('quarantined_denial_candidate',)).model_dump_json(),flush=True)
                    continue
                native=None  # Do not retain potentially concealed native text in this pilot.
                print(PageResult(page=i,status='needs_review',native=native,ocr=layer,warnings=('layout_not_validated',)).model_dump_json(),flush=True)
def process(ingested,storage,settings,*,page_numbers=None):
    selected=tuple(page_numbers) if page_numbers is not None else ()
    if page_numbers is not None and (not selected or any(type(i) is not int or not 1<=i<=settings.max_pages for i in selected) or len(set(selected))!=len(selected)):
        raise ValueError('Invalid page selection')
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'original.pdf'; storage.export_verified(ingested.artifact,path)
        pages=[]
        # One worker per selected page; legacy all-page mode remains bounded as a group.
        for selection in [(i,) for i in selected] if selected else [()]:
            cmd=[sys.executable,'-m','ocr.engine',str(path),str(settings.dpi),str(settings.max_pixels),settings.languages,str(settings.max_pages),json.dumps(selection)]
            with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True,env={**os.environ,'OMP_THREAD_LIMIT':'1'}) as proc:
                try: out,err=proc.communicate(timeout=settings.page_timeout_seconds)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid,signal.SIGKILL); proc.communicate(); raise
                if proc.returncode: raise subprocess.CalledProcessError(proc.returncode,cmd,output=out,stderr=err)
            batch=[PageResult.model_validate_json(line) for line in out.splitlines()]
            if selection and tuple(p.page for p in batch)!=selection: raise ValueError('Unexpected page output')
            for p in batch: storage.put_bytes(p.model_dump_json().encode())
            pages.extend(batch)
        return pages
if __name__=='__main__':
    import resource
    resource.setrlimit(resource.RLIMIT_AS,(2*1024**3,2*1024**3))
    resource.setrlimit(resource.RLIMIT_CPU,(80,81))
    worker(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]),sys.argv[4],int(sys.argv[5]),json.loads(sys.argv[6]))
