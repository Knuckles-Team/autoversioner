# AUTOVERSIONER-ENGINE — Implementation plan

Governing spec: [spec.md](spec.md). Rows: [requirements.md](requirements.md).

## Summary

One library finds the version source of a repository, plans a change in memory, verifies it by reading the edited files back, and writes all or nothing. A thin command line and a range and reference module sit beside it.

## Technical Context

- **Language/Version**: Python 3.12 or newer.
- **Primary Dependencies**: none at run time.
- **Storage**: the files of one repository.
- **Testing**: pytest, with round trips, malformed input and failure injection.
- **Target Platform**: Linux, macOS and Windows.
- **Project Type**: library with a command line.
- **Performance Goals**: a repository of 300 files plans in under one second.
- **Constraints**: standard library only; no network; no second repository.
- **Scale/Scope**: one repository, up to a few hundred edited files.

## Constitution Check

- R-I: pass. The package has no dependency.
- R-II: pass. Nothing reaches a second repository.
- R-III: pass. A plan is verified before apply and apply is atomic.
- R-IV: pass. Places come from metadata and are edited by span. A text sweep only reads: it refuses what no place rewrites, and a declared exclusion carries a reason.
- R-V: pass. Tests cover CRLF and backslash paths.

## Project Structure

`autoversioner/` holds the package, `tests/` the tests, `docs/` the pages, `specs/engine/` this family.

## Phase 0: Research

The unknowns and their resolutions are in [research.md](research.md).

## Phase 1: Design

- **Owner.** autoversioner owns versions inside one repository. repository-manager owns versions across repositories.
- **Cohesion.** Each module has one reason to change: parsing text, finding places, planning, writing, ranges.
- **Dependency direction.** `cli` depends on `plan`, `ranges` and `refs`; those depend on `detect` and `sweep`, which depend on the text modules. Nothing points back.
- **Interface depth.** Seven functions and the result types are the public interface.
- **Special cases.** The changelog heading never counts as drift, because a heading may be written before the bump.
- **State.** None. Every call reads the files and returns data.
- **Environment.** The standard library only.

## Phase 2: Task approach

Tasks follow the rows, producer first.

## Complexity Tracking

none

## Build contract

`python -m pytest -q`, `ruff check .`, `ruff format --check .`, and `pipelines-hook spec` must pass.

## Production caller chain

`pyproject.toml:38` names `autoversioner.cli:main`. `autoversioner/cli.py:66` `main` calls `plan` and `apply` in `autoversioner/plan.py`, which write through `_write_all`.

## Cross-repo seams

- Library interface: `AUTOVERSIONER-ENGINE-R001.11` provides the functions that repository-manager imports. See [contracts/library-interface.md](contracts/library-interface.md).
