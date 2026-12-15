"""Local review queue; no publication authority. Run as python -m schemas.review."""
import argparse, hashlib, json, time, base64, html, re
from pathlib import Path
from datetime import datetime, timezone

def digest(b): return hashlib.sha256(b).hexdigest()
def canonical(x): return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()
def authorize_publication(**kwargs): raise RuntimeError('Publication disabled')
FILES={'63':'02-19630327-177-10001-10305.pdf','83':'01.pdf','92':'Document-01-Compania-Frutera-de-Sevilla.pdf'}
def build(root, cells_path, metrics_path, claims_path, ocr_path, output):
    import fitz
    from extract import extract, validate
    from schemas.evidence import DraftExtraction
    root=Path(root); output=Path(output); output.mkdir(exist_ok=False)
    start=time.monotonic(); cells_bytes=Path(cells_path).read_bytes(); cells=json.loads(cells_bytes); metrics=json.loads(Path(metrics_path).read_bytes()); claims=json.loads(Path(claims_path).read_bytes()); ocr=Path(ocr_path).read_bytes()
    hashes={k:digest((root/f).read_bytes()) for k,f in FILES.items()}
    if hashes!=cells['hashes'] or hashes!=metrics['hashes'] or digest(cells_bytes)!=metrics['reference_sha256']: raise ValueError('Input mismatch')
    
    if isinstance(claims,dict): claims={'63':claims}; ocr_inputs={'63':ocr}
    else: claims={x['key']:x['draft'] for x in claims}; ocr_inputs={k:Path(ocr_path).with_name('ocr-'+k+'.json').read_bytes() for k in claims}
    for k,draft in claims.items(): validate(draft,(root/FILES[k]).read_bytes(),ocr_inputs[k])
    items=[]
    def render(key,page,box=None):
        with fitz.open(root/FILES[key]) as doc:
            p=doc[page-1]; r=p.rect; clip=None
            if box:
                w,h=cells['coordinate_basis']; x,y,X,Y=box; clip=fitz.Rect(x*r.width/w,y*r.height/h,X*r.width/w,Y*r.height/h)
            b=p.get_pixmap(dpi=180 if box else 150,clip=clip).tobytes('png')
        name=digest(b)+'.png'; (output/name).write_bytes(b); return name
    for i,c in enumerate(cells['cells']):
        readings={r['mode']:r['raw'] for r in metrics['results'] if r['cell']==i}
        if set(readings)!={'baseline','contrast','binary','upscale'}: raise ValueError('Missing readings')
        a,b=c['label_box'],c['number_box']; box=[min(a[0],b[0]),min(a[1],b[1]),max(a[2],b[2]),max(a[3],b[3])]
        items.append(dict(id=f'cell-{i:02}',kind='number',document=c['document'],page=c['page'],pdf_sha256=hashes[c['document']],proposal=c['label_ocr']+' | '+readings['binary'],readings=readings,box=box,image=render(c['document'],c['page'],box),context=render(c['document'],c['page'])))
    for k,draft in claims.items():
        for c in draft['claims']:
            e=c['evidence'][0]; items.append(dict(id=c['claim_id'],kind='claim',document=k,page=e['page'],pdf_sha256=hashes[k],proposal=c['statement_es'],evidence=e,attribution=c['attribution'],image=render(k,e['page'])))
    for item in items: item['item_sha256']=digest(canonical(item))
    queue=dict(version='0.9',publication_allowed=False,items=items); queue['queue_sha256']=digest(canonical(queue)); (output/'queue.json').write_bytes(canonical(queue))
    (output/'review.html').write_text(make_html(queue),encoding='utf-8')
    return dict(items=len(items),images=len(list(output.glob('*.png'))),build_seconds=time.monotonic()-start,human_reviews=0,human_seconds=None)

def validate_decisions(queue, decisions):
    if not isinstance(queue, dict) or not isinstance(decisions, dict): raise ValueError('Invalid envelope')
    q=dict(queue); h=q.pop('queue_sha256',None)
    if q.get('publication_allowed') is not False or digest(canonical(q))!=h or decisions.get('queue_sha256')!=h: raise ValueError('Queue mismatch')
    if set(decisions)!={'queue_sha256','decisions'} or not isinstance(decisions['decisions'],list) or not isinstance(q.get('items'),list): raise ValueError('Invalid structure')
    items={}; seen=set()
    for i in q['items']:
        if not isinstance(i,dict) or not isinstance(i.get('id'),str) or not i['id'].strip() or i['id'] in items or i.get('kind') not in ('number','claim'): raise ValueError('Invalid or duplicate item')
        original=dict(i); ih=original.pop('item_sha256',None)
        if digest(canonical(original))!=ih: raise ValueError('Item integrity failure')
        items[i['id']]=i
    for d in decisions['decisions']:
        required={'id','item_sha256','action','reviewer','note','correction'}
        if not isinstance(d,dict) or not required<=set(d) or set(d)-required-{'recorded_at'} or any(not isinstance(v,str) for v in d.values()): raise ValueError('Invalid decision structure')
        i=items.get(d['id'])
        if i is None or d['item_sha256']!=i['item_sha256'] or d['id'] in seen: raise ValueError('Item mismatch or duplicate')
        seen.add(d['id'])
        if d['action'] not in ('approve','correct','reject') or not d['reviewer'].strip() or not d['note'].strip(): raise ValueError('Incomplete decision')
        if d['action']=='correct' and not d['correction'].strip(): raise ValueError('Missing correction')
        if d['action']!='correct' and d['correction'].strip(): raise ValueError('Unexpected correction')
        if i['kind']=='number' and d['action'] in ('approve','correct'):
            value=d['correction'] if d['action']=='correct' else i.get('proposal','')
            if not re.fullmatch(r'[^|\n]+ \| [0-9]+',value): raise ValueError('Use entity | digits; formatted OCR requires explicit correction')
    return dict(reviewed=len(seen),pending=len(items)-len(seen),publication_allowed=False,identity_authenticated=False)

def make_html(queue):
    payload=json.dumps(queue,ensure_ascii=False).replace('<','\\u003c')
    return '''<!doctype html><html lang="es"><meta charset="utf-8"><title>Revisión documental 0.9</title><style>body{font:16px system-ui;max-width:1050px;margin:30px auto;padding:16px}img{max-width:100%;border:1px solid #aaa}textarea,input,select,button{font:inherit;margin:6px;padding:8px}textarea{width:90%}pre{white-space:pre-wrap}button{cursor:pointer}</style><h1>Revisión documental 0.9</h1><p>Uso local. No autoriza publicación. Exporte sus decisiones antes de cerrar.</p><label>Revisor <input id="reviewer"></label><button id="prev">Anterior</button><button id="next">Siguiente</button><button id="export">Exportar decisiones</button><p id="status"></p><h2 id="heading"></h2><pre id="proposal"></pre><img id="image"><p><a id="context" target="_blank">Abrir página completa</a></p><pre id="raw"></pre><select id="action"><option value="">Seleccione decisión</option><option value="approve">Aprobar propuesta</option><option value="correct">Corregir</option><option value="reject">Rechazar</option></select><textarea id="correction" placeholder="Corrección: entidad | dígitos, o afirmación completa"></textarea><textarea id="note" placeholder="Justificación obligatoria"></textarea><button id="save">Registrar decisión</button><script>const q='''+payload+''';let n=0, decisions={};const $=id=>document.getElementById(id);function show(){let i=q.items[n],d=decisions[i.id];$('status').textContent=`${n+1}/${q.items.length} · ${Object.keys(decisions).length} revisados`;$('heading').textContent=`${i.document} · página ${i.page} · ${i.id}`;$('proposal').textContent=i.proposal;$('image').src=i.image;$('context').href=i.context||i.image;$('raw').textContent=JSON.stringify(i.readings||i.evidence,null,2);$('action').value=d?.action||'';$('action').querySelector('[value=approve]').disabled=i.kind==='number'&&!/^[^|\\n]+ \\| [0-9]+$/.test(i.proposal);$('correction').value=d?.correction||'';$('note').value=d?.note||'';} $('prev').onclick=()=>{n=Math.max(0,n-1);show()};$('next').onclick=()=>{n=Math.min(q.items.length-1,n+1);show()};$('save').onclick=()=>{let i=q.items[n],action=$('action').value,correction=$('correction').value.trim(),note=$('note').value.trim(),reviewer=$('reviewer').value.trim();if(!action||!note||!reviewer||(action!=='correct'&&correction)||(action==='correct'&&(!correction||(i.kind==='number'&&!/^.+ \\| [0-9]+$/.test(correction))))){alert('Complete los campos obligatorios');return}decisions[i.id]={id:i.id,item_sha256:i.item_sha256,action,correction,note,reviewer,recorded_at:new Date().toISOString()};show()};$('export').onclick=()=>{let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify({queue_sha256:q.queue_sha256,decisions:Object.values(decisions)},null,2)],{type:'application/json'}));a.download='decisions.json';a.click()};show();</script></html>'''

if __name__=='__main__':
    p=argparse.ArgumentParser(); s=p.add_subparsers(dest='command',required=True); b=s.add_parser('build');
    for k in ('root','cells','metrics','claims','ocr','output'): b.add_argument(k)
    v=s.add_parser('validate'); v.add_argument('queue'); v.add_argument('decisions'); a=p.parse_args()
    if a.command=='build': print(json.dumps(build(a.root,a.cells,a.metrics,a.claims,a.ocr,a.output)))
    else: print(json.dumps(validate_decisions(json.loads(Path(a.queue).read_bytes()),json.loads(Path(a.decisions).read_bytes()))))
