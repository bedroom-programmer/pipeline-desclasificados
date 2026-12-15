import argparse,json,time
from pathlib import Path
from config import Settings
from storage import create_storage
from scrapers.base import SourceRecord,ingest_local
from ocr.engine import process
from extract import extract
from evaluate import cell_benchmark,preprocessing_benchmark
from schemas.review import FILES,build,validate_decisions,digest
SOURCES={'63':('nsarchive-19630327-177-10001-10305','33261-document-02-cia-memorandum-cuban-training-latin-american-subversives-secret-45-pp',(19,20)), '83':('cia-snie-19830628-rdp86t00302','28736-document-1-narcotics-annex-document-04-links-between-narcotics-trade-guerrilla',(2,5,9,10)), '92':('nsarchive-19920904-frutera-sevilla','22916-document-01-compania-frutera-de-sevilla',(9,10,11,12))}
def write(path,data): path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
def run(root,out):
    root=Path(root).resolve(); out=Path(out).resolve(); out.mkdir(mode=0o700)
    start=time.monotonic(); inventory=[]
    for key,(doc_id,url,pages) in SOURCES.items():
        settings=Settings(root=out/'private',languages='spa' if key=='92' else 'eng+spa'); storage=create_storage(settings)
        source=SourceRecord(doc_id=doc_id,source_collection='National Security Archive',source_url='https://nsarchive.gwu.edu/document/'+url)
        ingested=ingest_local(source,root/FILES[key],storage,settings)
        results=process(ingested,storage,settings,page_numbers=pages)
        write(out/f'ocr-{key}.json',dict(source=ingested.model_dump(mode='json'),pages=[p.model_dump(mode='json') for p in results]))
        inventory.append(dict(source=ingested.model_dump(mode='json'),pages=list(pages),quarantined=[p.page for p in results if p.regions]))
    drafts=[dict(key=k,draft=extract((root/FILES[k]).read_bytes(),(out/f'ocr-{k}.json').read_bytes())) for k in SOURCES]; write(out/'claims.json',drafts)
    cell_benchmark(root,out/'cells.json'); preprocessing_benchmark(root,out/'cells.json',out/'metrics.json')
    stats=build(root,out/'cells.json',out/'metrics.json',out/'claims.json',out/'ocr-63.json',out/'review')
    report=dict(inventory=inventory,review=stats,elapsed_seconds=time.monotonic()-start,publication_allowed=False); write(out/'report.json',report); return report
def validate(queue_path,decisions_path):
    queue_path=Path(queue_path); queue=json.loads(queue_path.read_bytes())
    for item in queue['items']:
        for key in ('image','context'):
            if key not in item: continue
            name=item[key]
            if len(name)!=68 or not name.endswith('.png') or any(c not in '0123456789abcdef' for c in name[:-4]): raise ValueError('Invalid image name')
            if digest((queue_path.parent/name).read_bytes())!=name[:-4]: raise ValueError('Image integrity failure')
    return validate_decisions(queue,json.loads(Path(decisions_path).read_bytes()))
def main():
    p=argparse.ArgumentParser(); s=p.add_subparsers(dest='command',required=True)
    r=s.add_parser('run'); r.add_argument('pdf_dir'); r.add_argument('output')
    v=s.add_parser('validate'); v.add_argument('queue'); v.add_argument('decisions')
    s.add_parser('publish'); a=p.parse_args()
    if a.command=='publish': p.error('Publication disabled')
    print(json.dumps(run(a.pdf_dir,a.output) if a.command=='run' else validate(a.queue,a.decisions),ensure_ascii=False,indent=2))
if __name__=='__main__': main()
