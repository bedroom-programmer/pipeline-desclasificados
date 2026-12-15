"""Offline resolution slice; no network transport enabled."""
import re
from urllib.parse import urljoin,urlsplit,parse_qs
from bs4 import BeautifulSoup
HOST='nsarchive.gwu.edu'
def resolve_pdf(html,catalog_url):
    p=urlsplit(catalog_url)
    if p.scheme!='https' or p.netloc!=HOST or not re.fullmatch(r'/document/\d+(?:-[^/]+)?/?',p.path): raise ValueError('Invalid catalog URL')
    urls=set(); primary=False
    for a in BeautifulSoup(html,'html.parser').find_all('a',href=True):
        label=' '.join(a.get_text().split()).casefold()
        u=urljoin(catalog_url,a['href']); p=urlsplit(u)
        if p.path.endswith('/viewer.html') and p.netloc==HOST:
            files=parse_qs(p.query).get('file',[])
            if len(files)!=1: raise ValueError('Ambiguous viewer')
            u=urljoin(u,files[0]); p=urlsplit(u)
        elif label!='open pdf in new window' and not p.path.lower().endswith('.pdf'): continue
        if p.scheme!='https' or p.netloc!=HOST or p.query or p.fragment or not re.fullmatch(r'/sites/default/files/documents/[A-Za-z0-9_./-]+\.pdf',p.path) or '..' in p.path.split('/'): raise ValueError('Unsafe PDF URL')
        urls.add(u); primary|=label=='open pdf in new window'
    if len(urls)!=1 or not primary: raise ValueError('Ambiguous PDF')
    return urls.pop()
