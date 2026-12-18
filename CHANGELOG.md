# Changelog

## [Unreleased]

## [25.1.2] - 2026-12-18

- `check` counts a version known only from an older tag where it is ours: not in vendored, third-party, test or fixture paths, not in `go.sum` or third-party source lists, and in text only right after our own name or the word version, release or tag. A version named with `--previous` is still counted everywhere. A medulla-sized repository went from 725 stale hits to 101.

## [25.1.1] - 2026-12-18

- `bump --commit` writes the commit's trailer paragraph itself: a configurable list, by default `Spec: none (release bump made by autoversioner)`. The default subject is `chore(release): v1.2.3`.

## [25.1.0] - 2026-12-18

- A bump reads the whole tree and refuses, with file and line, when an older version remains that no place rewrites and no declared exclusion covers.
- A version is matched as a whole token, so `1.2.3` is not found in `1.2.30` or `1.2.3.1`.
- `check` reports every stale older version in the tree and exits 1.
- A failed commit hook leaves no commit, no tag and every file as it was; a tag needs its commit.

## [25.0.1] - 2026-12-17

- 25.0.0 was never published (the index refused the source-commit stamp), so this is the first release; the tag `v25.0.0` stays on the commit whose publish failed.

## [25.0.0] - 2026-12-17

- Rewritten as one library with a thin command line, standard library only, Python 3.12 or newer.
- Detects the one version source of a repository and every place that mirrors it: lock files, nested manifests, image pins, a changelog heading and declared places.
- Plans in memory, verifies the edited files, and writes all or nothing.
- Rewrites one dependency range and lists every reference to a dependency, read-only.
