---
description: Reglas obligatorias de protección de la rama main (producción). Aplica a todo agente o colaborador antes de ejecutar push, merge, tags o releases en este repositorio.
---

# Protección de la rama `main`

La rama `main` (desplegada automáticamente en producción / Vercel) está protegida en GitHub mediante el Ruleset activo **`Protect main (Production)`** (issue `#169`).

## Prohibiciones estrictas

- **Prohibido** ejecutar `git push origin main` directo (sin Pull Request).
- **Prohibido** ejecutar `git push --force origin main` o `git push --force-with-lease origin main`.
- **Prohibido** borrar la rama `main` (`git push origin --delete main` o desde la interfaz de GitHub).
- **Prohibido** mergear un Pull Request hacia `main` si el check obligatorio **`pytest`** (`.github/workflows/tests.yml`) no está en verde o sin aprobación explícita del usuario.
- **No** usar bypass de administrador ni desactivar el Ruleset para saltarse este flujo.

## Único camino válido hacia producción

```text
rama DT-### → development → rama de promoción / cherry-pick → Pull Request a main → check pytest en verde → aprobación del usuario → Merge
```

- La creación de tags y GitHub Releases sigue `.agents/skills/release-manager/SKILL.md` y solo ocurre **después** de que el PR haya sido mergeado en `main`.

## Rama `development`

- El Ruleset `Protect main (Production)` aplica **únicamente** a `main`.
- La rama `development` permanece abierta para integración diaria de ramas `feat/`, `fix/`, `chore/`, `refactor/`, etc., siguiendo `branch-naming.md` y `pull-request.md`.
