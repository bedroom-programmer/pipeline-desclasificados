"""Acceso opcional a modelos de lenguaje/visión: Anthropic (Claude) u OpenAI (GPT).

Configuración (variables de entorno o archivo .env, que Git ignora):
  ANTHROPIC_API_KEY=...        OPENAI_API_KEY=...
  LLM_BACKEND=anthropic|openai   (opcional; por defecto el primero con clave)
  LLM_MODELO_ANTHROPIC=claude-sonnet-5-5   LLM_MODELO_OPENAI=gpt-5.4-mini   (opcionales)

Instalar el SDK que use:  pip install -r requirements-llm.txt
Comprobar la configuración (no imprime claves):  python llm.py
Usar estos servicios ENVÍA el contenido (imágenes de página, texto) a un tercero.
"""
import base64, importlib.util, os
from pathlib import Path

MODELOS = {"anthropic": "claude-sonnet-5-5", "openai": "gpt-5.4-mini"}
CLAVES = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}
SDK = {"anthropic": "anthropic", "openai": "openai"}


def cargar_env(ruta: Path = Path(".env")) -> None:
    if ruta.exists():
        for linea in ruta.read_text().splitlines():
            linea = linea.strip()
            if linea and not linea.startswith("#") and "=" in linea:
                k, v = linea.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


def estado() -> dict:
    cargar_env()
    return {b: dict(clave=bool(os.environ.get(CLAVES[b])), sdk=importlib.util.find_spec(SDK[b]) is not None,
                    modelo=os.environ.get(f"LLM_MODELO_{b.upper()}", MODELOS[b])) for b in MODELOS}


def elegir_backend(pedido: str | None = None) -> str:
    est = estado()
    b = pedido or os.environ.get("LLM_BACKEND") or next((k for k, v in est.items() if v["clave"] and v["sdk"]), None)
    if b not in MODELOS:
        raise RuntimeError("Sin backend: defina ANTHROPIC_API_KEY u OPENAI_API_KEY e instale el SDK (ver `python llm.py`).")
    if not est[b]["clave"]:
        raise RuntimeError(f"Falta {CLAVES[b]} (variable de entorno o .env).")
    if not est[b]["sdk"]:
        raise RuntimeError(f"Falta el SDK: pip install {SDK[b]}")
    return b


def completar(prompt: str, *, backend: str | None = None, modelo: str | None = None,
              sistema: str | None = None, imagen: Path | None = None, max_tokens: int = 8000) -> str:
    b = elegir_backend(backend)
    modelo = modelo or os.environ.get(f"LLM_MODELO_{b.upper()}", MODELOS[b])
    datos = base64.standard_b64encode(imagen.read_bytes()).decode() if imagen else None
    if b == "anthropic":
        import anthropic
        partes = ([{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": datos}}] if datos else []) + [{"type": "text", "text": prompt}]
        kw = {"system": sistema} if sistema else {}
        r = anthropic.Anthropic().messages.create(model=modelo, max_tokens=max_tokens, messages=[{"role": "user", "content": partes}], **kw)
        return "".join(x.text for x in r.content if x.type == "text")
    import openai
    partes = ([{"type": "image_url", "image_url": {"url": "data:image/png;base64," + datos}}] if datos else []) + [{"type": "text", "text": prompt}]
    msgs = ([{"role": "system", "content": sistema}] if sistema else []) + [{"role": "user", "content": partes}]
    r = openai.OpenAI().chat.completions.create(model=modelo, messages=msgs, max_completion_tokens=max_tokens)
    return r.choices[0].message.content or ""


if __name__ == "__main__":
    for b, e in estado().items():
        print(f"{b:10} clave={'sí' if e['clave'] else 'NO'}  sdk={'sí' if e['sdk'] else 'NO'}  modelo={e['modelo']}")
    try:
        print("Backend por defecto:", elegir_backend())
    except RuntimeError as e:
        print("Sin backend utilizable:", e)
