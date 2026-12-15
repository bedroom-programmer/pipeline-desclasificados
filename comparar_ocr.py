import csv,json,re,unicodedata
from pathlib import Path
from difflib import SequenceMatcher
from collections import Counter

def load(root):
    out={}
    for p in sorted(Path(root).glob('*/p*.json')):
        r=json.loads(p.read_text()); k=(r['doc_id'],int(r['pagina']))
        if k in out or r['estado']!='ok': raise ValueError(f'Registro duplicado o fallido: {p}')
        out[k]=r
    return out

def norm(s):
    return ' '.join(re.findall(r'\w+',unicodedata.normalize('NFKC',s).casefold()))

def main():
    t=load('results/ocr-tesseract'); e=load('results/ocr-easyocr')
    with open('results/ocr-cobertura/paginas.csv',newline='') as f:
        base={(r['doc_id'],int(r['pagina'])):r for r in csv.DictReader(f)}
    if set(t)!=set(e) or set(t)!=set(base) or len(t)!=862 or len({k[0] for k in t})!=100: raise ValueError('Inventarios no coinciden')
    rows=[]
    for k in sorted(t):
        a,b=t[k],e[k]; c=base[k]
        if a['sha256']!=b['sha256']: raise ValueError(f'Hash diferente: {k}')
        x,y=norm(a['texto']),norm(b['texto'])
        na,nb=a['caracteres'],b['caracteres']; old=max(int(c['caracteres_nativos']),int(c['max_caracteres_txt']))>=40
        sim=round(SequenceMatcher(None,x.split(),y.split(),autojunk=False).ratio(),4) if x and y else None
        rows.append(dict(doc_id=k[0],pagina=k[1],lote=c['lote'],base_suficiente=old,tesseract=na,easyocr=nb,alguno_suficiente=max(na,nb)>=40,ambos_suficientes=min(na,nb)>=40,similitud_tokens=sim,prioridad='alta' if min(na,nb)<40 or sim is None or sim<0.6 else 'media' if sim<0.85 else 'baja'))
    dest=Path('results/ocr-comparacion'); dest.mkdir(parents=True,exist_ok=True)
    rows.sort(key=lambda r: (r['prioridad']!='alta',r['prioridad']!='media',r['similitud_tokens'] if r['similitud_tokens'] is not None else -1,r['doc_id'],r['pagina']))
    with (dest/'paginas.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    s=dict(paginas=len(rows),ambos_suficientes=sum(r['ambos_suficientes'] for r in rows),alguno_suficiente=sum(r['alguno_suficiente'] for r in rows),ambos_escasos=sum(not r['alguno_suficiente'] for r in rows),solo_tesseract=sum(r['tesseract']>=40>r['easyocr'] for r in rows),solo_easyocr=sum(r['easyocr']>=40>r['tesseract'] for r in rows),base_escasa_recuperada=sum(not r['base_suficiente'] and r['alguno_suficiente'] for r in rows),base_y_ambos_ocr_escasos=sum(not r['base_suficiente'] and not r['alguno_suficiente'] for r in rows),prioridades=dict(Counter(r['prioridad'] for r in rows)),precision='no evaluada; similitud no equivale a CER/WER')
    (dest/'resumen.json').write_text(json.dumps(s,ensure_ascii=False,indent=2)); print(json.dumps(s,ensure_ascii=False,indent=2))
if __name__=='__main__': main()
