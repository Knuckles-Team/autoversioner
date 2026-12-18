# AGENTS.md — autoversioner

One version for one repository: detect it, check that every place agrees, plan a change, apply it all or nothing.
Standard library only, Python 3.12 or newer. Read `.specify/memory/constitution.md` and the row in `specs/` before code.

## Map

| Path | What it is |
|---|---|
| `autoversioner/version.py` | `Version`: `X.Y.Z` with an optional `.devN`. No date guessing. |
| `autoversioner/tomltext.py`, `jsontext.py` | Locate values as spans inside TOML and JSON text, so an edit changes nothing else. |
| `autoversioner/tree.py` | A read-only view of the files: on disk, or as they would be after a plan. |
| `autoversioner/detect.py` | The one source, its mirrors, and the declared extras, as editable spans. |
| `autoversioner/sweep.py` | Reads the whole tree for an older version and types each occurrence. Never writes. |
| `autoversioner/plan.py` | `check`, `plan`, `apply`, `bump`: verify in memory, write atomically. |
| `autoversioner/ranges.py`, `refs.py` | Dependency ranges (`plan_range`, `contract_range`) and read-only references (`references`, `admits`, `new_spec`). |
| `autoversioner/git.py` | Optional commit and tag. Never forces, never moves a tag. |
| `autoversioner/cli.py` | The command line, a thin layer. |

## Rules

- No run-time dependency. A new import must come from the standard library.
- Place discovery reads project metadata. Add a text template only as a declared, reasoned extra.
- Every new place gets: a detection test, a plan-and-apply test, a malformed-input test, and a CRLF case.
- The public interface is `autoversioner/__init__.py`. The interface file read by repository-manager must not change without a note.
- Never stage with `git add -A` or `git add .`; stage an explicit path list and read `git diff --cached`.

## Checks

```bash
python -m pytest -q
ruff check . && ruff format --check .
```

## Release

Change the version only with the tool itself: `autoversioner bump patch|minor|major`, then tag `vX.Y.Z` on the merged commit.
The tag publishes to PyPI.
