"""Reversible suggestions only; never authorizes evidence."""
import re
import hashlib

ARCHIVE = re.compile(r'(?i)(?:[NH]W\s+\d+\s*)?(?:[DB]ocI?l?d:\s*\d+\s+Page\s+\d+)|[NH]W\s+\d+')
PRINTED = re.compile(r'[-~—–]\s*\d+\s*[-~—–]')
JOIN = re.compile(r'(?<=[A-Za-z])-(?:\r?\n)(?=[a-z])')

def propose(text):
    edits = []
    for m in re.finditer(r'[^\n]+', text):
        line = m.group().strip()
        if ARCHIVE.fullmatch(line) or PRINTED.fullmatch(line) or line == 'SECRET':
            edits.append(dict(start=m.start(), end=m.end(), original=m.group(), replacement='', kind='metadata_candidate'))
    for m in JOIN.finditer(text):
        edits.append(dict(start=m.start(), end=m.end(), original=m.group(), replacement='', kind='hyphen_candidate'))
    return dict(source_sha256=hashlib.sha256(text.encode()).hexdigest(), edits=sorted(edits,key=lambda e:e['start']), verification_status='ai_draft')

def preview(text, proposal):
    if hashlib.sha256(text.encode()).hexdigest() != proposal['source_sha256']:
        raise ValueError('Source mismatch')
    result=[]; cursor=0
    for e in proposal['edits']:
        a,b=e['start'],e['end']
        if not cursor <= a < b <= len(text) or text[a:b]!=e['original']:
            raise ValueError('Invalid or overlapping edit')
        result.extend((text[cursor:a],e['replacement'])); cursor=b
    return ''.join(result)+text[cursor:]
