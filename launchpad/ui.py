"""Terminal UI helpers for launchpad CLI output."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import TextIO

# Text between side borders: "║  " … " ║"
INNER_WIDTH = 60


def shorten_path(path: str | Path, *, base: Path | None = None) -> str:
    """Display path with ~ for home and optional relative form under *base*."""
    p = Path(path).expanduser()
    try:
        home = Path.home()
        if p.is_relative_to(home):
            rel = p.relative_to(home)
            return "~/" + rel.as_posix()
    except (ValueError, AttributeError, RuntimeError):
        pass

    if base is not None:
        try:
            base_resolved = base.expanduser().resolve()
            resolved = p.resolve()
            if resolved.is_relative_to(base_resolved):
                return resolved.relative_to(base_resolved).as_posix()
        except (ValueError, AttributeError, RuntimeError, OSError):
            pass

    return p.as_posix()


def wrap_next_line(line: str, width: int = INNER_WIDTH) -> list[str]:
    """Wrap a single NEXT hint line, preferring breaks at `` && ``."""
    if len(line) <= width:
        return [line]

    chunks: list[str] = []
    rest = line.strip()
    while rest:
        if len(rest) <= width:
            chunks.append(rest)
            break

        split_at = -1
        for marker in (" && ", " | "):
            idx = rest.rfind(marker, 0, width + 1)
            if idx > 0:
                split_at = idx + len(marker)
                break

        if split_at <= 0:
            idx = rest.rfind(" ", 0, width + 1)
            if idx <= 0:  # one token longer than the box (a path): keep it whole, never split a word
                idx = rest.find(" ", width)
                idx = idx if idx > 0 else len(rest)
            split_at = idx

        chunk = rest[:split_at].rstrip()
        if chunk:
            chunks.append(chunk)
        rest = rest[split_at:].lstrip()

    return chunks or [line[:width]]


def _body_row(text: str, width: int = INNER_WIDTH) -> str:
    return f"║  {text:<{width}} ║"


def _border(width: int = INNER_WIDTH) -> str:
    return "═" * (len(_body_row("", width)) - 2)


# commands that act on a programme (onboard, clients and whoami do not)
_CLIENT_COMMANDS = ("doctor", "status", "init-client", "apply-scaffold", "apply-harness", "apply-forge-templates",
                    "apply-gates", "apply-rulesets", "board-bind", "reset-harness")


def with_client(line: str) -> str:
    """Every launchpad command a NEXT box names targets the programme in use.

    With several programmes on one machine, a pasted command without --client
    resolves the default client and acts on another programme. So the client
    in use (LAUNCHPAD_CLIENT) goes into every `launchpad …` command here, once,
    and a `--client <id>` placeholder becomes the real id."""
    import re
    cid = os.environ.get("LAUNCHPAD_CLIENT", "").strip()
    if not cid:
        return line
    line = line.replace("--client <id>", f"--client {cid}")

    def add(m: "re.Match[str]") -> str:
        return f"launchpad --client {cid} {m.group(1)}"
    return re.sub(r"\blaunchpad\s+(" + "|".join(_CLIENT_COMMANDS) + r")\b", add, line)


class _ClientStream:
    """A text stream that runs every write through with_client (errors, ✗ rows, tips — not only NEXT)."""

    def __init__(self, inner: TextIO) -> None:
        self._inner = inner

    def write(self, s: str) -> int:
        self._inner.write(with_client(s))
        return len(s)

    def __getattr__(self, name: str):
        return getattr(self._inner, name)


class client_output:
    """Context manager: while a command runs, stdout and stderr name the client in use."""

    def __enter__(self):
        self._saved = (sys.stdout, sys.stderr)
        sys.stdout, sys.stderr = _ClientStream(sys.stdout), _ClientStream(sys.stderr)
        return self

    def __exit__(self, *exc):
        sys.stdout, sys.stderr = self._saved
        return False


def format_next_box(lines: list[str]) -> str:
    """Format a bordered NEXT block with wrapped, width-aligned rows. A token longer than the box (a long
    path) is never cut — the command must paste whole — so the box widens to hold it."""
    wrapped: list[str] = []
    lines = [with_client(ln) for ln in lines]
    width = max([INNER_WIDTH, *(len(w) for ln in lines for w in ln.split())])
    for line in lines:
        if not line.strip():
            wrapped.append("")
        else:
            wrapped.extend(wrap_next_line(line.strip(), width))

    border = _border(width)
    rows = [
        f"╔{border}╗",
        _body_row("NEXT:", width),
        f"╠{border}╣",
    ]
    rows.extend(_body_row(line, width) for line in wrapped)
    rows.append(f"╚{border}╝")
    return "\n".join(rows)


def print_next_box(lines: list[str], *, file: TextIO | None = None) -> None:
    """Print a blank line and a NEXT box."""
    out = file or sys.stdout
    print(file=out)
    print(format_next_box(lines), file=out)
