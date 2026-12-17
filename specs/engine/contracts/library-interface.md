# Seam: library interface

Provider: autoversioner AUTOVERSIONER-ENGINE-R001.11
Consumer: repository-manager RM-RELEASE-R011

## Wire shape

repository-manager imports the top-level module. It calls `detect`, `check`, `plan` and `apply` for one repository, `plan_range` and `references` for one dependency, and `admits`, `new_spec` and `contract_range` for specifier arithmetic. Every result is a frozen dataclass with `to_dict`. Paths in a result are repository-relative with `/`.

## Refusal codes

One error type carries a code: `no-source`, `ambiguous`, `malformed`, `bad-version`, `drift`, `downgrade`, `stale`, `dirty`, `symlink`, `tag-exists`, `write-failed`, `git-failed` or `no-dependency`.

## Authoritative types

`autoversioner/model.py` holds the result types. `autoversioner/errors.py` holds the codes.

## Test vectors

`tests/test_ranges_refs.py` and `tests/test_places.py` hold one case per result and per refusal.
