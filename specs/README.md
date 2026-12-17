# autoversioner specifications

These specs follow the ecosystem [spec standard](https://github.com/Knuckles-Team/pipelines/blob/main/reference/spec-standard.md). One spec owns each capability. A contributor must extend an existing spec before a new one.

## Owner map

| Prefix | Owner |
|---|---|
| `AUTOVERSIONER` | The version of one repository: detect, check, plan, apply, ranges and references |

- [`AUTOVERSIONER-ENGINE`](engine/spec.md) — Change the version of one repository everywhere or nowhere, and list or rewrite one dependency range.
