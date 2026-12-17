# AUTOVERSIONER-ENGINE — Version engine

Owner: autoversioner. Cross-repo IDs: none.

## Delivery mapping

Component: engine
Part: autoversioner.engine — Version engine

## User Scenarios & Testing

### User Story 1 - Change a version everywhere or nowhere (Priority: P1)

A maintainer or a release tool changes the version of one repository. Every file that carries it must agree afterwards, or the repository must stay as it was. This stops a release from shipping with the wrong number.

**Acceptance Scenarios**:

1. **Given** a repository whose manifest, lock file and image pin carry one version, **When** the maintainer bumps the minor part, **Then** every place carries the new version and a check passes.
2. **Given** a repository where one place disagrees, **When** the maintainer plans a bump, **Then** the tool refuses and names the place.
3. **Given** a write that fails part way, **When** the tool stops, **Then** every file has its original bytes.

### User Story 2 - Move a dependency range (Priority: P2)

A release tool moves the range of one dependency in many repositories. It lists every reference first, then rewrites the ranges by one policy.

**Acceptance Scenarios**:

1. **Given** a repository that names a dependency in several files, **When** the tool lists references, **Then** each file, line, specifier and resolved version is returned and nothing is written.
2. **Given** the same repository, **When** the tool rewrites the range, **Then** only that dependency changes and lock files stay.

### Edge Cases

- A file uses CRLF line endings or a byte-order mark: the edit changes only the version text.
- A repository has no version source, or two: the tool refuses with `no-source` or `ambiguous`.
- A version that looks like a date, such as `10.2.3`, is an ordinary version.
- A tag already exists: the tool refuses and never moves it.

## Requirements

- **FR-001**: The tool finds the one source and its mirrors from project metadata. Rows: `AUTOVERSIONER-ENGINE-R001.1`, `AUTOVERSIONER-ENGINE-R001.2`, `AUTOVERSIONER-ENGINE-R001.9`.
- **FR-002**: The tool checks, plans and applies a change all or nothing, and repeats safely. Rows: `AUTOVERSIONER-ENGINE-R001.3`, `AUTOVERSIONER-ENGINE-R001.4`, `AUTOVERSIONER-ENGINE-R001.5`, `AUTOVERSIONER-ENGINE-R001.6`, `AUTOVERSIONER-ENGINE-R001.7`, `AUTOVERSIONER-ENGINE-R001.8`.
- **FR-003**: The tool lists and rewrites dependency ranges. Rows: `AUTOVERSIONER-ENGINE-R001.10`, `AUTOVERSIONER-ENGINE-R001.11`.
- **FR-004**: The command line and the package are thin and dependency-free. Rows: `AUTOVERSIONER-ENGINE-R001.12`, `AUTOVERSIONER-ENGINE-R001.13`, `AUTOVERSIONER-ENGINE-R001.14`, `AUTOVERSIONER-ENGINE-R001.15`.
- **FR-005**: A version tag publishes the package and a push to main publishes nothing. Rows: `AUTOVERSIONER-ENGINE-R001.16`.
- **FR-006**: A version is compared with the released versions before it is published. Rows: `AUTOVERSIONER-ENGINE-R001.17`.

## Success Criteria

- **SC-001**: After a bump, a check over the same repository exits 0 on Linux, macOS and Windows. Rows: `AUTOVERSIONER-ENGINE-R001.14`.
- **SC-002**: A failed write leaves zero changed bytes. Rows: `AUTOVERSIONER-ENGINE-R001.5`.
- **SC-003**: The package installs with no other package. Rows: `AUTOVERSIONER-ENGINE-R001.15`.

## Assumptions

- A refusal code is written in upper snake case in rows (`NO_SOURCE`). The library emits the same word in lower case with hyphens (`no-source`).
- A repository keeps one version, in one of the supported source formats.
- A caller that needs more than one repository uses repository-manager, which imports this library.
