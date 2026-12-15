import unittest,tempfile,json,subprocess,sys
from pathlib import Path
from storage import ArtifactStorage
from schemas.review import canonical,digest,validate_decisions,authorize_publication
from pipeline import validate
from evaluate import arithmetic_check
class Tests(unittest.TestCase):
    def test_ocr_guards(self):
        from ocr.engine import denied_marker,parse_tsv
        self.assertTrue(denied_marker("Page Denied")); self.assertFalse(denied_marker("ordinary page"))
        self.assertEqual(parse_tsv('level\ttext\n5\t"literal"\n')[0]["text"],'"literal"')
    def test_cas(self):
        with tempfile.TemporaryDirectory() as d:
            s=ArtifactStorage(d); r=s.put_bytes(b'abc'); self.assertEqual(s.read_verified(r),b'abc'); s.path(r).write_bytes(b'bad')
            with self.assertRaises(ValueError): s.read_verified(r)
    def test_arithmetic(self):
        self.assertEqual(arithmetic_check([1,2],4)['difference'],1); self.assertEqual(arithmetic_check([None],4)['status'],'unresolved')
    def test_publication(self):
        with self.assertRaises(RuntimeError): authorize_publication()
        self.assertNotEqual(subprocess.run([sys.executable,'-m','pipeline','publish'],capture_output=True).returncode,0)
    def test_review(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); b=b'image'; name=digest(b)+'.png'; (p/name).write_bytes(b)
            i=dict(id='a',kind='number',image=name); i['item_sha256']=digest(canonical(i)); q=dict(items=[i],publication_allowed=False); q['queue_sha256']=digest(canonical(q)); dec=dict(queue_sha256=q['queue_sha256'],decisions=[dict(id='a',item_sha256=i['item_sha256'],action='correct',reviewer='synthetic',note='test',correction='entity | 1')]); (p/'q').write_text(json.dumps(q)); (p/'d').write_text(json.dumps(dec)); self.assertFalse(validate(p/'q',p/'d')['publication_allowed']); dec['decisions']*=2
            with self.assertRaises(ValueError): validate_decisions(q,dec)
            (p/name).write_bytes(b'bad')
            with self.assertRaises(ValueError): validate(p/'q',p/'d')
if __name__=='__main__': unittest.main()

class AdversarialReview(unittest.TestCase):
    def setUp(self):
        self.i=dict(id='a',kind='number',proposal='ELN | 300')
        self.i['item_sha256']=digest(canonical(self.i))
        self.q=dict(items=[self.i],publication_allowed=False)
        self.seal()
        self.d=dict(queue_sha256=self.q['queue_sha256'],decisions=[])
    def seal(self):
        self.q.pop('queue_sha256',None); self.q['queue_sha256']=digest(canonical(self.q))
    def check_bad_queue(self):
        self.seal(); self.d['queue_sha256']=self.q['queue_sha256']
        with self.assertRaises(ValueError): validate_decisions(self.q,self.d)
    def decision(self,**changes):
        d=dict(id='a',item_sha256=self.i['item_sha256'],action='approve',reviewer='test',note='test',correction=''); d.update(changes); self.d['decisions']=[d]
    def test_unreviewed_tamper(self):
        self.i['proposal']='ELN | 800'; self.check_bad_queue()
    def test_duplicate_queue_id(self):
        self.q['items'].append(dict(self.i)); self.check_bad_queue()
    def test_publication_flag(self):
        self.q['publication_allowed']=True; self.check_bad_queue()
    def test_unknown_decision_field(self):
        self.decision(publication_allowed='true')
        with self.assertRaises(ValueError): validate_decisions(self.q,self.d)
    def test_unknown_id(self):
        self.decision(id='unknown')
        with self.assertRaises(ValueError): validate_decisions(self.q,self.d)
    def test_ambiguous_approval(self):
        self.i['proposal']='ELN | $42*500'; self.i.pop('item_sha256'); self.i['item_sha256']=digest(canonical(self.i)); self.seal(); self.d['queue_sha256']=self.q['queue_sha256']; self.decision()
        with self.assertRaises(ValueError): validate_decisions(self.q,self.d)
    def test_approve_valid(self):
        self.decision(); self.assertEqual(validate_decisions(self.q,self.d)['reviewed'],1)
    def test_conflicting_correction(self):
        self.decision(correction='ELN | 800')
        with self.assertRaises(ValueError): validate_decisions(self.q,self.d)
    def test_non_string(self):
        self.decision(reviewer=123)
        with self.assertRaises(ValueError): validate_decisions(self.q,self.d)

class GenericExtraction(unittest.TestCase):
    def test_real_contract(self):
        import fitz
        from extract import extract,validate
        from schemas.evidence import sha256_bytes
        from scrapers.base import SourceRecord,ingest_local
        from config import Settings
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); doc=fitz.open(); doc.new_page(); doc.save(p/'a.pdf'); doc.close()
            pdf=(p/'a.pdf').read_bytes(); settings=Settings(root=p/'private'); storage=ArtifactStorage(p/'private')
            src=ingest_local(SourceRecord(doc_id='new-document',source_collection='test',source_url='https://example.org/a'),p/'a.pdf',storage,settings)
            page=dict(page=1,status='needs_review',ocr=dict(method='tesseract',text='The report records 300 persons on 2020-02-29 in the region.',quality={}))
            data=dict(source=src.model_dump(mode='json'),pages=[page]); o=json.dumps(data).encode(); draft=extract(pdf,o); self.assertEqual(len(draft['claims']),1); validate(draft,pdf,o)
            draft['claims'][0]['statement_es']='invented'; self.assertRaises(ValueError,validate,draft,pdf,o)
            self.assertRaises(ValueError,extract,pdf+b'x',o)
            data['pages']=[page,page]; self.assertRaises(ValueError,extract,pdf,json.dumps(data).encode())
            data['pages']=[dict(page,regions=['denied'])]; self.assertEqual(extract(pdf,json.dumps(data).encode())['claims'],[])
    def test_tokens(self):
        from extract import classify
        self.assertEqual(classify('2020-02-29')['kind'],'date'); self.assertEqual(classify('2021-02-29')['kind'],'ambiguous'); self.assertIsNone(classify('1.400')['value']); self.assertIsNone(classify('1963')['value'])
    def test_conflicts(self):
        from extract import compare_observations
        a=dict(entity='A',metric='count',period='1963',unit='persons',attribution='source',scope_reviewed=True,value=3)
        self.assertEqual(compare_observations(a,dict(a,value=4)),'potential_conflict'); self.assertEqual(compare_observations(a,dict(a,period='1964')),'unresolved'); self.assertEqual(compare_observations(a,dict(a,scope_reviewed=False)),'unresolved')

class HybridTests(unittest.TestCase):
    def test_no_inferred_speaker(self):
        from hybrid import proposals
        d={'claims':[{'claim_id':'a','evidence':[{'page':1,'start':0,'text':'It was reported that 300 people arrived.'}]}]}
        p=proposals(d); self.assertEqual(len(p),1); self.assertIsNone(p[0]['speaker']); self.assertEqual(p[0]['status'],'abstain'); self.assertFalse(p[0]['publication_allowed'])
    def test_no_cue(self):
        from hybrid import proposals
        self.assertEqual(proposals({'claims':[{'claim_id':'a','evidence':[{'page':1,'start':0,'text':'300 people.'}]}]}),[])
