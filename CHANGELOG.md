# Changelog

## [Unreleased]

## [25.0.1] - 2026-12-17

- 25.0.0 was never published (the index refused the source-commit stamp), so this is the first release; the tag `v25.0.0` stays on the commit whose publish failed.

## [25.0.0] - 2026-12-17

- Rewritten as one library with a thin command line, standard library only, Python 3.12 or newer.
- Detects the one version source of a repository and every place that mirrors it: lock files, nested manifests, image pins, a changelog heading and declared places.
- Plans in memory, verifies the edited files, and writes all or nothing.
- Rewrites one dependency range and lists every reference to a dependency, read-only.
