from datetime import date as Date
from enum import StrEnum
from typing import Annotated
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints
NonEmptyText=Annotated[str,StringConstraints(strip_whitespace=True,min_length=1)]
DocumentID=Annotated[str,StringConstraints(pattern=r'^[a-zA-Z0-9][a-zA-Z0-9_-]*$',max_length=200)]
class VerificationStatus(StrEnum):
    AI_DRAFT='ai_draft'
    HUMAN_VERIFIED='human_verified'
class StrictModel(BaseModel):
    model_config=ConfigDict(extra='forbid',frozen=True)
class Entities(StrictModel):
    people: tuple[NonEmptyText,...]=()
    organizations: tuple[NonEmptyText,...]=()
    locations: tuple[NonEmptyText,...]=()
class KeyQuote(StrictModel):
    page:int=Field(ge=1)
    quote_en:NonEmptyText|None=None
    quote_es:NonEmptyText|None=None
class Document(StrictModel):
    doc_id:DocumentID
    source_collection:NonEmptyText
    source_url:HttpUrl
    date:Date|None=None
    agency:NonEmptyText|None=None
    classification_original:NonEmptyText|None=None
    title_original:NonEmptyText|None=None
    title_es:NonEmptyText|None=None
    summary_es:NonEmptyText|None=None
    entities:Entities=Field(default_factory=Entities)
    topics:tuple[NonEmptyText,...]=()
    key_quotes:tuple[KeyQuote,...]=()
    verification_status:VerificationStatus=VerificationStatus.AI_DRAFT
    def to_public_json(self):
        raise RuntimeError('Publication disabled')
def parse_ai_draft(payload):
    d=Document.model_validate_json(payload)
    if d.verification_status!=VerificationStatus.AI_DRAFT: raise ValueError('Not a draft')
    return d
