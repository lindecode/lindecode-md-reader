# Contribuir a LindeCode MD Reader

Gracias por tu interés en mejorar **LindeCode MD Reader**.

## Flujo de contribución

1. Haz un *fork* del repositorio y crea una rama descriptiva (`feat/...`, `fix/...`, `docs/...`, `sec/...`).
2. Mantén el proyecto libre de dependencias externas innecesarias (Python 3 estándar y web nativa sin `innerHTML` ni `eval`).
3. Incluye el encabezado de licencia en todo archivo fuente nuevo:
   - Python: `# Copyright (c) 2026 LindeCode S.A.S. y sus autores. SPDX-License-Identifier: MIT`
   - JavaScript: `// Copyright (c) 2026 LindeCode S.A.S. y sus autores. SPDX-License-Identifier: MIT`
   - CSS: `/* Copyright (c) 2026 LindeCode S.A.S. y sus autores. SPDX-License-Identifier: MIT */`
4. Agrega pruebas positivas y negativas en `tests/` y verifica antes de abrir tu Pull Request:

```bash
python -m unittest discover -s tests -v
```

## Licencia de las contribuciones

Al enviar una contribución, aceptas que se distribuya bajo la misma licencia [MIT](LICENSE) del proyecto.
