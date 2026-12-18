# Guide

## Commands

| Command | Does |
|---|---|
| `show` | Prints the version, the source file and every mirror and declared place. |
| `check` | Exits 1 unless every place agrees and no older version remains anywhere in the tree. Writes nothing. Options: `--previous VERSION` (repeatable), `--no-tags`, `--released`. |
| `plan TARGET` | Shows the files and values a change would touch. Writes nothing. |
| `bump TARGET` | Writes the change. Options: `--commit` (runs the hooks; a failed hook leaves every file as it was), `--tag` (needs `--commit`), `--allow-dirty`, `--message`, `--date`. |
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
| `tag-uncommitted` | A tag was asked for without the commit that carries the version. |
| `unlisted` | An older version remains in a file that nothing rewrites and no exclusion covers. The error lists file and line. |
| `write-failed`, `git-failed` | The system refused; originals were restored. |
| `no-dependency` | The dependency named for `range` is declared nowhere. |

## The bump commit

`bump --commit` writes the subject and then one trailer paragraph, by default `Spec: none (release bump made by autoversioner)`.
A repository sets its own lines, for example a co-author, and a trailer the message already has is not repeated:

```toml
[tool.autoversioner.commit]
trailers = ["Spec: none (release bump made by autoversioner)", "Co-Authored-By: Name <name@example.test>"]
```

## Every older version

After a plan, the tool reads every file git tracks or would add and refuses the change when the previous version
(or any other version a place carried) remains as a whole token. A third-party dependency pin, a lock entry of another
package and a changelog's history are not counted. Anything else is, including a pin on our own package and a nested
manifest. Declare it, or exclude it with a reason:

```toml
[[tool.autoversioner.exclude]]
path = "docs/history.md"        # or glob = "docs/**/*.md"
contains = "first shipped"      # optional: only lines with this text
reason = "quotes the first release"
```

`check` runs the same read for every older version it knows: the ones named with `--previous` and every lower version
tag of the repository.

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
