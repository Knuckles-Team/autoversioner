# Autoversioner constitution

This repository inherits the [organization constitution](https://github.com/Knuckles-Team/pipelines/blob/main/.specify/memory/constitution.md). Every article of that constitution applies here. This file adds only the rules and limits of this repository.

**Inherits**: organization constitution | **Version**: 1.1.0 | **Ratified**: 2026-12-17 | **Last amended**: 2026-12-17

## Organization standards

- [Spec standard](https://github.com/Knuckles-Team/pipelines/blob/main/reference/spec-standard.md): one owning spec per capability, computed states, `Spec:` trailers.
- [Ecosystem boundaries](https://github.com/Knuckles-Team/pipelines/blob/main/reference/ecosystem-boundaries.md): which repository owns which requirement.
- [Wording standard](https://github.com/Knuckles-Team/pipelines/blob/main/reference/ste.md): sentences of 20 words or fewer, with `must`, `should`, or `may`.

## Repository articles

### R-I. The standard library only

The package has no run-time dependency and imports no ecosystem package. The tool that bumps a core repository must install when that repository cannot.

**Enforced by:** `dependencies = []` in `pyproject.toml` and `tests/test_contract.py::test_the_package_imports_only_the_standard_library`.

**Plan check:** Does the change add a dependency or an import outside the standard library?

### R-II. One repository, never across repositories

The tool versions the files of one repository. Order, dependents, validation, release and deployment across repositories belong to repository-manager, which imports this library. The one network read is the comparison with the released versions of this repository's own package (the index and the version tags), made only when a caller asks for it with `released`; a failed read is a refusal, never a silent pass.

**Enforced by:** `tests/test_contract.py::test_no_network_or_cross_repository_call_exists`.

**Plan check:** Does the change reach a second repository, or the network outside `autoversioner/released.py`?

### R-III. A plan is verified before a byte is written

Every edit is computed in memory, read back as a whole, and written atomically, or nothing is written. A drifted, dirty or stale state is refused.

**Enforced by:** `tests/test_apply.py` and `tests/test_places.py`.

**Plan check:** Does a new place or command keep the all-or-nothing and refusal behaviour?

### R-IV. Structure, not text search

A place that carries the version is found from project metadata and edited by span. The only text that is rewritten is a template a repository declares with a reason. A read of the whole tree may refuse a change that leaves an older version behind, and a declared exclusion with a reason is the only way past it. This amends R-IV in 1.1.0: the sweep never writes, and it closes the gap where a file nobody listed kept the old number.

**Enforced by:** `tests/test_places.py::test_only_the_project_table_version_changes` and `tests/test_sweep.py::test_an_unlisted_file_that_names_the_version_refuses_the_bump`.

**Plan check:** Does a new place come from metadata, or from a declared template with a reason?

### R-V. One result on every platform

Output and edits do not depend on the operating system: line endings, byte-order marks and path separators are preserved or normalised the same way.

**Enforced by:** `tests/test_apply.py::test_crlf_files_keep_their_line_endings`.

**Plan check:** Does the change behave the same with CRLF files and backslash paths?

## Governance

An amendment changes the version above, names the article and states the reason in the commit that makes it.
