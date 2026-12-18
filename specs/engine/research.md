# AUTOVERSIONER-ENGINE — Research

## Grounding

- Existing row: AUTOVERSIONER-ENGINE-R001.
- Caller: `autoversioner/cli.py:66` is the entry point of the command line.

## Assumptions

- A-1: A repository keeps one version. Status: decided D-1. Decision: a second source is refused as `ambiguous`.
- A-2: A mirror is found from metadata, not from a text search. Status: decided D-2. Decision: only declared templates match text.

## Decisions

- D-1: One source per repository, so a bump has one number to start from. A second source would need a rule for which wins; it is refused instead.
- D-2: Mirrors come from the lock file, manifests and image pins of the package itself. A text search would also rewrite a dependency that has the same number.
- D-3: A duplicate of the version is deleted before it is declared. A declared place needs a reason.
- D-5: The tool reads the whole tree after a plan and refuses what remains (the sweep). The sweep never rewrites, so D-2 holds: a text match proposes nothing, it only stops a release. The old tool rewrote only the files its configuration listed, so a new file that named the version was missed.
- D-6: Each occurrence has a type. A third-party pin, a lock entry of another package and a changelog's history are not ours. Everything else is, and only a declared exclusion with a reason excuses it.
- D-7: A tag follows its commit, and a failed hook restores every file, so a bump never leaves a half-made release.
- D-4: A calendar version is not supported. A range needs a major step to mean a break.

## Gap sweep

- crud: n/a: the tool reads and edits files and has no stored records.
- consumers: AUTOVERSIONER-ENGINE-R001.11 (repository-manager lists references).
- config: AUTOVERSIONER-ENGINE-R001.9 (declared places).
- docs: AUTOVERSIONER-ENGINE-R001.12 (the command line is documented in `docs/guide.md`).
- observability: n/a: the tool prints one result and keeps no log.
- security-privacy: n/a: the tool reads local files and sends nothing.
- performance: n/a: one repository, a few hundred files.
- deploy: n/a: a PyPI package published by a tag.
- non-goals: n/a: versions across repositories belong to repository-manager.

## Contradictions

- same-repo: none found.
- cross-repo-index: none found with pipelines-hook spec-id-index.
- constitution: none found.
- ecosystem-boundaries: none found; the tool stays inside one repository.

## Alternatives

- Keep one configuration file that lists every file. Rejected: the list drifts from the project metadata, as the retired tool showed.
- Parse and rewrite TOML and JSON with a writer. Rejected: a rewrite changes comments, order and quoting.

## Review

- Author: an agent run on 2026-12-17.
- Reviewer: owner review pending; a different reviewer runs spec-red-team.
- R-1: the rollup needs a wiring row and a hot-path proof row. Closed by: AUTOVERSIONER-ENGINE-R001.13
