---
name: release-manager
description: Automatiza de forma consistente el ciclo completo de lanzamiento de versiones de DolarTracker (inspección de historial, SemVer con gate de confirmación, Constants.VERSION, CHANGELOG.md obligatorio, docs/release/RELEASE_vX.Y.Z.md, validación de pytest/CI, tag/GitHub Release respetando triggerMode y sincronización final main <-> development).
---

# Release Manager (`release-manager`)

Skill operativa para gestionar el ciclo completo de releases de **DolarTracker Backend**, alineada con `.agents/rules/release-versioning.md`, `.agents/rules/commit-convention.md` y `.claude/pr-config.json`.

> **Principio rector:** Nunca publiques un release, crees tags ni modifiques `main` directamente desde código sin mergear o sin confirmación explícita del usuario. Está **estrictamente prohibido** ejecutar `git push origin main` directo o `git push --force origin main`: todo cambio hacia `main` debe entrar exclusivamente mediante un Pull Request con checks de CI (`pytest`) en verde y aprobación explícita del usuario. El historial real de PRs aprobados/mergeados y commits es la fuente de verdad.

---

## Precondiciones y Configuración

Antes de iniciar cualquier paso, lee `.claude/pr-config.json` para obtener:

- `productionBranch`: rama destino de los releases y tags (por defecto `main`).
- `baseBranch`: rama base de integración de desarrollo (por defecto `development`).
- `triggerMode`: nivel de automatización al publicar el GitHub Release:
  - `"manual"`: prepara los archivos y commits locales, pero **no** crea ni publica tag/release en GitHub.
  - `"ask"`: muestra el resumen completo (versión, release notes, entrada de `CHANGELOG.md`, tag y target) y exige aprobación escrita del usuario antes de crear/publicar el tag y GitHub Release.
  - `"auto"`: publica el GitHub Release automáticamente **después** de haber superado el gate obligatorio de confirmación de versión SemVer (Paso 2) y la validación de `pytest`/CI (Paso 6).

Si `.claude/pr-config.json` no existe, asume `triggerMode = "manual"`, `productionBranch = "main"` y `baseBranch = "development"`.

---

## Flujo Obligatorio de 7 Pasos

### Paso 1 — Inspección de Historial y Detección de Desfases

1. Sincroniza referencias remotas sin alterar tu árbol de trabajo:
   ```bash
   git fetch origin --tags
   ```
2. Consulta el último tag publicado ordenado por SemVer:
   ```bash
   git tag --sort=-v:refname | head -n 1
   ```
   (También puedes contrastar con `gh release list --limit 10`.)
3. Lista los commits y PRs mergeados en `main` desde ese tag hasta `HEAD` (o entre `main` y `development` si estás preparando el diagnóstico previo al merge):
   ```bash
   LAST_TAG=$(git tag --sort=-v:refname | head -n 1)
   git log "${LAST_TAG}..origin/main" --oneline --no-merges
   gh pr list --base main --state merged --limit 30 --json number,title,mergedAt,mergeCommit,labels,headRefName
   ```
   Si el flujo parte de un PR específico indicado por el usuario, valídalo primero:
   ```bash
   gh pr view <N> --json number,title,body,state,mergedAt,mergeCommit,labels,reviewDecision,url,headRefName
   ```
   Exige `state == "MERGED"` y (cuando aplique política de revisión) `reviewDecision == "APPROVED"`.
4. **Detección de versiones documentadas sin tag / desfases entre ramas:**
   - Revisa `docs/release/RELEASE_v*.md` y los encabezados `## [X.Y.Z]` de `CHANGELOG.md` tanto en `main` como en `development`.
   - Compara con `git tag --list "v*"` y con `Constants.VERSION` en `api/utils/constants/constants.py`.
   - Si existe una versión documentada sin tag (o un desfase de `Constants.VERSION` / `CHANGELOG.md` entre `main` y `development`, p. ej. un release publicado en `main` aún no propagado a `development`), **repórtalo explícitamente** al usuario antes de proponer la nueva versión.

---

### Paso 2 — Cálculo SemVer y Gate Obligatorio de Confirmación

Determina el incremento de versión según `.agents/rules/commit-convention.md` y `.agents/rules/release-versioning.md`:

| Cambio de mayor peso desde `LAST_TAG` | Parte que sube | Ejemplo |
|---|---|---|
| Breaking change (`!` tras type/scope o footer `BREAKING CHANGE:`) | **MAJOR** (`X.0.0`) | `v3.2.0` → `v4.0.0` |
| `feat` (nueva funcionalidad compatible hacia atrás) | **MINOR** (`x.Y.0`) | `v3.2.0` → `v3.3.0` |
| `fix`, `perf`, `refactor`, `docs`, `build`, `ci`, `chore`, `test`, `style` | **PATCH** (`x.y.Z`) | `v3.2.0` → `v3.2.1` |

**Gate obligatorio (sin excepciones, incluso con `triggerMode: "auto"`):**
Presenta al usuario el diagnóstico y solicita confirmación **antes** de editar archivos o crear tags:

```text
💡 Versión propuesta: vX.Y.Z (desde vA.B.C)
- Criterio SemVer: <MAJOR | MINOR | PATCH> — <justificación breve>
- PRs / commits incluidos: <lista resumida>
- Estado main vs development: <alineado | desfase detectado en ...>
¿Confirmas proceder con vX.Y.Z?
```

Si el usuario indica otro número de versión, adopta el número indicado por el usuario. **Detente aquí si no hay confirmación explícita.**

---

### Paso 3 — Actualización de `Constants.VERSION`

Edita `api/utils/constants/constants.py` para reflejar la versión confirmada (sin prefijo `v`):

```python
VERSION = "X.Y.Z"
```

Verifica que no queden referencias obsoletas de versión hardcodeadas en `api/main.py` o controladores (todos deben leer `Constants.VERSION`).

---

### Paso 4 — Actualización Obligatoria de `CHANGELOG.md`

Este paso es **ineludible en todo release**. El archivo `CHANGELOG.md` sigue el formato [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) en **orden descendente** (la versión más reciente siempre arriba).

1. Inserta la nueva sección inmediatamente debajo de la cabecera (y por encima de la versión anterior):
   ```markdown
   ## [X.Y.Z] - YYYY-MM-DD

   _The <Theme> Update. Detalle completo en [`docs/release/RELEASE_vX.Y.Z.md`](docs/release/RELEASE_vX.Y.Z.md)._

   ### Added
   - ...

   ### Changed
   - ...

   ### Fixed
   - ...

   ### Security
   - ...

   ### Removed
   - ...
   ```
   - Usa la fecha real del release/merge (`YYYY-MM-DD`).
   - Incluye únicamente las subsecciones con cambios reales (`Added`, `Changed`, `Deprecated`, `Removed`, `Fixed`, `Security`).
   - No inventes cambios que no existan en los commits/PRs inspeccionados en el Paso 1.
2. **Enlace de comparación obligatorio al pie del archivo:**
   Agrega en la parte superior del bloque de enlaces al final de `CHANGELOG.md`:
   ```markdown
   [X.Y.Z]: https://github.com/<owner>/<repo>/compare/vPrev...vX.Y.Z
   ```
   Asegúrate de que `vPrev` coincide exactamente con la versión inmediatamente anterior en el historial de tags (ej. `v3.2.0...vX.Y.Z`).

---

### Paso 5 — Redacción de Release Notes Extensos (`docs/release/RELEASE_vX.Y.Z.md`)

Crea el documento detallado en:

```text
docs/release/RELEASE_vX.Y.Z.md
```

Usa como plantilla de tono y estructura `docs/release/RELEASE_v3.1.0.md` y `docs/release/RELEASE_v3.2.0.md`:

- **Secciones obligatorias:**
  1. **Título:** `# Release Notes - vX.Y.Z <emoji>` + subtítulo descriptivo del release y `*Fecha de lanzamiento: <DD de Mes de AAAA>*`.
  2. **Visión General:** resumen claro en prosa del valor arquitectónico, operativo o funcional de la versión.
  3. **Registro de Cambios:** cambios reales agrupados por dominio (p. ej. Base de datos y modelo, Arquitectura/DI, Seguridad y Hardening, Observabilidad, API/Endpoints, Infraestructura/CI, Documentación), citando issues/PRs reales (`#N`).
- **Secciones condicionales (solo si aplican):**
  - **Evolución de la Arquitectura / Modelo de datos:** tabla comparativa Antes vs. Ahora.
  - **Notas de actualización / Migraciones Alembic:** orden de despliegue (`alembic upgrade head` antes del código cuando haya migraciones) y pasos manuales pendientes si existen.
  - **Próximos Pasos:** elementos diferidos o de largo plazo relevantes.
- **Cierre:**
  `*DolarTracker - Monitorizando la economía con precisión y elegancia.*`

---

### Paso 6 — Validación de `pytest`/CI, Integración en `main`, Tag y GitHub Release

1. **Verificación local y de calidad:**
   - Ejecuta la suite completa de pruebas:
     ```bash
     venv/bin/pytest -q
     ```
   - Ejecuta los linters/type-checkers configurados (ej. `venv/bin/mypy --explicit-package-bases ...`) y verifica `alembic check` cuando existan migraciones.
   - Confirma que **todos** los checks están en verde (0 fallos). Si falla algún test o check de CI, detente y corrige antes de continuar.
2. **Validación previa del tag:**
   Comprueba que `vX.Y.Z` **no exista** ni localmente ni en `origin`:
   ```bash
   git tag -l "vX.Y.Z"
   git ls-remote --tags origin "refs/tags/vX.Y.Z"
   ```
   Si ya existe, **detente** y avisa al usuario; nunca reutilices ni sobreescribas un tag existente.
3. **Commit de artefactos de release:**
   Usa el formato de `.agents/rules/commit-convention.md` (ej. `📝 docs(release): prepare vX.Y.Z release notes and changelog` o `🔧 chore(release): bump version to vX.Y.Z`).
4. **Integración a `main` (`productionBranch`):**
   - **Prohibido** hacer `git push origin main` directo o `git push --force origin main` (incluso para artefactos de release).
   - Abre siempre un Pull Request hacia `main` desde la rama de release/promoción y espera a que el check obligatorio de CI (`pytest` en `.github/workflows/tests.yml`) esté en verde **y** a la aprobación explícita del usuario antes de mergear, crear tags o publicar GitHub Releases.
5. **Creación de tag y GitHub Release según `triggerMode` (`.claude/pr-config.json`):**
   - **`manual`**: **no** hagas push de tags ni ejecutes `gh release create`. Informa al usuario las rutas modificadas (`api/utils/constants/constants.py`, `CHANGELOG.md`, `docs/release/RELEASE_vX.Y.Z.md`) y los comandos sugeridos.
   - **`ask`**: muestra en el chat la versión confirmada, la entrada de `CHANGELOG.md`, el resumen/ruta de `docs/release/RELEASE_vX.Y.Z.md`, el tag `vX.Y.Z` y la rama destino `main`, y **espera aprobación escrita explícita** antes de ejecutar:
     ```bash
     gh release create "vX.Y.Z" \
       --target main \
       --title "vX.Y.Z - <subtítulo del release>" \
       --notes-file "docs/release/RELEASE_vX.Y.Z.md"
     ```
   - **`auto`**: crea y publica el release directamente sobre `main` con el comando anterior (la versión ya fue confirmada en el Paso 2) y devuelve la URL resultante.

---

### Paso 7 — Sincronización Final `main` ↔ `development`

Para evitar que `development` quede desfasado (con `Constants.VERSION`, `CHANGELOG.md` o `docs/release/` atrasados respecto a `main`):

1. Propaga `CHANGELOG.md`, `docs/release/RELEASE_vX.Y.Z.md` y `api/utils/constants/constants.py` desde `main` hacia `development` (idealmente mediante merge/PR fast-forward o sync commit limpio desde `main` hacia `development`).
2. Verifica que en ambas ramas (`main` y `development`) coinciden:
   - `Constants.VERSION == "X.Y.Z"`
   - Última entrada en `CHANGELOG.md` == `## [X.Y.Z]`
   - Existencia de `docs/release/RELEASE_vX.Y.Z.md`
3. Confirma con `venv/bin/pytest -q` que `development` queda en verde tras la sincronización.

---

## Checklist de Verificación del Release

- [ ] Último tag consultado (`git tag --sort=-v:refname | head -n 1`) e historial real de PRs/commits revisado.
- [ ] Versiones previas documentadas sin tag o desfases `main` ↔ `development` detectados y reportados.
- [ ] Incremento SemVer calculado y **confirmado explícitamente por el usuario** antes de editar archivos o crear tags.
- [ ] `Constants.VERSION` actualizado en `api/utils/constants/constants.py`.
- [ ] `CHANGELOG.md` actualizado en orden descendente (Keep a Changelog) con entrada `[X.Y.Z]` y enlace `[X.Y.Z]: .../compare/vPrev...vX.Y.Z` al pie.
- [ ] `docs/release/RELEASE_vX.Y.Z.md` creado con estructura completa y veraz.
- [ ] `venv/bin/pytest -q` y CI 100% en verde; tag `vX.Y.Z` verificado como inexistente antes de crearlo.
- [ ] `triggerMode` de `.claude/pr-config.json` respetado al crear/publicar el tag y GitHub Release sobre `main`.
- [ ] Sincronización final `main` ↔ `development` completada (`CHANGELOG.md`, `docs/release/RELEASE_vX.Y.Z.md`, `Constants.VERSION`).
