# autoversioner

<p align="center"><img src="docs/assets/autoversioner.svg" alt="autoversioner icon" width="128"></p>

One version for one repository. `autoversioner` reads the version of a project, checks that every file that repeats it
agrees, and changes it everywhere at once or not at all. It uses only the Python standard library, so it installs and runs
on a machine where nothing else of your project does.

## Why

A project's version is written in more than one place: the manifest, the lock file, a Dockerfile that installs the package,
a changelog heading. Edited by hand they drift, and a release ships the wrong number. `autoversioner` finds those places
from the project's own metadata (it does not search the tree for text), shows the plan, and then writes every file in one
step. If any file cannot be changed, none is.

## Install

```bash
pip install autoversioner
```

Python 3.12 or newer. No other package is installed.

## Use

```bash
autoversioner show                # the version and every place that carries it
autoversioner check               # exit 1 unless every place agrees
autoversioner check --released    # also: higher than every release on the index and every earlier tag
autoversioner plan minor          # what a bump would change; writes nothing
autoversioner bump minor          # change it everywhere
autoversioner bump 2.0.0          # or to an explicit version
autoversioner set 1.4.2           # force every place to one version (repairs drift)
autoversioner bump patch --commit --tag   # also commit and tag (off by default)
autoversioner range scion-sdk --floor 0.17.1 --apply   # rewrite one dependency's range
```

Add `--json` to any command for machine-readable output, and `--root PATH` to work on another directory.
A `bump` that finds nothing to change (the target is the current version) writes nothing, so running it twice is safe.

## What it understands

| Project | Source of the version | Places kept equal |
|---|---|---|
| Python, static | `[project] version` in `pyproject.toml` | `uv.lock` entry of the package, Dockerfile pins of the package, changelog heading |
| Python, setuptools dynamic | `attr` module variable or `file` named in `[tool.setuptools.dynamic]` | the same |
| npm | `version` in `package.json` | `package-lock.json`, changelog heading |
| Cargo | `[package]` or `[workspace.package]` version | member crates, path dependencies on them, `Cargo.lock` |

Only the version text inside the file changes. Comments, ordering, quoting and line endings (LF or CRLF) are kept. A
`## [Unreleased]` changelog heading becomes the release heading when you bump to a release; set `changelog = false` in the
configuration to leave the changelog alone.

## Configuration (rarely needed)

A repository that needs nothing else needs no configuration. Prefer deleting a duplicate over declaring it. When a second
place really must carry the version, declare it once, with the reason, in `pyproject.toml`:

```toml
[tool.autoversioner]
tag-prefix = "v"                       # default

[[tool.autoversioner.extra]]
glob = "skills/*/SKILL.md"             # or path = "..."
template = "  version: '{version}'"    # {version} exactly once
reason = "Skill loaders show this number."
count = 1                              # matches per file (default 1)

[[tool.autoversioner.manifest]]
path = "native/app/Cargo.toml"         # a nested manifest and its lock
reason = "The native binary reports the package version."
```

A `package.json` repository puts the same table under an `"autoversioner"` key; a Cargo repository under
`[package.metadata.autoversioner]`.

## As a library

```python
from autoversioner import check, plan, apply, references

report = check(".")
change = plan(".", "minor")  # nothing is written
receipt = apply(change)  # all or nothing
refs = references(".", "requests")  # every place that names a dependency
```

Every result has `to_dict()`. See the [documentation](docs/index.md) for the full interface.

## Safety

- Every edit is checked in memory first: the edited files must be read back as one agreeing version.
- Files are replaced atomically; a failure part-way restores the originals.
- It refuses a drifted repository, a downgrade, a file changed since the plan, uncommitted changes in a file it would edit,
  and a tag that already exists. It never forces and never moves a tag.

## Licence

MIT.
