"""launchpad — sets up a programme and applies what each repo's pinned prayog-skills declares.

  apply [--repo X]       render every managed repo with its own pin; land the content, then the forge state
  add-repo NAME          create a repo of the setup file: foundation, constitution, harness, protection last
  archive-repo NAME      stop managing a repo the setup file marks archived
  status [--repo X]      desired (the manifests) against live
  doctor                 the org's token, what the setup needs of each repo and team, the Actions policy
  org add ORG [--host H] the kickoff: store the org's setup token (a PAT) and check what it may do
  register NAME --meta M the kickoff: name the programme whose meta clone is M
  clients                the programmes on this machine

The setup facts are `<meta>/.prayog/setup-<org>.yaml` (docs/setup-file.md); the token is the org's
(`~/.config/launchpad/env.d/<org>.env`). apply, add-repo and archive-repo print the plan unless --apply is given.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from launchpad import __version__, clients
from launchpad.clients import ClientRegistryError
from launchpad.github_client import GITHUB_COM, GitHubClient, GitHubError


def _meta(args: argparse.Namespace) -> Path:
    if args.meta:
        return Path(args.meta).expanduser().resolve()
    client = clients.resolve_client_id(args.client)
    if not client:
        raise ClientRegistryError("no programme: pass --client <name> or --meta <meta clone> (launchpad clients)")
    return clients.meta_path(client)


def _gh(org: str, writes: bool) -> GitHubClient:
    """The org's setup token — the same for --meta and --client."""
    return GitHubClient(clients.org_token(org), host=clients.org_host(org), dry_run=not writes)


def _print(report: dict[str, list[str]] | list[str], verb: str) -> int:
    """One section per repo; the exit status is 1 when status finds drift, or a repo's setup was refused."""
    sections = report if isinstance(report, dict) else {"": report}
    for name, lines in sections.items():
        if name:
            print(f"{name}: {'in step' if not lines else ''}")
        for line in lines:
            print(f"  {verb}{line}")
    if verb == "drift: ":
        return 1 if any(sections.values()) else 0
    return 1 if any(l.startswith("refused: ") for lines in sections.values() for l in lines) else 0


def _programme(args: argparse.Namespace, writes: bool):
    from launchpad import programme
    from launchpad.setup_file import find_setup_file, load_setup
    meta = _meta(args)
    return programme.load(meta, _gh(load_setup(find_setup_file(meta)).org, writes))


def cmd_apply(args: argparse.Namespace) -> int:
    from launchpad import programme
    rc = _print(programme.apply_programme(_programme(args, args.apply), args.repo, args.apply),
                "" if args.apply else "would change: ")
    if not args.apply:
        print("dry run — pass --apply to make these changes")
    return rc


def cmd_add_repo(args: argparse.Namespace) -> int:
    from launchpad import programme
    return _print(programme.add_repo(_programme(args, args.apply), args.name, args.apply),
                  "" if args.apply else "would change: ")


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
    from launchpad import kickoff, programme
    from launchpad.setup_file import find_setup_file, load_setup
    setup = load_setup(find_setup_file(_meta(args)))
    print(f"setup file: {setup.path} ({len(setup.repos)} repos)")
    print(f"token: {clients.token_file(setup.org)}")
    with _gh(setup.org, False) as gh:
        login, notes, problems = kickoff.check_token(gh, setup.org)
        print(f"org {setup.org} on {gh.host}: as {login or '(no login)'}")
        if not problems:  # what the setup needs of each repo: its pins render the workflows (the actions used)
            p = programme.load(setup.meta_dir, gh)
            more, problems = kickoff.check_repos(gh, setup.org, login, {n: r.manifest for n, r in p.rendered.items()},
                                                 setup.teams)
            notes += more
            problems += kickoff.check_evaluator(p)
    for line in [*notes, *kickoff.shared_with(setup, clients.programmes()), kickoff.windows_note()]:
        if line:
            print(f"  note: {line}")
    for line in problems:
        print(f"  FAIL  {line}")
    return 1 if problems else 0


def cmd_org_add(args: argparse.Namespace) -> int:
    """Store the org's setup token once it is checked; nothing is written for a token that cannot set the org up."""
    import getpass

    from launchpad import kickoff
    token = (getpass.getpass(f"setup token (PAT) for {args.org}: ") if sys.stdin.isatty()
             else sys.stdin.readline()).strip()
    if not token:
        raise ClientRegistryError(f"no token given — paste the PAT for {args.org}")
    with GitHubClient(token, host=args.host, dry_run=False) as gh:
        login, notes, problems = kickoff.check_token(gh, args.org)
    for line in notes:
        print(f"  note: {line}")
    if problems:
        for line in problems:
            print(f"  FAIL  {line}", file=sys.stderr)
        return 1
    print(f"org {args.org}: token of {login} stored in {clients.write_org_token(args.org, token, args.host)}")
    return 0


def cmd_register(args: argparse.Namespace) -> int:
    from launchpad.setup_file import find_setup_file, load_setup
    meta = Path(args.meta).expanduser().resolve()
    setup = load_setup(find_setup_file(meta))
    clients.register(args.name, meta)
    print(f"programme {args.name}: {meta} (org {setup.org})")
    if not clients.token_file(setup.org).is_file():
        print(f"  next: launchpad org add {setup.org}")
    return 0


def cmd_clients(args: argparse.Namespace) -> int:
    print(clients.format_clients_table())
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
    sub.add_parser("doctor", help="the org's token, what the setup needs of each repo and team, the Actions policy"
                   ).set_defaults(func=cmd_doctor)
    org = sub.add_parser("org", help="the org's setup token").add_subparsers(dest="org_command", required=True)
    p = org.add_parser("add", help="store and check the org's setup token (read from the prompt or stdin)")
    p.add_argument("org")
    p.add_argument("--host", default=GITHUB_COM, help="the org's GitHub: an Enterprise Server's host, or "
                                                       "<name>.ghe.com (default: github.com)")
    p.set_defaults(func=cmd_org_add)
    p = sub.add_parser("register", help="name a programme by its meta clone")
    p.add_argument("name")
    p.add_argument("--meta", dest="meta", required=True, help="the programme's meta clone")
    p.set_defaults(func=cmd_register)
    sub.add_parser("clients", help="the programmes on this machine").set_defaults(func=cmd_clients)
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
