"""Conservative extractive proposals; no generative model or native hidden text."""
import re,json,argparse,time,shutil,importlib.util
from pathlib import Path
from extract import extract
from schemas.evidence import sha256_text

# Explicit reporting verbs only; no inferred speaker or translation.
PATTERN=re.compile(r'(?P<cue>\b(?:reported|reports|according to|estimated|estimates|informa|informó|según|estima|estimó)\b)',re.I)
def proposals(draft):
    out=[]
    for c in draft['claims']:
        for e in c['evidence']:
            text=e['text']
            for m in PATTERN.finditer(text):
                out.append(dict(claim_id=c['claim_id'],page=e['page'],quote=text,quote_sha256=sha256_text(text),cue=m.group(),cue_start=e['start']+m.start(),cue_end=e['start']+m.end(),speaker=None,status='abstain',reason='speaker_and_scope_require_review',publication_allowed=False))
    return out

def validate_proposals(items,pdf,ocr):
    if items!=proposals(extract(pdf,ocr)): raise ValueError('Proposal differs from regenerated evidence')

def benchmark():
    # Independent of historical reference labels, but synthetic and authored with the rules.
    cases=[('The report estimated 300 people.',True),('Según el informe, hubo 300 personas.',True),('The report did not estimate 300 people.',False),('The table contains 300 entries.',False),('It was reported that 300 people arrived.',True),('The word reported appears in a glossary.',False),('Se informó de 300 personas.',True),('La cifra es 300.',False)]
    rows=[dict(text=t,expected_cue=y,detected=bool(PATTERN.search(t))) for t,y in cases]
    return dict(rows=rows,correct=sum(r['expected_cue']==r['detected'] for r in rows),total=len(rows),scope='synthetic cue detection only; not semantic accuracy')

def run(root,output):
    start=time.perf_counter(); rows=[]
    for name,ocrname in [('02-19630327-177-10001-10305.pdf','ocr-63.json'),('01.pdf','ocr-83.json'),('Document-01-Compania-Frutera-de-Sevilla.pdf','ocr-92.json')]:
        pdf=(root/name).read_bytes(); ocr=(root/'run-1.0'/ocrname).read_bytes(); d=extract(pdf,ocr); p=proposals(d); validate_proposals(p,pdf,ocr)
        rows.append(dict(file=name,pdf_sha256=d['pdf_sha256'],candidates=len(d['claims']),proposals=p,abstentions=d['abstentions']))
    result=dict(documents=rows,benchmark=benchmark(),availability={x:bool(importlib.util.find_spec(x)) for x in ['torch','transformers','easyocr','paddleocr','cv2','fitz']},executables={x:shutil.which(x) for x in ['tesseract','gocr','ocrad','cuneiform']},elapsed_seconds=time.perf_counter()-start,publication_allowed=False)
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('root',type=Path); p.add_argument('output',type=Path); a=p.parse_args(); run(a.root,a.output)
