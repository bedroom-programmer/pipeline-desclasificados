# Auditoría de cierre del corpus

Fecha: 2026-12-14. Alcance: corpus local y pruebas del código en macOS ARM64, Python 3.13.18. Resultados reportados por el operador del repositorio.

**Resultado: APROBADO_ESTRUCTURAL.** No equivale a autorización de publicación de datos ni verificación histórica.

| Lote | PDF únicos | JSON | Pendientes |
|---|---:|---:|---:|
| b001 | 6 | 6 | 0 |
| b002 | 9 | 9 | 0 |
| b003 | 2 | 2 | 0 |
| b004 | 3 | 3 | 0 |
| b005 | 14 | 14 | 0 |
| b006 | 1 | 1 | 0 |
| b007 | 65 | 65 | 0 |
| Total | 100 | 100 | 0 |

- 862 páginas; cero errores estructurales y conflictos reportados.
- 96 citas: 64 coincidencias con texto extraíble, 32 pendientes de contraste OCR/visual (estado de ese momento; el contraste posterior está en docs/PROCESO.md).
- 100 registros `ai_draft`; cero `human_verified`.
- Seis copias binarias redundantes en b001 comprobadas por SHA-256 y respaldadas fuera del repositorio. Los seis PDF oficiales permanecen.
- Cinco registros de b007 recuperados mediante v014 tras no incorporarse v012.
- 19 pruebas aprobadas en entorno limpio, cinco advertencias SWIG; `pip check` sin conflictos.
- Gestor v005 SHA-256: `d9c30dc70611b2fa30454e1593cf88ca3ad94fc37532f819d2d9f16c0d0c4e70`.

## Repetición local

```sh
python -m pip install -r requirements-dev.txt
python -m pytest tests/ -q
python auditar_corpus.py --root data/pdfs --expected 100 --schema schemas/document.schema.json > auditoria_corpus.json
```

## Límites y pendientes

La coincidencia automática de citas no certifica contexto, traducción ni afirmaciones históricas. La ausencia de duplicados binarios no excluye copias documentales con distinta digitalización. No se ha comprobado la redistribución de datos, el OCR integral, Docker, autenticación de revisores, reconstrucción desde cero del corpus ni clonación remota. Las pruebas existentes no cubren necesariamente todas las rutas del gestor y auditor. Mantener datos locales y publicación automática deshabilitada. Revisar también el registro histórico ya versionado y las referencias literales del código antes de publicación pública.
