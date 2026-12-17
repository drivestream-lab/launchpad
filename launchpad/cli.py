"""launchpad — sets up a programme and applies what each repo's pinned prayog-skills declares.

  apply [--repo X]       render every managed repo with its own pin; land the content, then the forge state
  add-repo NAME          create a repo of the setup file: foundation, constitution, harness, protection last
  archive-repo NAME      stop managing a repo the setup file marks archived
  status [--repo X]      desired (the manifests) against live
  doctor                 the token, the org and the setup file
  clients | whoami

The setup facts are `<meta>/.prayog/setup-<org>.yaml` (docs/setup-file.md). apply, add-repo and archive-repo
print the plan unless --apply is given.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from launchpad import __version__
from launchpad.clients import ClientRegistryError, apply_client_context, format_clients_table, meta_path
from launchpad.github_client import GitHubClient, GitHubError


def _meta(args: argparse.Namespace) -> Path:
    if args.meta:
        return Path(args.meta).expanduser().resolve()
    client = apply_client_context(args.client)
    if not client:
        raise ClientRegistryError("no programme: pass --meta <meta clone> or --client <id> (launchpad clients)")
    return meta_path(client)


def _print(report: dict[str, list[str]] | list[str], verb: str) -> int:
    """One section per repo; the exit status is 1 when status finds drift."""
    sections = report if isinstance(report, dict) else {"": report}
    for name, lines in sections.items():
        if name:
            print(f"{name}: {'in step' if not lines else ''}")
        for line in lines:
            print(f"  {verb}{line}")
    return 1 if verb == "drift: " and any(sections.values()) else 0


def _programme(args: argparse.Namespace, writes: bool):
    from launchpad import programme
    return programme.load(_meta(args), GitHubClient(dry_run=not writes))


def cmd_apply(args: argparse.Namespace) -> int:
    from launchpad import programme
    _print(programme.apply_programme(_programme(args, args.apply), args.repo, args.apply),
           "" if args.apply else "would change: ")
    if not args.apply:
        print("dry run — pass --apply to make these changes")
    return 0


def cmd_add_repo(args: argparse.Namespace) -> int:
    from launchpad import programme
    _print(programme.add_repo(_programme(args, args.apply), args.name, args.apply), "" if args.apply else "would change: ")
    return 0


def cmd_archive_repo(args: argparse.Namespace) -> int:
    from launchpad import programme
    _print(programme.archive_repo(_programme(args, args.apply), args.name, args.apply),
           "" if args.apply else "would change: ")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    from launchpad import programme
    from launchpad.github_client import cached_reads
    with cached_reads():  # status only reads: each GitHub read is made once
        return _print(programme.status(_programme(args, False), args.repo), "drift: ")


def cmd_doctor(args: argparse.Namespace) -> int:
    from launchpad.setup_file import find_setup_file, load_setup
    setup = load_setup(find_setup_file(_meta(args)))
    with GitHubClient(dry_run=False) as gh:
        print(f"token: {gh.whoami()}")
        print(f"org {setup.org}: {'reachable' if gh.org_ok(setup.org) else 'not reachable — check the token’s org access'}")
    print(f"setup file: {setup.path} ({len(setup.repos)} repos)")
    return 0


def cmd_clients(args: argparse.Namespace) -> int:
    print(format_clients_table())
    return 0


def cmd_whoami(args: argparse.Namespace) -> int:
    apply_client_context(args.client)
    with GitHubClient(dry_run=False) as gh:
        print(gh.whoami())
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="launchpad", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=f"launchpad {__version__}")
    parser.add_argument("--client", default="", help="the programme in ~/.config/launchpad/clients.yaml")
    parser.add_argument("--meta", default="", help="the meta clone (instead of --client)")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("apply", help="apply every managed repo's manifest")
    p.add_argument("--repo", action="append", default=[], help="only this repo (repeatable)")
    p.add_argument("--apply", action="store_true")
    p.set_defaults(func=cmd_apply)
    for name, func, help_ in (("add-repo", cmd_add_repo, "create and set up a repo of the setup file"),
                              ("archive-repo", cmd_archive_repo, "archive a repo the setup file marks archived")):
        p = sub.add_parser(name, help=help_)
        p.add_argument("name")
        p.add_argument("--apply", action="store_true")
        p.set_defaults(func=func)
    p = sub.add_parser("status", help="desired against live")
    p.add_argument("--repo", action="append", default=[])
    p.set_defaults(func=cmd_status)
    sub.add_parser("doctor", help="the token, the org and the setup file").set_defaults(func=cmd_doctor)
    sub.add_parser("clients", help="the programmes on this machine").set_defaults(func=cmd_clients)
    sub.add_parser("whoami", help="the token's login").set_defaults(func=cmd_whoami)
    return parser


def main(argv: list[str] | None = None) -> int:
    from launchpad.github import ForgeError
    from launchpad.pins import RenderError
    from launchpad.setup_file import SetupError
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (SetupError, RenderError, ForgeError, ClientRegistryError, GitHubError) as e:
        print(f"FAIL  {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
