"""Freeze previously annotated pilot cells; never claim independent ground truth."""
import argparse, hashlib, json
from pathlib import Path
import fitz
from PIL import Image

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def prepare(root, reference, output):
    files={'83':'01.pdf','92':'Document-01-Compania-Frutera-de-Sevilla.pdf','63':'02-19630327-177-10001-10305.pdf'}
    data=json.loads(reference.read_text())
    if {k:sha(root/v) for k,v in files.items()} != data['hashes']: raise ValueError('PDF mismatch')
    output.mkdir(exist_ok=False)
    cases=[]
    for i,c in enumerate(data['cells']):
        with fitz.open(root/files[c['document']]) as d:
            p=d[c['page']-1]; w,h=data['coordinate_basis']; x,y,X,Y=c['number_box']; r=p.rect
            pix=p.get_pixmap(dpi=300,clip=fitz.Rect(x*r.width/w,y*r.height/h,X*r.width/w,Y*r.height/h),colorspace=fitz.csGRAY)
            name=f'cell-{i:03}.png'; path=output/name
            Image.frombytes('L',(pix.width,pix.height),pix.samples).save(path,dpi=(300,300))
        cases.append(dict(id=str(i),image=name,sha256=sha(path),reference=c['reference'],language='eng' if c['document']=='83' else 'spa',document=c['document'],page=c['page'],box=c['number_box']))
    (output/'manifest.json').write_text(json.dumps(cases,indent=2))
    (output/'provenance.json').write_text(json.dumps(dict(reference_sha256=sha(reference),pdf_hashes=data['hashes'],reference_status=data['reference_status'],coordinate_basis=data['coordinate_basis'],dpi=300,independent=False),indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('pdfs',type=Path); p.add_argument('reference',type=Path); p.add_argument('output',type=Path); a=p.parse_args(); prepare(a.pdfs,a.reference,a.output)
