# LindeCode MD Reader

![LindeCode MD Reader](web/assets/md-reader.png)

Lector local y de código abierto (licencia **MIT**) para explorar la documentación Markdown (`.md`) de uno o múltiples proyectos, generando el índice, la clasificación de documentos y el seguimiento de avance **al vuelo**.

## Características principales

- **Índice y tablero de avance al vuelo:** escanea una o varias carpetas raíz autorizadas, agrupa por proyecto y subcarpeta, extrae títulos desde encabezados `#` y calcula avance real a partir de checklists (`- [x]` / `- [ ]`), hallazgos abiertos y documentos clave (`Planes`, `REQ`, `Decisiones`, `Procesos`, `Hallazgos`).
- **Cero dependencias externas:** backend en Python 3 (biblioteca estándar) y frontend en HTML, CSS y ES Modules puros.
- **Seguridad por diseño:**
  - Escucha exclusivamente en `127.0.0.1` (sin exposición a red).
  - Lista blanca de raíces, validación canónica anti-*path traversal* (`resolve()` + `is_relative_to()`), solo archivos `.md` (`<= 1 MB`) e imágenes permitidas (`<= 5 MB`, con `Content-Security-Policy: sandbox` para SVG).
  - Renderizador Markdown 100 % DOM puro (sin `innerHTML`, sin `eval`, sin estilos inline), compatible con CSP estricta (`default-src 'self'`).
  - Cabeceras `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` y `Referrer-Policy: no-referrer`.
- **Experiencia de lectura:** tema claro/oscuro, tipografías `Manrope` y `DM Mono` servidas localmente (sin llamadas a terceros), búsqueda rápida (`Ctrl+K`), tabla de contenidos automática, resumen global en portada y tablero de avance por proyecto.

## Requisitos

- Python 3.10 o superior (sin paquetes adicionales).
- Navegador web moderno.

## Uso rápido

```bash
git clone https://github.com/lindecode/lindecode-md-reader.git
cd lindecode-md-reader

# Explorar todos los proyectos dentro de una carpeta de trabajo
python server.py --roots /ruta/a/proyectos --port 8766

# Explorar carpetas específicas
python server.py --roots /ruta/proyecto-a /ruta/proyecto-b --port 8766
```

Abre en tu navegador: `http://127.0.0.1:8766/`

## Generar ejecutable standalone (`.exe`)

El proyecto incluye el empaquetador [build_exe.py](build_exe.py), que crea un entorno virtual aislado (`.venv-build`), instala PyInstaller (`requirements-build.txt`), convierte el logotipo a `.ico` sin dependencias externas y genera el ejecutable `dist/lindecode-md-reader.exe` con toda la interfaz web embebida:

```bash
# Generar ejecutable único (.exe en Windows)
python build_exe.py

# Opcional: indicar un intérprete Python específico (ej. Python 3.13)
python build_exe.py --python C:\ruta\a\python.exe

# Opcional: generar carpeta distribuible en lugar de un único binario
python build_exe.py --onedir
```

Ejecución del `.exe` generado (al primer arranque sin `--roots` abre el selector gráfico de carpeta raíz, recuerda la última carpeta elegida y abre automáticamente el navegador en `127.0.0.1`):

```bash
# Doble clic o arranque interactivo (recuerda la última carpeta raíz; usa --pick para elegir otra)
dist\lindecode-md-reader.exe
dist\lindecode-md-reader.exe --pick

# O pasando carpetas explícitas por CLI (desactiva navegador con --no-browser)
dist\lindecode-md-reader.exe --roots C:\ruta\a\proyectos --port 8766
```

> También puedes cambiar o sumar carpetas raíz en cualquier momento desde el botón **Carpeta…** en la barra superior o el bloque **Carpeta raíz** de la barra lateral. Si no se indica `--port`, el servidor intenta iniciar en `8765` y, si está ocupado, selecciona automáticamente el siguiente puerto libre en `127.0.0.1`.

## Estructura del repositorio

| Ruta | Descripción |
| --- | --- |
| `server.py` | Servidor HTTP local (`127.0.0.1`) en Python 3 estándar con índice al vuelo, soporte para ejecución empaquetada (`_MEIPASS`), validación anti-*path traversal* y cabeceras de seguridad. |
| `build_exe.py` · `requirements-build.txt` | Empaquetador en Python (PyInstaller) para construir `dist/lindecode-md-reader.exe` en un entorno aislado. |
| `web/` | Interfaz web nativa (HTML, CSS, ES Modules, fuentes locales `Manrope` y `DM Mono` y renderizador Markdown 100 % DOM puro). |
| `tests/test_server.py` | Pruebas automatizadas positivas y negativas (`unittest`). |
| `LICENSE` · `THIRD_PARTY_NOTICES.md` | Licencia MIT y avisos de tipografías SIL OFL 1.1. |
| `CONTRIBUTING.md` · `SECURITY.md` | Guía pública de contribuciones y reporte responsable de vulnerabilidades. |

## Pruebas automatizadas

```bash
python -m unittest discover -s tests -v
```

## Contribución y seguridad

- Consulta [CONTRIBUTING.md](CONTRIBUTING.md) para el flujo de contribuciones.
- Consulta [SECURITY.md](SECURITY.md) para reportar vulnerabilidades de forma responsable.
- Consulta [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) para avisos y licencias de tipografías incluidas.

## Licencia

Copyright (c) 2026 LindeCode S.A.S. y sus autores. Distribuido bajo licencia [MIT](LICENSE).
