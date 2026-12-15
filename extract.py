"""Generic literal evidence candidates, never inferred historical facts."""
import argparse,json,re
from pathlib import Path
from datetime import date
from schemas.evidence import sha256_bytes,sha256_text
from scrapers.base import IngestedDocument
from ocr.engine import PageResult,denied_marker

TOKEN=re.compile(r'(?<!\w)\d+(?:[.,:/-]\d+)*(?!\w)')
ISO=re.compile(r'\d{4}-\d{2}-\d{2}')
def classify(token):
    if ISO.fullmatch(token):
        try: return {'kind':'date','value':date.fromisoformat(token).isoformat()}
        except ValueError: return {'kind':'ambiguous','value':None}
    if re.fullmatch(r'\d{4}',token) and 1800<=int(token)<=2100: return {'kind':'year_or_number','value':None}
    if re.fullmatch(r'\d+',token) and len(token)<=18: return {'kind':'integer','value':int(token)}
    # Separators, ranges, decimal and locale ambiguity are not silently resolved.
    return {'kind':'ambiguous','value':None}

def extract(pdf:bytes,ocr:bytes):
    import fitz
    data=json.loads(ocr); source=IngestedDocument.model_validate(data['source']); h=sha256_bytes(pdf)
    if source.artifact.sha256!=h or source.artifact.size_bytes!=len(pdf): raise ValueError('PDF mismatch')
    with fitz.open(stream=pdf,filetype='pdf') as doc: count=len(doc)
    pages=[PageResult.model_validate(p) for p in data['pages']]; seen=set(); claims=[]; abstentions=[]
    for p in pages:
        if p.page in seen or p.page>count: raise ValueError('Invalid page identity')
        seen.add(p.page)
        if p.regions or p.native is not None or p.ocr is None or p.ocr.method!='tesseract' or p.status!='needs_review' or denied_marker(p.ocr.text):
            abstentions.append({'page':p.page,'reason':'unavailable_or_sensitive_layer'}); continue
        t=p.ocr.text
        if not t.strip(): abstentions.append({'page':p.page,'reason':'empty'}); continue
        for m in re.finditer(r'\S(?:.*?\S)?(?=\n\s*\n|\Z)',t,re.S):
            q=m.group(); tokens=[dict(raw=n.group(),start=m.start()+n.start(),end=m.start()+n.end(),**classify(n.group())) for n in TOKEN.finditer(q)]
            if len(q)<40 or not tokens: continue
            e=dict(page=p.page,start=m.start(),end=m.end(),text=q,page_sha256=sha256_text(t))
            claims.append(dict(claim_id='q-'+sha256_text(h+str(p.page)+':'+str(m.start()))[:24],statement_es=q,attribution='Documento '+source.source.doc_id+'; voz interna no determinada',assertion_type='literal_candidate',evidence=[e],tokens=tokens,semantic_status='abstain',reason='layout_and_attribution_unverified'))
    return dict(doc_id=source.source.doc_id,pdf_sha256=h,ocr_sha256=sha256_bytes(ocr),pages=sorted(seen),claims=claims,abstentions=abstentions,verification_status='ai_draft',publication_allowed=False)

def validate(draft,pdf,ocr):
    if draft!=extract(pdf,ocr): raise ValueError('Draft differs from evidence contract')

def compare_observations(a,b):
    """Only explicitly reviewed, identically scoped observations can conflict."""
    keys=('entity','metric','period','unit','attribution')
    if any(not isinstance(x.get(k),str) or not x[k].strip() for x in (a,b) for k in keys) or any(a[k]!=b[k] for k in keys): return 'unresolved'
    if any(x.get('scope_reviewed') is not True or type(x.get('value')) is not int for x in (a,b)): return 'unresolved'
    return 'match' if a['value']==b['value'] else 'potential_conflict'

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('pdf',type=Path); p.add_argument('ocr',type=Path); p.add_argument('output',type=Path); a=p.parse_args()
    with a.output.open('x') as f: json.dump(extract(a.pdf.read_bytes(),a.ocr.read_bytes()),f,ensure_ascii=False,indent=2)
