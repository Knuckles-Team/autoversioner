"""The command line: a thin layer over the library. Every command can print JSON."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from autoversioner import apply, check, detect, plan, plan_range, released_versions, tag_current
from autoversioner.errors import AutoversionerError
from autoversioner.model import CheckReport, Plan, Project

RELEASED_HELP = "compare with the package index and the version tags: the version must be higher than every non-yanked release (refuses when the index cannot be reached)"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="autoversioner", description="Read, check and change the version of one repository.")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", type=Path, default=Path.cwd(), help="repository root (default: the current directory)")
    common.add_argument("--json", action="store_true", help="print one JSON document")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("show", parents=[common], help="print the version and the places that carry it")
    chk = sub.add_parser("check", parents=[common], help="exit 1 unless every place agrees and no older version remains in the tree; writes nothing")
    chk.add_argument("--released", action="store_true", help=RELEASED_HELP)
    chk.add_argument("--previous", action="append", default=[], metavar="VERSION", help="an older version that must not remain anywhere (repeatable)")
    chk.add_argument("--no-tags", action="store_true", help="do not treat the repository's own lower version tags as older versions")
    for name, text in (
        ("plan", "print the files a change would touch; write nothing"),
        ("bump", "change the version in every place"),
        ("set", "force every place to one version"),
    ):
        step = sub.add_parser(name, parents=[common], help=text)
        step.add_argument("target", help="major, minor, patch, or X.Y.Z[.devN]")
        if name != "plan":
            step.add_argument("--commit", action="store_true", help="commit the change with the repository's hooks; a failed hook leaves every file as it was")
            step.add_argument("--tag", action="store_true", help="also tag the new version (annotated, never moved); needs --commit")
            step.add_argument("--allow-dirty", action="store_true", help="edit files that have uncommitted changes")
            step.add_argument("--message", help="commit message")
        step.add_argument("--released", action="store_true", help=RELEASED_HELP)
        step.add_argument("--date", help="date for a new changelog heading (YYYY-MM-DD)")
    sub.add_parser("tag", parents=[common], help="tag the current version")
    rng = sub.add_parser("range", parents=[common], help="rewrite the range of one dependency by the contract policy")
    rng.add_argument("dependency")
    rng.add_argument("--floor", required=True)
    rng.add_argument("--ceiling")
    rng.add_argument("--apply", action="store_true", dest="write")
    rng.add_argument("--allow-dirty", action="store_true")
    return parser


def _show(project: Project) -> str:
    lines = [project.version, f"source: {project.source.path} ({project.source_kind})"]
    lines += [f"mirror: {p.path} ({p.kind})" for p in project.mirrors]
    lines += [f"extra:  {p.path} ({p.reason})" for p in project.extras]
    lines += [f"note:   {n}" for n in project.notes]
    return "\n".join(lines)


def _plan_text(plan_: Plan) -> str:
    if plan_.noop:
        return "\n".join([f"{plan_.new}: nothing to change", *[f"  note: {n}" for n in plan_.notes]])
    lines = [f"{plan_.old} -> {plan_.new}"]
    for edit in plan_.edits:
        lines.append(f"  {edit.path}: " + ", ".join(f"{c.old} -> {c.new}" for c in edit.changes))
    lines += [f"  skipped {s}" for s in plan_.skipped]
    lines += [f"  note: {n}" for n in plan_.notes]
    return "\n".join(lines)


def _report_text(report: CheckReport) -> str:
    if report.ok:
        return f"ok: {len(report.places)} place(s) agree on {report.version}"
    return "\n".join(report.problems)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    out = sys.stdout
    try:
        if args.command == "show":
            project = detect(args.root)
            print(json.dumps(project.to_dict(), indent=2) if args.json else _show(project), file=out)
        elif args.command == "check":
            report = check(args.root, released=released_versions(args.root) if args.released else None, previous=args.previous, tags=not args.no_tags)
            print(json.dumps(report.to_dict(), indent=2) if args.json else _report_text(report), file=out)
            return 0 if report.ok else 1
        elif args.command in ("plan", "bump", "set"):
            result = plan(args.root, args.target, repair=args.command == "set", date=args.date, released=released_versions(args.root) if args.released else None)
            if args.command == "plan":
                print(json.dumps(result.to_dict(), indent=2) if args.json else _plan_text(result), file=out)
            else:
                receipt = apply(result, allow_dirty=args.allow_dirty, commit=args.commit, tag=args.tag, message=args.message)
                print(json.dumps(receipt.to_dict(), indent=2) if args.json else _plan_text(result), file=out)
        elif args.command == "tag":
            receipt = tag_current(args.root)
            print(json.dumps(receipt.to_dict(), indent=2) if args.json else f"tagged {receipt.tag}", file=out)
        elif args.command == "range":
            result = plan_range(args.root, args.dependency, args.floor, args.ceiling)
            if args.write:
                apply(result, allow_dirty=args.allow_dirty)
            print(json.dumps(result.to_dict(), indent=2) if args.json else _plan_text(result), file=out)
    except AutoversionerError as exc:
        if getattr(args, "json", False):
            print(json.dumps(exc.to_dict(), indent=2), file=out)
        else:
            print(f"autoversioner: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
