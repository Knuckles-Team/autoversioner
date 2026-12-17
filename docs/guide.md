# Guide

## Commands

| Command | Does |
|---|---|
| `show` | Prints the version, the source file and every mirror and declared place. |
| `check` | Exits 1 unless every place agrees. |
| `plan TARGET` | Shows the files and values a change would touch. Writes nothing. |
| `bump TARGET` | Writes the change. Options: `--commit`, `--tag`, `--allow-dirty`, `--message`, `--date`. |
| `set VERSION` | Writes one version into every place, even when they disagreed. |
| `tag` | Tags the current version. Refuses a tag that exists. |
| `range DEPENDENCY --floor F [--ceiling C] [--apply]` | Rewrites the range of one dependency. |

`TARGET` is `major`, `minor`, `patch`, or `X.Y.Z` (an optional `.devN` suffix is accepted). Every command takes `--json` and
`--root`. Exit codes: 0 done, 1 refused (the JSON form carries `{"error": {"code", "message", "path"}}`), 2 usage.

## Refusals

| Code | Meaning |
|---|---|
| `no-source` | No static or setuptools-dynamic version found. |
| `ambiguous` | Two places both claim to be the source. |
| `malformed` | A file does not parse, or a declaration is invalid. |
| `bad-version` | Not `MAJOR.MINOR.PATCH` with an optional dev suffix. |
| `drift` | Places disagree; `set` repairs it. |
| `downgrade` | The target is lower than the current version. |
| `stale` | A file changed after the plan was made. |
| `dirty` | A file to edit has uncommitted changes. |
| `symlink` | A file to edit is a symbolic link. |
| `tag-exists` | The tag is taken. |
| `write-failed`, `git-failed` | The system refused; originals were restored. |
| `no-dependency` | The dependency named for `range` is declared nowhere. |

## Library

| Function | Returns |
|---|---|
| `detect(root)` | The project: source, mirrors, declared places. |
| `check(root)` | Whether every place agrees, place by place. |
| `plan(root, target, repair=False, date=None)` | A plan with the edits, in memory. |
| `apply(plan, allow_dirty=False, commit=False, tag=False)` | A receipt; all or nothing. |
| `bump(root, target, **options)` | `plan` then `apply`. |
| `plan_range(root, dependency, floor, ceiling=None)` | A plan that rewrites a dependency range. |
| `references(root, dependency)` | Every place that names the dependency, read only. |
| `admits(specifier, version, ecosystem)` | Whether a specifier admits a version. |
| `new_spec(old, version, ecosystem)` | The specifier a reference takes for a new version. |
| `contract_range(floor, ceiling=None, style)` | `>=floor,<next breaking version`. |

The contract range keeps a dependency range stable across compatible releases: from 1.0 the ceiling is the next major
version, below 1.0 it is the next minor.

## Versions

`X.Y.Z`, plus an optional `.devN` (written `-devN` in npm and Cargo files). Numbers that look like dates, such as `10.2.3`,
are ordinary versions.
