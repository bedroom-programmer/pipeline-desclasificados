from pathlib import Path
from pydantic import BaseModel,ConfigDict,Field
class Settings(BaseModel):
    model_config=ConfigDict(frozen=True,extra='forbid')
    root:Path=Path('private-data')
    max_pdf_bytes:int=Field(default=100*1024**2,gt=0)
    max_pages:int=Field(default=500,gt=0)
    page_timeout_seconds:int=Field(default=90,gt=0)
    dpi:int=Field(default=300,ge=150,le=400)
    max_pixels:int=Field(default=20_000_000,gt=0)
    languages:str='eng+spa'
def load_settings(): return Settings()
