import os,tempfile
from pathlib import Path
from schemas.evidence import EvidenceModel,SHA256,sha256_bytes
from pydantic import Field
class ArtifactRef(EvidenceModel):
    sha256:SHA256
    size_bytes:int=Field(ge=0)
class ArtifactStorage:
    def __init__(self,root):
        self.root=Path(root); self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
    def path(self,ref): return self.root/ref.sha256
    def put_bytes(self,data):
        ref=ArtifactRef(sha256=sha256_bytes(data),size_bytes=len(data))
        fd,name=tempfile.mkstemp(dir=self.root)
        try:
            with os.fdopen(fd,'wb') as f: f.write(data); f.flush(); os.fsync(f.fileno())
            try: os.link(name,self.path(ref))
            except FileExistsError: pass
            self.read_verified(ref)
        finally: os.unlink(name)
        return ref
    def read_verified(self,ref):
        data=self.path(ref).read_bytes()
        if len(data)!=ref.size_bytes or sha256_bytes(data)!=ref.sha256: raise ValueError('CAS integrity failure')
        return data
    def export_verified(self,ref,destination):
        with Path(destination).open('xb') as f: f.write(self.read_verified(ref))
def create_storage(settings): return ArtifactStorage(settings.root/'cas')
