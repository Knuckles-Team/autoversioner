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

### User Story 3 - Catch every instance of the previous version (Priority: P1)

A maintainer cuts a release. The previous version may sit in a file nobody listed, so the tool must find it, or refuse and say where. This stops a release branch from carrying the old number.

**Acceptance Scenarios**:

1. **Given** a repository where an unlisted file names the previous version, **When** the maintainer bumps, **Then** the tool refuses with the file and line and writes nothing.
2. **Given** a third-party pin, a changelog entry or a longer version such as `1.2.30`, **When** the maintainer bumps, **Then** none of them is rewritten or counted.
3. **Given** a failed commit hook, **When** the maintainer bumps with commit and tag, **Then** no commit, no tag and no changed file remain.
4. **Given** a release gate, **When** it runs check, **Then** every stale older version in the tree is listed and the exit code is 1.

### Edge Cases

- A file uses CRLF line endings or a byte-order mark: the edit changes only the version text.
- A repository has no version source, or two: the tool refuses with `no-source` or `ambiguous`.
- A version that looks like a date, such as `10.2.3`, is an ordinary version.
- A tag already exists: the tool refuses and never moves it.
- A file names the previous version and no place covers it: the tool refuses with `unlisted`, listing file and line, until the file is declared or excluded with a reason.
- `1.2.3` appears inside `11.2.3`, `1.2.30` or `1.2.3.1`: it is another token and is not matched.

## Requirements

- **FR-001**: The tool finds the one source and its mirrors from project metadata. Rows: `AUTOVERSIONER-ENGINE-R001.1`, `AUTOVERSIONER-ENGINE-R001.2`, `AUTOVERSIONER-ENGINE-R001.9`.
- **FR-002**: The tool checks, plans and applies a change all or nothing, and repeats safely. Rows: `AUTOVERSIONER-ENGINE-R001.3`, `AUTOVERSIONER-ENGINE-R001.4`, `AUTOVERSIONER-ENGINE-R001.5`, `AUTOVERSIONER-ENGINE-R001.6`, `AUTOVERSIONER-ENGINE-R001.7`, `AUTOVERSIONER-ENGINE-R001.8`.
- **FR-003**: The tool lists and rewrites dependency ranges. Rows: `AUTOVERSIONER-ENGINE-R001.10`, `AUTOVERSIONER-ENGINE-R001.11`.
- **FR-004**: The command line and the package are thin and dependency-free. Rows: `AUTOVERSIONER-ENGINE-R001.12`, `AUTOVERSIONER-ENGINE-R001.13`, `AUTOVERSIONER-ENGINE-R001.14`, `AUTOVERSIONER-ENGINE-R001.15`.
- **FR-005**: A version tag publishes the package and a push to main publishes nothing. Rows: `AUTOVERSIONER-ENGINE-R001.16`.
- **FR-006**: A version is compared with the released versions before it is published. Rows: `AUTOVERSIONER-ENGINE-R001.17`.
- **FR-007**: The tool finds every occurrence of the previous version in the whole tree, by type, and refuses what nothing rewrites. Rows: `AUTOVERSIONER-ENGINE-R001.18`, `AUTOVERSIONER-ENGINE-R001.19`, `AUTOVERSIONER-ENGINE-R001.20`, `AUTOVERSIONER-ENGINE-R001.21`, `AUTOVERSIONER-ENGINE-R001.24`.
- **FR-008**: A commit follows its hooks, a tag follows its commit, and check reports stale versions. Rows: `AUTOVERSIONER-ENGINE-R001.22`, `AUTOVERSIONER-ENGINE-R001.23`, `AUTOVERSIONER-ENGINE-R001.25`.

## Success Criteria

- **SC-001**: After a bump, a check over the same repository exits 0 on Linux, macOS and Windows. Rows: `AUTOVERSIONER-ENGINE-R001.14`.
- **SC-002**: A failed write leaves zero changed bytes. Rows: `AUTOVERSIONER-ENGINE-R001.5`.
- **SC-003**: The package installs with no other package. Rows: `AUTOVERSIONER-ENGINE-R001.15`.
- **SC-004**: After a bump, no older version of the repository remains outside a declared exclusion. Rows: `AUTOVERSIONER-ENGINE-R001.18`.

## Assumptions

- A refusal code is written in upper snake case in rows (`NO_SOURCE`). The library emits the same word in lower case with hyphens (`no-source`).
- A repository keeps one version, in one of the supported source formats.
- A caller that needs more than one repository uses repository-manager, which imports this library.
