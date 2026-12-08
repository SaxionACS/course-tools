"""What of a course is published, and what the course keeps off the website.

The website is made from the course's own folders only: ``info``,
``lessons``, ``assignments``, ``slides`` (the PDFs), ``exams``,
``references``, ``assets`` and ``images``, with ``README.md`` and the
pictures and PDFs at the root. Any other folder at the root (``staff``,
``code``, ``scripts``, ``templates``, ...) is never published. In the
course's folders, these are never published either:

- folders named ``private``, at any depth, and hidden files and folders
  (names that start with ``.``);
- what ``.courseignore`` at the root of the course names, in gitignore's
  patterns and with git's rules: ``staff/`` (a folder of that name
  anywhere), ``/lessons/week_03/demo/`` (one folder), ``*.xlsx``, and
  ``!keep.xlsx`` to publish again what an earlier line took away. A ``!``
  line cannot bring back anything in a folder that is not published (git's
  rule), in a ``private`` folder or hidden.

``Rules.ignored`` says what is not published; the stager, the starter zips,
``course preview`` and ``course standalone`` all ask it. ``Rules.why`` says
why, for the warning about a link to a file that is not published.

Standard library only: scripts/check.py imports this module.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

IGNORE_FILE = ".courseignore"
PRIVATE = "private"
# The folders at the root of a course that the website is made from (with README.md, and
# the pictures and PDFs at the root); `slides` only for the PDFs of the lectures.
CONTENT_DIRS = ("info", "lessons", "assignments", "slides", "exams", "references", "assets", "images")

# git's character classes ([[:digit:]]), ASCII only, as in git.
_CLASSES = {
    "alnum": "0-9A-Za-z", "alpha": "A-Za-z", "blank": " \\t", "cntrl": "\\x00-\\x1f\\x7f",
    "digit": "0-9", "graph": "!-~", "lower": "a-z", "print": " -~",
    "punct": "!-/:-@\\[-`{-~", "space": " \\t\\n\\r\\f\\v", "upper": "A-Z", "xdigit": "0-9A-Fa-f",
}
_NEVER = "(?!)"   # a regex that matches nothing


class PatternError(ValueError):
    """A pattern that can match nothing, as in git (an unclosed `[`, an unknown class, a trailing `\\`)."""


def _bracket(pattern: str, i: int) -> tuple[str, int]:
    """The regex of the bracket expression that starts at pattern[i] == '[', and the index after it.
    It never matches `/`, as in git with paths."""
    n = len(pattern)
    i += 1
    negated = i < n and pattern[i] in "!^"
    if negated:
        i += 1
    items: list[str] = []
    previous: str | None = None    # the last single character, which can start a range
    first = True
    while True:
        if i >= n:
            raise PatternError("unclosed [")
        ch = pattern[i]
        if ch == "]" and not first:
            i += 1
            break
        first = False
        if ch == "\\":
            i += 1
            if i >= n:
                raise PatternError("unclosed [")
            ch = pattern[i]
            items.append(re.escape(ch))
            previous = ch
            i += 1
        elif ch == "-" and previous is not None and i + 1 < n and pattern[i + 1] != "]":
            i += 1
            high = pattern[i]
            if high == "\\":
                i += 1
                if i >= n:
                    raise PatternError("unclosed [")
                high = pattern[i]
            # git has already taken the first character on its own: [c-a] matches c
            if previous <= high:
                items.append(f"{re.escape(previous)}-{re.escape(high)}")
            previous = None
            i += 1
        elif ch == "[" and i + 1 < n and pattern[i + 1] == ":":
            end = pattern.find("]", i + 2)
            if end < 0:
                raise PatternError("unclosed [")
            if pattern[end - 1] != ":" or end - 1 < i + 2:
                items.append(re.escape("["))    # no ":]": a plain `[`
                previous = "["
                i += 1
                continue
            name = pattern[i + 2:end - 1]
            if name not in _CLASSES:
                raise PatternError(f"unknown class [:{name}:]")
            items.append(_CLASSES[name])
            previous = None
            i = end + 1
        else:
            items.append(re.escape(ch))
            previous = ch
            i += 1
    body = "".join(items)
    if negated:
        return f"[^/{body}]", i
    return (f"(?!/)[{body}]" if body else _NEVER), i


def _regex(pattern: str) -> str:
    """git's wildmatch with paths, as a Python regex: `*` and `?` stop at `/`, `**` between slashes
    (or at the start or end) crosses them."""
    out: list[str] = []
    i, n = 0, len(pattern)
    while i < n:
        ch = pattern[i]
        if ch == "*":
            j = i
            while j < n and pattern[j] == "*":
                j += 1
            after_slash = j < n and (pattern[j] == "/" or pattern.startswith("\\/", j))
            if j - i >= 2 and (i == 0 or pattern[i - 1] == "/") and (j == n or after_slash):
                if j == n or pattern[j] == "\\":
                    out.append(".*")                       # a/** : everything in a; **\/b : as git, .*/b
                else:
                    out.append("(?:.*/)?")                 # **/b, a/**/b : any folders, or none
                    j += 1
            else:
                out.append("[^/]*")
            i = j
        elif ch == "?":
            out.append("[^/]")
            i += 1
        elif ch == "[":
            regex, i = _bracket(pattern, i)
            out.append(regex)
        elif ch == "\\":
            if i + 1 >= n:
                raise PatternError("a \\ at the end")
            out.append(re.escape(pattern[i + 1]))
            i += 2
        else:
            out.append(re.escape(ch))
            i += 1
    return "".join(out)


@dataclass
class Pattern:
    line: int            # line number in .courseignore
    text: str            # the line as written (without trailing spaces)
    negative: bool       # `!`: publish again
    dir_only: bool       # a trailing `/`: folders only
    basename: bool       # no `/` but at the end: the name, at any depth
    regex: re.Pattern | None   # None: the pattern can match nothing (as in git)

    def matches(self, rel: str, is_dir: bool) -> bool:
        if self.regex is None or (self.dir_only and not is_dir):
            return False
        return self.regex.fullmatch(rel.rsplit("/", 1)[-1] if self.basename else rel) is not None


def _trim_trailing_spaces(line: str) -> str:
    """git: trailing spaces are ignored, unless quoted with a backslash."""
    end = len(line)
    while end > 0 and line[end - 1] == " ":
        backslashes = 0
        k = end - 2
        while k >= 0 and line[k] == "\\":
            backslashes += 1
            k -= 1
        if backslashes % 2:
            break
        end -= 1
    return line[:end]


def parse(text: str) -> list[Pattern]:
    """The patterns of a .courseignore (gitignore syntax)."""
    patterns = []
    for number, raw in enumerate(text.split("\n"), 1):
        line = _trim_trailing_spaces(raw[:-1] if raw.endswith("\r") else raw)
        if not line or line.startswith("#"):
            continue
        body, negative = line, False
        if body.startswith("!"):
            body, negative = body[1:], True
        dir_only = body.endswith("/")
        if dir_only:
            body = body[:-1]
        basename = "/" not in body
        if body.startswith("/"):
            body = body[1:]
        if not body:
            continue
        try:
            regex = re.compile(_regex(body), re.DOTALL)
        except PatternError:
            regex = None
        patterns.append(Pattern(number, line, negative, dir_only, basename, regex))
    return patterns


@dataclass
class Rules:
    """What a course does not publish: `private` folders, hidden files, and its .courseignore."""
    root: Path
    patterns: list[Pattern] = field(default_factory=list)

    @classmethod
    def load(cls, root: Path) -> "Rules":
        root = Path(root)
        path = root / IGNORE_FILE
        try:
            text = path.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            return cls(root)
        except UnicodeDecodeError as e:
            raise ValueError(f"{IGNORE_FILE} is not UTF-8 text: {e}") from None
        return cls(root, parse(text))

    def _last_match(self, rel: str, is_dir: bool) -> Pattern | None:
        found = None
        for pattern in self.patterns:
            if pattern.matches(rel, is_dir):
                found = pattern
        return found

    def why(self, rel: str, is_dir: bool = False, hidden: bool = True) -> str | None:
        """Why the path (relative to the course root, with `/`) is not published, or None if it may be:
        "private", "hidden", or the line of .courseignore that takes it (or a folder it is in) away.
        `hidden=False`: hidden files and folders may be published (in starter zips)."""
        parts = rel.split("/")
        if PRIVATE in parts:
            return "private"
        if hidden and any(part.startswith(".") for part in parts):
            return "hidden"
        for i in range(1, len(parts) + 1):
            found = self._last_match("/".join(parts[:i]), is_dir or i < len(parts))
            if found is not None and not found.negative:
                return f"{IGNORE_FILE}, line {found.line}: {found.text}"
        return None

    def ignored(self, path: Path | str, is_dir: bool | None = None) -> bool:
        """True if the file or folder is not published. `path`: absolute, in the course, or relative
        to the course root. `is_dir` is looked up when not given."""
        path = Path(path)
        if path.is_absolute():
            if is_dir is None:
                is_dir = path.is_dir()
            path = path.relative_to(self.root)
        elif is_dir is None:
            is_dir = (self.root / path).is_dir()
        return self.why(path.as_posix(), is_dir) is not None

    def walk(self, top: Path, hidden: bool = True, skip=frozenset(), strays: list[Path] | None = None):
        """os.walk of a folder of the course, without what is not published: yields the files
        (absolute paths) in a stable order. `hidden`: as in `why`; `skip`: names of files and
        folders to leave out too; `strays`: gets the .courseignore files found on the way, which
        are not read (only the root's is)."""
        for dirpath, dirnames, filenames in os.walk(top):
            here = Path(dirpath)
            rel = here.relative_to(self.root).as_posix()
            prefix = "" if rel == "." else rel + "/"
            dirnames[:] = sorted(d for d in dirnames
                                 if d not in skip and self.why(prefix + d, True, hidden) is None)
            for name in sorted(filenames):
                if strays is not None and name == IGNORE_FILE and here != self.root:
                    strays.append(here / name)
                if name not in skip and self.why(prefix + name, False, hidden) is None:
                    yield here / name


def watched(root: Path, also=()) -> dict[str, tuple[int, int]]:
    """The files `course preview` watches, with their time and size: those at the root (not hidden),
    .courseignore, and the files of the folders the website is made from and of the folders `also`
    (templates/), without what is not published. Other folders are not watched: they can be large
    (code, ...), and they are never published."""
    root = Path(root)
    try:
        rules = Rules.load(root)
    except ValueError:   # the stager reports it
        rules = Rules(root)
    paths = [p for p in root.iterdir() if p.is_file() and not p.name.startswith(".")]
    paths.append(root / IGNORE_FILE)
    for name in (*CONTENT_DIRS, *also):
        base = root / name
        if base.is_dir() and not rules.ignored(base, True):
            paths += rules.walk(base)
    snap = {}
    for p in paths:
        try:
            st = p.stat()
        except FileNotFoundError:
            continue
        snap[str(p)] = (st.st_mtime_ns, st.st_size)
    return snap
