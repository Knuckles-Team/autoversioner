# AUTOVERSIONER-ENGINE — Implementation tasks

Governing spec: [spec.md](spec.md). Design: [plan.md](plan.md). Rows: [requirements.md](requirements.md).

- [ ] T001 [US1] AUTOVERSIONER-ENGINE-R001.1 Detect the source and its mirrors.
- [ ] T002 [US1] AUTOVERSIONER-ENGINE-R001.2 Every supported source format.
- [ ] T003 [US1] AUTOVERSIONER-ENGINE-R001.3 Check names every disagreeing place.
- [ ] T004 [US1] AUTOVERSIONER-ENGINE-R001.4 A plan is pure and verified.
- [ ] T005 [US1] AUTOVERSIONER-ENGINE-R001.5 Apply is all or nothing.
- [ ] T006 [US1] AUTOVERSIONER-ENGINE-R001.6 Repeating a bump changes nothing.
- [ ] T007 [US1] AUTOVERSIONER-ENGINE-R001.7 Line endings and paths are the same on every platform.
- [ ] T008 [US1] AUTOVERSIONER-ENGINE-R001.8 Unsafe states are refused.
- [ ] T009 [US1] AUTOVERSIONER-ENGINE-R001.9 Declared extra places carry a reason.
- [ ] T010 [US1] AUTOVERSIONER-ENGINE-R001.10 Rewrite one dependency range.
- [ ] T011 [US1] AUTOVERSIONER-ENGINE-R001.11 List every reference to a dependency.
- [ ] T012 [US1] AUTOVERSIONER-ENGINE-R001.12 The command line prints JSON and exit codes.
- [ ] T013 [US1] AUTOVERSIONER-ENGINE-R001.13 Wiring: the console script calls the library.
- [ ] T014 [US1] AUTOVERSIONER-ENGINE-R001.14 Hot-path proof: a bump through the command line.
- [ ] T015 [US1] AUTOVERSIONER-ENGINE-R001.15 The package uses only the standard library.
- [ ] T016 [US1] AUTOVERSIONER-ENGINE-R001.16 A version tag publishes and a push to main publishes nothing.
- [ ] T017 [US1] AUTOVERSIONER-ENGINE-R001.17 A version is compared with the released versions: `released.py` reads the index and tags, `check` and `plan` take the result, the CLI exposes `--released`, and the release workflow runs it before the publish.
- [ ] T018 [US3] AUTOVERSIONER-ENGINE-R001.18 Every occurrence of the previous version is rewritten or named.
- [ ] T019 [US3] AUTOVERSIONER-ENGINE-R001.19 A version is matched as a whole token.
- [ ] T020 [US3] AUTOVERSIONER-ENGINE-R001.20 Each occurrence has a type, and only our own are counted.
- [ ] T021 [US3] AUTOVERSIONER-ENGINE-R001.21 A lock entry of our own package is moved or refused with the command.
- [ ] T022 [US3] AUTOVERSIONER-ENGINE-R001.22 A commit follows its hooks and a tag follows its commit.
- [ ] T023 [US3] AUTOVERSIONER-ENGINE-R001.23 Check reports a stale older version anywhere.
- [ ] T024 [US3] AUTOVERSIONER-ENGINE-R001.24 Every spelling and every package of one repository is covered.
- [ ] T025 [US3] AUTOVERSIONER-ENGINE-R001.25 A bump commit passes the commit rules unaided.
