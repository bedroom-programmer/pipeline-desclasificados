from pathlib import Path
from pydantic import HttpUrl
from schemas.document import DocumentID,NonEmptyText
from schemas.evidence import EvidenceModel
from storage import ArtifactRef
class SourceRecord(EvidenceModel):
    doc_id:DocumentID
    source_collection:NonEmptyText
    source_url:HttpUrl
    pdf_url:HttpUrl|None=None
class IngestedDocument(EvidenceModel):
    source:SourceRecord
    artifact:ArtifactRef
    provenance:str='local_import_unverified'
def ingest_local(source,path,storage,settings):
    with Path(path).open('rb') as f: data=f.read(settings.max_pdf_bytes+1)
    if len(data)>settings.max_pdf_bytes or not data.startswith(b'%PDF-'): raise ValueError('Invalid PDF input')
    return IngestedDocument(source=source,artifact=storage.put_bytes(data))
