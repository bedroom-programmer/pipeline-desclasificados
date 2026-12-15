import hashlib
from typing import Annotated
from pydantic import BaseModel,ConfigDict,StringConstraints,Field,model_validator
from schemas.document import DocumentID
SHA256=Annotated[str,StringConstraints(pattern=r'^[0-9a-f]{64}$')]
EvidenceID=DocumentID
class EvidenceModel(BaseModel):
    model_config=ConfigDict(extra='forbid',frozen=True,allow_inf_nan=False,revalidate_instances='always')
def sha256_bytes(content): return hashlib.sha256(content).hexdigest()
def sha256_text(text): return sha256_bytes(text.encode('utf-8'))
class BoundingBox(EvidenceModel):
    x0:float=Field(ge=0,le=1)
    y0:float=Field(ge=0,le=1)
    x1:float=Field(ge=0,le=1)
    y1:float=Field(ge=0,le=1)
    @model_validator(mode='after')
    def geometry(self):
        if self.x0>=self.x1 or self.y0>=self.y1: raise ValueError('Invalid box')
        return self

from typing import Literal
from schemas.document import NonEmptyText

class Fragment(EvidenceModel):
    page: int = Field(ge=1, strict=True)
    start: int = Field(ge=0, strict=True)
    end: int = Field(gt=0, strict=True)
    text: NonEmptyText
    page_sha256: SHA256

class Claim(EvidenceModel):
    claim_id: EvidenceID
    statement_es: NonEmptyText
    attribution: NonEmptyText
    assertion_type: Literal['estimate','reported_event','assessment']
    evidence: tuple[Fragment, ...] = Field(min_length=1)

class DraftExtraction(EvidenceModel):
    doc_id: DocumentID
    pdf_sha256: SHA256
    ocr_sha256: SHA256
    pages: tuple[int, ...]
    claims: tuple[Claim, ...] = Field(min_length=1)
    verification_status: Literal['ai_draft'] = 'ai_draft'
    publication_allowed: Literal[False] = False
