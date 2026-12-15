# Registro de cambios

## 2026-12-14 — integración experimental del corpus de 100 documentos (sin etiqueta de versión)

- Consolidación local de siete lotes: 100 PDF y 100 registros JSON.
- Gestor v005 establecido como `gestionar_lotes.py`; versiones anteriores conservadas localmente.
- Auditor estructural independiente y esquema JSON local al código.
- Recuperación de cinco registros mediante b007 v014 y respaldo de seis copias redundantes de b001.
- Dependencias de desarrollo declaradas; 19 pruebas aprobadas en entorno limpio.
- Exclusión de datos, modelos, paquetes y resultados locales de Git.
- Documentación de límites de calidad y distribución: 32 citas pendientes, cero documentos verificados por humanos.

## Piloto experimental 1.0–1.5

- 1.0: flujo local limitado a tres PDF y diez páginas seleccionadas.
- 1.1: validación adversarial de decisiones y hashes.
- 1.2: extracción de candidatos literales generalizables.
- 1.3: detector experimental de señales de atribución.
- 1.4: adaptadores OCR y evaluación sintética.
- 1.5: preparación de evaluación externa con recortes y modelos locales.

Consultar README.md para instrucciones y limitaciones históricas del piloto.
