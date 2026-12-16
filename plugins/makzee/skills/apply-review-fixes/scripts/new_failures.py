#!/usr/bin/env python3
"""Report check failures in CURRENT that the fix introduced, relative to BASELINE.

    new_failures.py BASELINE CURRENT      (run from the directory the check ran in)

Both files hold a check command's combined output followed by an `exit=<code>`
line, as SKILL.md Step 1 writes them. BASELINE must be the output for the tree at
HEAD, CURRENT the output for the working tree. Prints one line per new failure;
exits 1 if there are any, 0 if there are none, 2 if an input is malformed.

A pre-existing diagnostic excuses a current one only if it has the same file and
message AND sits on the same source line: each baseline line is followed through
the fix (HEAD's file vs the working file) to where it is now. Lines the fix left
alone, re-indented, edited or moved keep their identity however far they went (an
edited line is followed to its most similar successor, a moved one to an
identical line); a diagnostic on a line the fix wrote is new even if its message
matches an old one, bar a net-zero swap inside a rewritten block. When a file's two
versions can't be read (no git, unresolvable path), that file falls back to
matching by file and message alone.

Lines that name no file -- `Found 3 errors.`, `error: could not compile ... due
to 2 previous errors`, timings, tsc's per-file error table -- are status, not
diagnostics. They only surface when the check got worse with no new located
diagnostic to show for it: it started failing, or it still fails but stopped
reporting diagnostics at all.

Recognised location formats:
  file:line[:col] anywhere in a line    (go, mypy, ruff concise, dart, tsc --pretty)
  file(line,col)                         (tsc)
  header line, then `--> file:line:col`  (rustc/cargo, ruff's default format)
  file-path line, then `  line:col ...`  (ESLint stylish)

Known blind spots: a warning rustc hid behind type errors (it skips lints until they're fixed), or one past go's 10-error cutoff, is reported as new when a fix makes it visible; so is a pre-existing diagnostic whose message changes because the fix edits what it quotes (`Line too long (130 > 88)`, a renamed variable), and every diagnostic in a file the fix moves or renames. So is one on a line the fix rewrites heavily while also adding or removing lines beside it (too little of the line survives to follow it). Conversely, a net-zero swap isn't caught: a fix that removes a problem and writes the same problem (same file and message) on an identical line anywhere in the file, on a line that resembles the old one more than its own edit does, or at the same offset of a block rewritten to the same length. A new error that names no file (e.g. a config error) isn't caught while the check was already failing and still reports diagnostics. If a file's old or new text can't be read, that file is matched by file and message only.
"""
from __future__ import annotations

import difflib
import re
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

# Colour/OSC escapes and stray control bytes; tools colour output even when redirected.
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|[\x00-\x08\x0b-\x1f\x7f]")
# A path: no spaces/colons/brackets, contains a letter and a `.` or `/`.
PATH = r"(?=[^\s:()]*[A-Za-z])[^\s:()'\"`,]*[./][^\s:()'\"`,]*"
INLINE_POS = re.compile(rf"(?P<p>{PATH}):(?P<l>\d+)(?::\d+)?(?!\d)|(?P<q>{PATH})\((?P<m>\d+),\d+\)")
ARROW = re.compile(rf"^\s*-->\s*(?P<p>{PATH}):(?P<l>\d+)(?::\d+)?\s*$")
STYLISH_ITEM = re.compile(r"^\s+(?P<l>\d+):\d+\s+(?P<rest>\S.*)$")
BARE_PATH = re.compile(rf"^(?P<p>{PATH})$")
# The primary label on a caret row (`  |     ---   ^^^ expected `i32`, found `&str``).
# Caret rows have no line number, so source lines (`3 | x ^ y`) never match.
CARET_LABEL = re.compile(r"^\s*\|[\s|-]*\^+\s+(?P<label>\S.*)$")
# Run summaries restate counts (ruff, mypy, tsc: `Found 2 errors in the same file, starting at: a.ts:1`).
SUMMARY = re.compile(r"^Found \d+ ")
# A source position quoted inside a message (`Redefinition of unused `os` from line 1`).
LINE_REF = re.compile(r"\b(lines?) \d+(?:\s*[-–]\s*\d+)?\b")
EXIT = re.compile(r"^exit=(\d+)$")


def squash(s: str) -> str:
    return " ".join(s.split())


@dataclass
class Diagnostic:
    identity: str  # file + message; never the position
    path: str
    line: int | None
    where: str


@dataclass
class Run:
    exit: int
    diagnostics: list[Diagnostic] = field(default_factory=list)
    unlocated: list[str] = field(default_factory=list)

    def add(self, path: str, line: str | None, message: str, where: str) -> None:
        identity = path + ": " + LINE_REF.sub(r"\1 N", squash(message))
        self.diagnostics.append(Diagnostic(identity, path, int(line) if line else None, where))


def parse(text: str) -> Run:
    lines = [ANSI.sub("", l).rstrip() for l in text.splitlines()]
    while lines and not lines[-1]:
        lines.pop()
    m = EXIT.match(lines[-1]) if lines else None
    if not m:
        raise ValueError("last line is not `exit=<code>`")
    run = Run(exit=int(m.group(1)))

    blocks, cur = [], []
    for l in lines[:-1]:
        if l.strip():
            cur.append(l)
        elif cur:
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)

    for block in blocks:
        arrow = next((i for i, l in enumerate(block) if ARROW.match(l)), None)
        if arrow:  # rustc-style record: header, `-->` location, then a body we don't key on
            a = ARROW.match(block[arrow])
            label = next((m.group("label") for l in block[arrow + 1:] if (m := CARET_LABEL.match(l))), "")
            message = block[arrow - 1] + (f" [{label}]" if label else "")
            run.add(a.group("p"), a.group("l"), message, squash(block[arrow]).removeprefix("--> "))
            _parse_lines(block[:arrow - 1], run)
        else:
            _parse_lines(block, run)
    return run


def _parse_lines(lines: list[str], run: Run) -> None:
    stylish_file = None
    for i, l in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if (m := BARE_PATH.match(l)) and STYLISH_ITEM.match(nxt):
            stylish_file = m.group("p")
        elif stylish_file and (m := STYLISH_ITEM.match(l)):
            run.add(stylish_file, m.group("l"), m.group("rest"), f"{stylish_file}:{l.split()[0]}")
        elif (m := INLINE_POS.search(l)) and not SUMMARY.match(l.strip()) \
                and re.search(r"[A-Za-z]", INLINE_POS.sub("", l)):
            # (a location with no words beside it is a listing, e.g. tsc's `  2  src/a.ts:1`)
            message = INLINE_POS.sub(lambda m: m.group("p") or m.group("q"), l)
            run.add(m.group("p") or m.group("q"), m.group("l") or m.group("m"), message, m.group(0))
        else:
            stylish_file = None
            run.unlocated.append(squash(l))


class GitSources:
    """A file's text at HEAD (what the baseline saw) and in the working tree (what the current run saw)."""

    def __init__(self) -> None:
        try:
            self.top = Path(subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True,
                                           text=True, check=True).stdout.strip()).resolve()
        except (OSError, subprocess.CalledProcessError):
            self.top = None
        self._rels: dict[str, str | None] = {}

    def _rel(self, path: str) -> str | None:
        """Repo-relative path. Relative paths are tried from here, then from each parent up to
        the repo root (cargo prints workspace-root paths even when run in a member crate)."""
        if not self.top:
            return None
        if path not in self._rels:
            self._rels[path] = self._find(path)
        return self._rels[path]

    def _find(self, path: str) -> str | None:
        here = Path.cwd().resolve()
        bases = [here] + [p for p in here.parents if p == self.top or self.top in p.parents]
        for base in bases if not Path(path).is_absolute() else [Path("/")]:
            candidate = (base / path).resolve()
            try:
                rel = candidate.relative_to(self.top).as_posix()
            except ValueError:
                continue
            if candidate.exists() or self._show(rel) is not None:
                return rel
        return None

    def _show(self, rel: str) -> list[str] | None:
        p = subprocess.run(["git", "-C", str(self.top), "show", f"HEAD:{rel}"], capture_output=True, text=True)
        return p.stdout.splitlines() if p.returncode == 0 else None

    def baseline(self, path: str) -> list[str] | None:
        rel = self._rel(path)
        return self._show(rel) if rel else None

    def current(self, path: str) -> list[str] | None:
        rel = self._rel(path)
        try:
            return (self.top / rel).read_text(errors="replace").splitlines() if rel else None
        except OSError:
            return None


def map_lines(old: list[str], new: list[str]) -> dict[int, int]:
    """1-based old line -> new line, for lines the fix kept, re-indented, or rewrote.

    Lines compare with whitespace squashed, so re-indenting (wrapping code in a
    `try`/`if`) keeps them equal. Inside a rewritten block, an old line maps to its
    most similar new line (order-preserving, as difflib.Differ pairs them), so an
    edited line keeps its identity while a new line written beside it doesn't.
    """
    old, new = [squash(l) for l in old], [squash(l) for l in new]
    out: dict[int, int] = {}
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
            out.update((i1 + k + 1, j1 + k + 1) for k in range(i2 - i1))
        elif tag == "replace":
            _pair_similar(old, new, i1, i2, j1, j2, out)
    return out


def _pair_similar(old, new, i1, i2, j1, j2, out, cutoff=0.75) -> None:
    best, bi, bj = cutoff, None, None
    for j in range(j1, j2):
        for i in range(i1, i2):
            sm = difflib.SequenceMatcher(None, old[i], new[j])
            if sm.real_quick_ratio() > best and sm.quick_ratio() > best and (r := sm.ratio()) > best:
                best, bi, bj = r, i, j
    if bi is None:
        return
    out[bi + 1] = bj + 1
    _pair_similar(old, new, i1, bi, j1, bj, out, cutoff)
    _pair_similar(old, new, bi + 1, i2, bj + 1, j2, out, cutoff)


def unexplained(baseline: list[Diagnostic], current: list[Diagnostic], sources) -> list[Diagnostic]:
    by_path = defaultdict(list)
    for d in baseline:
        by_path[d.path].append(d)
    out = []
    for path in dict.fromkeys(d.path for d in current):
        base, cur = by_path[path], [d for d in current if d.path == path]
        old, new = sources.baseline(path), sources.current(path)
        if old is None or new is None:  # can't follow lines: match by file and message
            left = Counter(d.identity for d in base)
            out += [d for d in cur if not _take(left, d.identity)]
            continue
        line_map = map_lines(old, new)
        kept = set(line_map.values())
        left = Counter((d.identity, line_map.get(d.line) if d.line else None)
                       for d in base if d.line is None or d.line in line_map)
        # Lines the alignment couldn't follow (deleted here, inserted there) are a move when
        # their text is identical: sorted imports, reordered functions.
        moved = Counter((d.identity, squash(old[d.line - 1])) for d in base
                        if d.line and d.line not in line_map and d.line <= len(old))
        for d in cur:
            if _take(left, (d.identity, d.line)):
                continue
            if d.line and d.line not in kept and d.line <= len(new) \
                    and _take(moved, (d.identity, squash(new[d.line - 1]))):
                continue
            out.append(d)
    return out


def _take(counter: Counter, key) -> bool:
    if counter[key] > 0:
        counter[key] -= 1
        return True
    return False


def new_failures(baseline: Run, current: Run, sources) -> list[str]:
    out = [f"{d.identity}  @ {d.where}" for d in unexplained(baseline.diagnostics, current.diagnostics, sources)]
    if out or current.exit == 0:
        return out

    if baseline.exit == 0:
        reason = f"check now fails (exit={current.exit}, baseline exit=0) with no new located diagnostic"
    elif baseline.diagnostics and not current.diagnostics:
        reason = (f"check still fails (exit={current.exit}) but reports no diagnostics where the "
                  f"baseline reported {len(baseline.diagnostics)} -- it may have crashed or stopped early")
    else:
        return out
    new_lines = list((Counter(current.unlocated) - Counter(baseline.unlocated)).elements())
    out.append(reason + (":" if new_lines else ""))
    out.extend(f"  {l}" for l in new_lines[:20])
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        base, cur = (parse(open(p, encoding="utf-8", errors="replace").read()) for p in argv[1:])
    except (OSError, ValueError) as e:
        print(f"new_failures: {e}", file=sys.stderr)
        return 2
    found = new_failures(base, cur, GitSources())
    if found:
        print("\n".join(found))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
