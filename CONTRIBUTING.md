# Guía de Contribución y Mantenimiento

¡Gracias por contribuir o mantener **PS3 Command Center PRO**!

## Preparar el entorno local

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
```

## Ejecutar pruebas unitarias

```powershell
$env:PYTHONPATH="src"
python -m unittest discover -s tests -v
```

## Probar cambios visuales sin consola PS3

```bash
python main.py --demo
```

El modo `--demo` carga telemetría, cola, PKGs y biblioteca de ejemplo sin tocar tu archivo de estado real ni intentar conexiones de red.

## Publicar una nueva versión automática con `.exe`

1. Actualiza la versión en:
   - `src/ps3_center/__init__.py` (`__version__`)
   - `src/ps3_center/config.py` (`APP_VERSION`)
   - `pyproject.toml` (`version`)
   - `CHANGELOG.md`
2. Haz commit y push a `main`.
3. Crea y sube un tag semántico:
   ```bash
   git tag v5.1.0
   git push origin v5.1.0
   ```
   GitHub Actions (`release.yml`) ejecutará los tests, compilará `PS3_Command_Center_PRO.exe`, generará el `.zip` portable y `SHA256SUMS.txt`, y publicará el **GitHub Release** automáticamente.

*(También puedes lanzarlo manualmente desde GitHub → Actions → Automatic Release → Run workflow).*
