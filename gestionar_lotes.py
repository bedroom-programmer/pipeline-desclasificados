#!/usr/bin/env python3
"""Gestor local de lotes FP. Python 3, sin dependencias externas."""
import concurrent.futures,io,os,tempfile,argparse,csv,hashlib,json,re,shutil,sys,time,zipfile
from pathlib import Path
from urllib.request import build_opener,HTTPRedirectHandler,Request
from urllib.parse import urlparse
P='s00-fp-1986-2013-'; LIMIT=100_000_000
PAT=re.compile(r'^'+P+r'(b\d{3})-.+-v\d{3}\.[a-z0-9]+$')
def sha(b):return hashlib.sha256(b).hexdigest()
def check(b):
 if not b.startswith(b'%PDF-') or len(b)>LIMIT:raise ValueError('PDF inválido o demasiado grande')
 return sha(b)
def normalize_url(u):
 u=u.strip()
 m=re.fullmatch(r"\[[^\]]+\]\((https://[^\s()]+)\)",u)
 u=m.group(1) if m else u
 return 'https://'+u[7:] if u.startswith('http://') else u
def urlcheck(u):
 p=urlparse(u)
 if p.scheme!='https' or p.hostname not in {'nsarchive.gwu.edu','nsarchive2.gwu.edu'}:raise ValueError('URL fuera de fuentes autorizadas: '+u)
class Redirect(HTTPRedirectHandler):
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  newurl=normalize_url(newurl);urlcheck(newurl);return super().redirect_request(req,fp,code,msg,headers,newurl)
def fetch(u):
 u=normalize_url(u);urlcheck(u)
 for i in range(3):
  try:
   with build_opener(Redirect()).open(Request(u,headers={'User-Agent':'DesclasificadosCO/1.0'}),timeout=25) as r:
    urlcheck(r.geturl());return r.read(LIMIT+1)
  except OSError as e:
   if getattr(e,'code',0) in (400,401,403,404,410) or i==2:raise
   time.sleep(2**i)
def move(src,dst):
 if src==dst:return
 if dst.exists():
  print('CONSERVADO (destino existente):',src);return
 print('MOVER',src,'->',dst);shutil.move(str(src),str(dst))
def rows(p):
 with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def main():
 a=argparse.ArgumentParser(description=__doc__);a.add_argument('--root',type=Path,default=Path.home()/'Repos/pipeline-desclasificados/data/pdfs');a.add_argument('--inbox',type=Path,default=Path.home()/'Downloads');a.add_argument('--solo-organizar',action='store_true');a.add_argument('--simular',action='store_true');a.add_argument('--sin-descubrir',action='store_true');a.add_argument('--objetivo',type=int,default=100);a.add_argument('--max-paginas',type=int,default=350);a.add_argument('--max-zip-mb',type=int,default=150);args=a.parse_args();root=args.root.expanduser().resolve()
 if args.simular:
  for folder in (root,root.parent,args.inbox):
   if folder.is_dir():
    for p in sorted(folder.iterdir()):
     m=PAT.fullmatch(p.name)
     if m:print(p,'->',root/m[1]/p.name)
  print('Simulación: sin cambios ni descargas');return 0
 root.mkdir(parents=True,exist_ok=True)
 for b in ('b001','b002','consolidated'):(root/b).mkdir(exist_ok=True)
 for folder in (root,root.parent,args.inbox):
  if not folder.is_dir():continue
  for p in sorted(folder.iterdir()):
   m=PAT.fullmatch(p.name)
   if m and p.is_file():
    dst=root/m[1];dst.mkdir(exist_ok=True);move(p,dst/p.name)
 for old,new in [('pdfs-falsos-positivos','pdfs-falsos-positivos'),('pdfs-falsos-positivos.zip',P+'b001-pdfs-v001.zip'),('inventario-falsos-positivos-actualizado.csv',P+'b001-inventory-v001.csv'),('descargar_lote.py','descargar_lote.py')]:
  if (root/old).exists():move(root/old,root/'b001'/new)
 old=root/'b001/inventario-falsos-positivos-actualizado.csv'
 if old.exists():move(old,old.parent/(P+'b001-inventory-v001.csv'))
 import_packages(root,args.inbox)
 if not args.solo_organizar and not args.sin_descubrir:discover(root,args.objetivo,args.max_paginas)
 if args.solo_organizar:return 0
 # Index existing archives, without extracting arbitrary paths.
 batches=sorted(p for p in root.iterdir() if p.is_dir() and re.fullmatch(r'b\d{3}',p.name));index={};cache={}
 for folder in batches:
  for zpath in sorted(folder.glob(P+folder.name+'-pdfs-v*.zip')):
   with zipfile.ZipFile(zpath) as z:
    for info in z.infolist():
     if not info.filename.lower().endswith('.pdf'):continue
     if info.file_size>LIMIT:raise ValueError('PDF demasiado grande en '+str(zpath))
     data=z.read(info);h=check(data);index.setdefault(h,folder.name);cache.setdefault((folder.name,Path(info.filename).name),(zpath,info.filename))
 failed=False
 for folder in batches:
  invs=sorted(folder.glob(P+folder.name+'-inventory-v*.csv'))
  if not invs:print(folder.name,': sin inventario');continue
  inv=invs[-1];rr=rows(inv); ids=set();urls=set();out=folder/'pdfs';out.mkdir(exist_ok=True);results=[];valid=[];seen=set()
  pending={}
  with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
   for r in rr:
    doc=r['doc_id']; original=r.get('filename') or doc+'.pdf'; name=doc+'.pdf'
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]*',doc) or Path(original).name!=original:continue
    if not (out/name).exists() and not cache.get((folder.name,name)) and not cache.get((folder.name,original)) and not any(p.is_file() for p in (folder/'pdfs-falsos-positivos'/original,folder/(P+folder.name+'-pdfs')/original)):
     pending[doc]=pool.submit(fetch,normalize_url(r['source_url']))
  for r in rr:
   doc=r['doc_id'];u=normalize_url(r['source_url']);original=r.get('filename') or doc+'.pdf';name=doc+'.pdf'
   if not re.fullmatch(r'[a-z0-9][a-z0-9_-]*',doc) or Path(original).name!=original or doc in ids or u in urls or (r.get('batch_id') and r['batch_id']!=folder.name):raise ValueError('Inventario inválido: '+doc)
   ids.add(doc);urls.add(u);res=dict(doc_id=doc,filename=name,source_url=u);results.append(res)
   try:
    target=out/name;entry=cache.get((folder.name,name)) or cache.get((folder.name,original));urlcheck(u)
    if target.exists():data=target.read_bytes()
    elif entry:
     with zipfile.ZipFile(entry[0]) as z:data=z.read(entry[1])
    else:
     local=next((p for p in (folder/'pdfs-falsos-positivos'/original,folder/(P+folder.name+'-pdfs')/original) if p.is_file()),None)
     data=local.read_bytes() if local else pending[doc].result() if doc in pending else fetch(u)
    h=check(data);res['sha256']=h
    if r.get('sha256') and r['sha256'].lower()!=h:raise ValueError('Hash no coincide')
    if h in seen or (h in index and index[h]!=folder.name):res.update(status='duplicate',duplicate_batch=index.get(h,folder.name));continue
    if not target.exists():
     with target.open('xb') as f:f.write(data)
    seen.add(h);index[h]=folder.name;res['status']='reused' if entry else 'ready';valid.append(target)
   except Exception as e:res.update(status='failed',error=str(e));failed=True
  # Reuse existing ZIP when PDF hashes match, regardless of filenames.
  expected=sorted(sha(p.read_bytes()) for p in valid);same=False
  for zpath in sorted(folder.glob(P+folder.name+'-pdfs-v*.zip')):
   with zipfile.ZipFile(zpath) as z:
    actual=sorted(sha(z.read(i)) for i in z.infolist() if i.filename.lower().endswith('.pdf'))
   if actual==expected and expected:same=True;print('ZIP existente:',zpath);break
  if not same and valid:
   v=next(i for i in range(1,1000) if not (folder/f'{P}{folder.name}-pdfs-v{i:03}.zip').exists());dest=folder/f'{P}{folder.name}-pdfs-v{v:03}.zip'
   with zipfile.ZipFile(dest,'x',zipfile.ZIP_DEFLATED) as z:
    for p in valid:z.write(p,p.name)
    z.writestr(f'{P}{folder.name}-manifest-v{v:03}.json',json.dumps(results,ensure_ascii=False,indent=2))
   print('ZIP:',dest)
  save_changed(folder/'manifest-current.json',json.dumps(results,ensure_ascii=False,indent=2).encode())
  print(folder.name, len(valid),'PDF listos de',len(rr))
 consolidate(root,args.max_zip_mb)
 return int(failed)

def save_changed(path,data):
 if path.exists() and path.read_bytes()==data:return
 path.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
  f.write(data);tmp=f.name
 os.replace(tmp,path)

def preserve(path,data):
 if path.exists():
  if path.read_bytes()!=data:raise ValueError('Conflicto, no se sobrescribe: '+str(path))
  return
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('xb') as f:f.write(data)

def safe_members(z):
 if sum(i.file_size for i in z.infolist())>2_000_000_000:raise ValueError('ZIP demasiado grande')
 for i in z.infolist():
  p=Path(i.filename)
  if p.is_absolute() or '..' in p.parts or '\\' in i.filename or (i.external_attr>>16)&0o170000==0o120000:raise ValueError('Ruta ZIP insegura')
  if not i.is_dir():yield i

def import_packages(root,inbox):
 # Bundles may contain inventory CSVs or individual result/PDF ZIPs.
 for base in (root,root.parent,inbox):
  if not base.is_dir():continue
  for p in sorted(base.glob(P+'*.zip')):
   if PAT.fullmatch(p.name):continue
   with zipfile.ZipFile(p) as z:
    for i in safe_members(z):
     name=Path(i.filename).name;m=PAT.fullmatch(name)
     if m and (name.endswith('.csv') or name.endswith('.zip')):preserve(root/m[1]/name,z.read(i))
 for folder in sorted(root.glob('b[0-9][0-9][0-9]')):
  for p in sorted(folder.glob(P+'*.zip')):
   if not re.fullmatch(P+folder.name+r'-(draft|complete|records)-v\d{3}\.zip',p.name):continue
   with zipfile.ZipFile(p) as z:
    for i in safe_members(z):
     preserve(folder/p.stem/i.filename,z.read(i))
     name=Path(i.filename).name
     if '/inventory/' in '/'+i.filename and re.fullmatch(P+folder.name+r'-inventory-v\d{3}\.csv',name):
      # Preserve original inventories; result inventory remains inside versioned result.
      if not (folder/name).exists():preserve(folder/name,z.read(i))

def consolidate(root,max_zip_mb=150):
 dest=root/'consolidated';dest.mkdir(exist_ok=True)
 records={};conflicts=[];report={};pdfs={};allids=set()
 for folder in sorted(root.glob('b[0-9][0-9][0-9]')):
  invs=sorted(folder.glob(P+folder.name+'-inventory-v*.csv')); ids={r['doc_id'] for r in rows(invs[-1])} if invs else set();allids.update(ids)
  mf=folder/'manifest-current.json';manifest=json.loads(mf.read_text()) if mf.exists() else []
  ready={r['doc_id']:r for r in manifest if r['status'] in ('ready','reused')}
  chosen={}
  for d in sorted(folder.glob(P+folder.name+'-*')):
   m=re.fullmatch(P+folder.name+r'-(draft|complete|records)-v(\d{3})',d.name)
   if not d.is_dir() or not m:continue
   rank=(int(m[2]),m[1]=='complete')
   for f in d.glob('data/processed/*.json'):
    r=json.loads(f.read_text());doc=r.get('doc_id')
    if doc not in ids or doc!=f.stem:conflicts.append(str(f));continue
    if doc not in chosen or rank>chosen[doc][0]:chosen[doc]=(rank,r)
  for doc,(_,r) in chosen.items():
   if doc in records and records[doc]!=r:conflicts.append(doc);continue
   records[doc]=r
  for doc,r in ready.items():
   p=folder/'pdfs'/r['filename'];h=r['sha256']
   if p.is_file() and sha(p.read_bytes())==h:pdfs.setdefault(h,(folder.name,p,r))
  report[folder.name]={'inventario':len(ids),'pdf_listos':len(ready),'json':len(chosen),'pendientes':len(ids-set(chosen))}
 summary={'lotes':report,'identificados':len(allids),'pdf_unicos':len(pdfs),'json':len(records),'human_verified':sum(r.get('verification_status')=='human_verified' for r in records.values()),'conflictos':conflicts}
 save_changed(dest/'records.json',json.dumps(list(records.values()),ensure_ascii=False,indent=2).encode());save_changed(dest/'status.json',json.dumps(summary,ensure_ascii=False,indent=2).encode())
 # Package only documents without a record; drafts are not treated as verified.
 pending=[(h,b,p,r) for h,(b,p,r) in sorted(pdfs.items()) if r['doc_id'] not in records]
 groups=[];group=[];size=0
 for item in pending:
  n=item[2].stat().st_size
  if group and size+n>max_zip_mb*1_000_000:groups.append(group);group=[];size=0
  group.append(item);size+=n
 if group:groups.append(group)
 for group in groups:
  key=sha(json.dumps([(h,b,r['doc_id']) for h,b,p,r in group]).encode())[:16];out=dest/f'{P}master-pending-{key}.zip'
  if not out.exists():
   with zipfile.ZipFile(out,'x',zipfile.ZIP_DEFLATED) as z:
    for h,b,p,r in group:z.write(p,b+'/'+p.name)
    z.writestr('manifest.json',json.dumps([dict(r,batch_id=b) for h,b,p,r in group],ensure_ascii=False,indent=2))
  print('ZIP maestro:',out)
 print(json.dumps(summary,ensure_ascii=False,indent=2))


# v004: descubrimiento conservador, sin servicios de IA.
from html.parser import HTMLParser
from urllib.parse import urljoin, urldefrag, unquote
import datetime
SEEDS=[f'https://nsarchive2.gwu.edu/NSAEBB/NSAEBB{n}/index.htm' for n in (266,166,259,223,319,327,243)] + [
 'https://nsarchive.gwu.edu/project/colombia-project',
 'https://nsarchive.gwu.edu/briefing-book/colombia/2024-06-21/godfather-colombian-army-intelligence-convicted-palace-justice',
 'https://nsarchive.gwu.edu/briefing-book/colombia/2022-06-28/there-future-if-there-truth-colombias-truth-commission-launches',
 'https://nsarchive.gwu.edu/briefing-book/colombia/2021-10-04/declassified-documents-key-judgment-against-colombian']
DIRECT=re.compile(r'false positives?|body counts?|extrajudicial|summary executions?|falsos positivos|ejecuciones extrajudiciales',re.I)
CONTEXT=re.compile(r'human rights|paramilitar|military justice|military assistance|leahy|army abuses|derechos humanos|counterinsurgency|military intelligence',re.I)
COUNTRY=re.compile(r'colombia|bogot[aá]|colombian',re.I)
class Links(HTMLParser):
 def __init__(self):super().__init__(convert_charrefs=True);self.links=[];self.href=None;self.label=[];self.parts=[];self.offsets=[];self.embeds=[]
 def handle_starttag(self,tag,attrs):
  a=dict(attrs)
  if tag=='a':self.href=a.get('href');self.label=[]
  if tag in ('iframe','embed','object'):
   v=a.get('src') or a.get('data')
   if v:self.embeds.append(v)
 def handle_data(self,data):
  self.parts.append(data)
  if self.href:self.label.append(data)
 def handle_endtag(self,tag):
  if tag=='a' and self.href:self.links.append((self.href,' '.join(self.label)));self.offsets.append(len(self.parts));self.href=None

def parse_date(text):
 for m in re.finditer(r'(?<!\d)(19[89]\d|20[01]\d)[-_/]?(0[1-9]|1[0-2])[-_/]?([0-2]\d|3[01])(?!\d)',text):
  try:return datetime.date(*map(int,m.groups())).isoformat()
  except ValueError:pass
 for m in re.finditer(r'(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+\d{1,2},?\s+(?:19[89]\d|20[01]\d)',text,re.I):
  for fmt in ('%B %d %Y','%b %d %Y'):
   try:return datetime.datetime.strptime(m.group().replace(',','').replace('.',''),fmt).date().isoformat()
   except ValueError:pass
 for m in re.finditer(r'\b(?:19[89]\d|20[01]\d)\s+[A-Za-z]+\s+\d{1,2}\b|\b\d{1,2}\s+[A-Za-z]+\s+(?:19[89]\d|20[01]\d)\b',text):
  for fmt in ('%Y %B %d','%Y %b %d','%d %B %Y','%d %b %Y'):
   try:return datetime.datetime.strptime(m.group(),fmt).date().isoformat()
   except ValueError:pass
 return ''
def page_links(url):
 data=fetch(url);p=Links();p.feed(data.decode('utf-8',errors='replace'));return p

def discover(root,goal,max_pages=350):
 dest=root/'consolidated';dest.mkdir(exist_ok=True);known={};hashes=set();errors=[];candidates={};accepted=[]
 for folder in sorted(root.glob('b[0-9][0-9][0-9]')):
  inv=sorted(folder.glob(P+folder.name+'-inventory-v*.csv'))
  if inv:
   for r in rows(inv[-1]):known[normalize_url(r['source_url'])]=r
  for f in folder.glob('pdfs/*.pdf'):hashes.add(sha(f.read_bytes()))
  for f in folder.glob(P+'*-pdfs-v*.zip'):
   with zipfile.ZipFile(f) as z:
    for i in safe_members(z):
     if i.filename.lower().endswith('.pdf') and i.file_size<=LIMIT:hashes.add(sha(z.read(i)))
 if len(known)>=goal:return
 queue=list(SEEDS);visited=set()
 while queue and len(visited)<max_pages:
  urls=[u for u in dict.fromkeys(queue) if u not in visited][:min(4,max_pages-len(visited))];queue=[u for u in dict.fromkeys(queue) if u not in visited and u not in urls]
  if not urls:break
  visited.update(urls)
  with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
   jobs={u:pool.submit(page_links,u) for u in urls}
   for u,f in jobs.items():
    try:p=f.result()
    except Exception as e:errors.append({'url':u,'error':str(e)});continue
    full=' '.join(p.parts);country=bool(COUNTRY.search(full)) or '/colombia/' in u or 'NSAEBB' in u
    docpage='/document/' in u
    links=list(zip(p.links,p.offsets))+[((v,''),0) for v in p.embeds]
    for (href,label),offset in links:
     v=normalize_url(urldefrag(urljoin(u,href))[0])
     try:urlcheck(v)
     except ValueError:continue
     text=unquote(v)+' '+label
     # Legacy PDF anchors often say only "Document 1"; inspect adjacent metadata.
     nearby=' '.join(p.parts[max(0,offset-3):offset+12])
     if urlparse(v).path.lower().endswith('.pdf'):
      if v in known or not country:continue
      meta=text+' '+(full if docpage else nearby)
      date=parse_date(text) or parse_date(full if docpage else nearby)
      if not date or not '1986'<=date[:4]<='2013':continue
      score=2 if DIRECT.search(meta) else 1 if CONTEXT.search(meta) else 0
      if score:candidates[v]=(score,date,label or nearby[:250],u)
     elif v not in visited and not urlparse(v).query:
      path=urlparse(v).path
      if '/document/' in path and country or '/briefing-book/colombia/' in path or ('NSAEBB' in path and COUNTRY.search(text)) or ('/project/colombia-project' in path):queue.append(v)
    # Follow pagination of the project index, bounded by max_pages.
    if '/project/colombia-project' in u:
     for href,label in p.links:
      v=normalize_url(urldefrag(urljoin(u,href))[0])
      if urlparse(v).hostname=='nsarchive.gwu.edu' and 'page=' in v and '/project/colombia-project' in v:queue.append(v)
 # Only candidates with document-level date and thematic signal enter inventory.
 ordered=sorted(candidates,key=lambda u:(-candidates[u][0],u));batch='b'+str(max([int(p.name[1:]) for p in root.glob('b[0-9][0-9][0-9]')]+[0])+1).zfill(3)
 folder=root/batch;fields=['doc_id','source_collection','source_url','date','agency','filename','sha256','pages','url_status','collection_url','topic_es','status','batch_id','document_url','relevance','archive_pages','original_filename']
 for start in range(0,len(ordered),4):
  if len(known)+len(accepted)>=goal:break
  with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
   jobs={u:pool.submit(fetch,u) for u in ordered[start:start+4]}
   for u,f in jobs.items():
    if len(known)+len(accepted)>=goal:break
    try:
     data=f.result();h=check(data)
     if h in hashes:continue
     score,date,label,source=candidates[u];doc='nsarchive-auto-'+sha(u.encode())[:20];name=doc+'.pdf'
     preserve(folder/'pdfs'/name,data);hashes.add(h)
     accepted.append(dict(doc_id=doc,source_collection='National Security Archive',source_url=u,date=date,filename=name,sha256=h,url_status='downloaded',collection_url=source,topic_es=label,status='pending',batch_id=batch,relevance='candidate_direct' if score==2 else 'candidate_context',original_filename=Path(urlparse(u).path).name))
     buf=io.StringIO();w=csv.DictWriter(buf,fieldnames=fields);w.writeheader();w.writerows(accepted);save_changed(folder/f'{P}{batch}-inventory-v001.csv',buf.getvalue().encode())
    except Exception as e:errors.append({'url':u,'error':str(e)})
 report=dict(objetivo=goal,inventario_previo=len(known),nuevos=len(accepted),faltantes=max(0,goal-len(known)-len(accepted)),paginas_exploradas=len(visited),candidatos=len(candidates),errores=errors,nota='Relevancia preliminar por metadatos; requiere revisión documental')
 save_changed(dest/'discovery.json',json.dumps(report,ensure_ascii=False,indent=2).encode());print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=='__main__':sys.exit(main())
