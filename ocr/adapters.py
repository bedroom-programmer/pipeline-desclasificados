"""Offline image OCR adapters. Never silently substitute engines."""
import subprocess
from typing import Protocol
from pathlib import Path

class Engine(Protocol):
    def read(self, image: Path, language: str) -> str: ...

class Tesseract:
    def read(self, image, language):
        return subprocess.run(['tesseract',str(image),'stdout','-l',language,'--psm','7'],capture_output=True,text=True,check=True,timeout=30).stdout.strip()

class EasyOCR:
    def __init__(self, model_dir):
        import easyocr
        self.reader=easyocr.Reader(['en','es'],gpu=False,model_storage_directory=str(model_dir),download_enabled=False)
    def read(self,image,language):
        return ' '.join(self.reader.readtext(str(image),detail=0))

class External:
    """Explicit executable contract: image path and language args, UTF-8 stdout."""
    def __init__(self, executable):
        self.executable=str(Path(executable).resolve(strict=True))
    def read(self,image,language):
        return subprocess.run([self.executable,str(image),language],capture_output=True,text=True,check=True,timeout=60).stdout.strip()
