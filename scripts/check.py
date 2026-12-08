#!/usr/bin/env python3
"""Build the test course (tests/course) and check the result.

    python3 scripts/check.py               # website and PDFs (a few minutes)
    python3 scripts/check.py --html-only   # website only, faster
    python3 scripts/check.py --keep        # keep the build to inspect it

The test course is copied to a temporary directory and committed there with a
fixed author and date, so that the page footers are predictable. Then `course
doctor`, `course build` and `course stage` run, and the output in dist/ is
checked: pages, PDFs, links, private files and what .courseignore keeps off the
site, zips, footers and the build log.
The state machines of the test course are also run in Chrome Headless Shell
(from `course setup`).

The `course` command under test is the one on PATH; after
`./install.sh --local` that is this checkout. To test this checkout without
installing it:

    PYTHONPATH=src python3 scripts/check.py --course "python3 -m course_tools"

The tools must be set up (`course setup`). Only the Python standard library
is used. If `pdftotext` and `pdffonts` (poppler) are installed, the text and
the fonts of the PDFs are checked too.

When you add a feature to course-tools, use it in tests/course and check it
here.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import html as htmllib
import io
import json
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import zipfile
from html.parser import HTMLParser
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))
from course_tools import incremental, info, menu, publish, slim, tools  # noqa: E402  (standard library only, like this script)

COURSE = REPO / "tests" / "course"
SITE_URL = "https://example.org/check/"
SECRET = "SECRET-PRIVATE-TOKEN"     # in every file of the test course that must not be published
AUTHOR = "Check Author"
DATE = "2026-01-05T10:00:00+01:00"
FOOTER = ("Added on 5 January 2026.", "Last changed on 5 January 2026 at 10:00 by Check Author.")

# Build messages caused on purpose by the test course: they must appear.
REQUIRED_MESSAGES = (
    "warning: ignoring lessons/week1: week directories are named week_01, week_02, ...",
    'warning: lessons/week_02/lesson1.md: ce="asm exe": exe (output only) cannot be combined '
    "with asm or run; using run",
    "warning: lessons/week_02/lesson1.md: key term `superloop` is already defined in "
    "lessons/week_01/lesson1.md; the glossary uses that definition",
    "warning: exams/exam1.md: outcomes: LO9 is not a learning outcome in general.yaml",
    "warning: general.yaml: learning outcome LO3 is not covered by any page "
    "(`outcomes` in the front matter of a page)",
    "warning: templates/genAI/not-alowed.md replaces no template of course-tools, so it is not used "
    "(see `course template list`)",
    "warning: general.yaml: `topics`, item 3: outcomes: LO9 is not a learning outcome in general.yaml",
)
# Widgets with mistakes (lessons/week_02/lesson3.md): each line must start with one of these.
WIDGET_MESSAGES = (
    'warning: lessons/week_02/lesson3.md: widget 18 (dial): unknown type "dial" '
    "(number, arithmetic, shift, register, frame, packet, pwm)",
    'warning: lessons/week_02/lesson3.md: widget 19 (register): field MODE: bits "6,5" should look like 7 or 6..5',
    'warning: lessons/week_02/lesson3.md: widget 20 (number): unknown setting "widht"',
    "warning: lessons/week_02/lesson3.md: widget 20 (number): goal: unsigned: 300 does not fit in 8 bits",
    "warning: lessons/week_02/lesson3.md: widget 20 (number): widths are the choices of the width control: "
    "add width to controls",
    "warning: lessons/week_02/lesson3.md: widget 21: the YAML cannot be read: ",
    "warning: lessons/week_02/lesson6.md: widget 12 (pwm): goal: no setting gives 1 kHz: the lowest frequency with clkdiv 1 is 1.907 kHz.",
    "warning: lessons/week_02/lesson6.md: widget 13 (pwm): wrap is 0 … 65535, not 70000",
)
# State machines with mistakes (lessons/week_02/lesson4.md): each line must start with one of these.
STATEMACHINE_MESSAGES = (
    "warning: lessons/week_02/lesson4.md: state machine 4: state A, on presed: presed is not an input, a timer "
    "or an event that a machine sends.",
    "warning: lessons/week_02/lesson4.md: state machine 5: input unused is not used in any state",
    "warning: lessons/week_02/lesson4.md: state machine 5: output LED is never switched",
    "warning: lessons/week_02/lesson4.md: state machine 6: the YAML cannot be read: ",
)
# Superloop blocks with mistakes (lessons/week_02/lesson5.md).
SUPERLOOP_MESSAGES = (
    'warning: lessons/week_02/lesson5.md: superloop 8: "flavour" is not a setting of a superloop block',
    "warning: lessons/week_02/lesson5.md: superloop 9: the YAML cannot be read: ",
)
# What is not published (.courseignore, other root folders, private, drafts): the warnings it causes.
PUBLISH_MESSAGES = (
    "warning: lessons/week_01/.courseignore is not read: only the .courseignore at the root of the course is",
    "warning: lessons/week_01/lesson2.md: links to staff/notes.md, which is not published "
    "(.courseignore, line 2: staff/)",
    "warning: lessons/week_01/lesson2.md: links to ../../code/main.c, which is not published "
    "(code/ is not one of the folders that the website is made from)",
    "warning: lessons/week_01/lesson2.md: links to demo/run.c, which is not published "
    "(.courseignore, line 3: /lessons/week_01/demo/)",
    "warning: lessons/week_01/lesson2.md: links to ../../references/grades.xlsx, which is not published "
    "(.courseignore, line 4: *.xlsx)",
    "warning: lessons/week_01/lesson2.md: links to private/secret.md, which is not published "
    "(it is in a `private` folder)",
    "warning: lessons/week_01/lesson2.md: links to ../../references/gallery.md, which is not published "
    "(it is a draft page, with `draft: true`)",
    "warning: lessons/week_01/lesson2.md: shows staff/diagram.svg, which is not published "
    "(.courseignore, line 2: staff/)",
)
# Other lines that look like a warning or an error fail the check, except these.
ALLOWED_MESSAGES = REQUIRED_MESSAGES + WIDGET_MESSAGES + STATEMACHINE_MESSAGES + SUPERLOOP_MESSAGES + PUBLISH_MESSAGES + (
    # Quarto, for tabsets in Typst (shown one after the other in the PDF).
    "Warning: couldn't recognize format, using default tabset rendering",
    # Quarto, for the links to pages that are not published (lessons/week_01/lesson2.md).
    "Unable to resolve link target: lessons/week_01/staff/notes.md",
    "Unable to resolve link target: lessons/week_01/private/secret.md",
    "Unable to resolve link target: references/gallery.md",
)
PROBLEM = re.compile(r"warn|error|fail|exception|traceback", re.IGNORECASE)
ANSI = re.compile(r"\x1b\[[0-9;]*m")

PAGES = [
    "index.html",
    "info/index.html", "info/assessment.html", "info/genai.html", "info/rules.html", "info/outcomes.html",
    "lessons/week_01/index.html", "lessons/week_01/lesson1.html",
    "lessons/week_01/lesson2.html", "lessons/week_01/lesson10.html",
    "lessons/week_02/index.html", "lessons/week_02/lesson1.html", "lessons/week_02/lesson2.html",
    "lessons/week_02/lesson3.html", "lessons/week_02/lesson4.html", "lessons/week_02/lesson6.html",
    "assignments/week_01/index.html", "assignments/week_01/assignment1.html",
    "assignments/week_01/assignment2/index.html",
    "exams/index.html", "exams/exam1.html",
    "references/index.html", "references/cheatsheet.html",
    "glossary/index.html",
]
FILES = [
    "assignments/week_01/logbook1.html", "assignments/week_01/logbook1.md",
    "assignments/week_01/assignment2/week_01-assignment2.zip",
    "slides/week_01/lesson1.pdf", "references/datasheet.pdf",
    "lessons/week_01/images/figure.svg", "search.json",
    "glossary/review.html", "references/keep.xlsx",
]


class Checks:
    def __init__(self) -> None:
        self.passed = 0
        self.failed: list[str] = []
        self.skipped: list[str] = []

    def section(self, name: str) -> None:
        print(f"\n{name}")

    def ok(self, condition, what: str, detail: str = "") -> bool:
        if condition:
            self.passed += 1
            print(f"  ok    {what}")
        else:
            self.failed.append(what)
            print(f"  FAIL  {what}" + (f"\n        {detail}" if detail else ""))
        return bool(condition)

    def skip(self, what: str, why: str) -> None:
        self.skipped.append(what)
        print(f"  skip  {what} ({why})")


def run(cmd: list[str], cwd: Path | None = None, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, encoding="utf-8", errors="replace")


def main_content(html: str) -> str:
    """The <main> element of a page (without the sidebar and the footer)."""
    start, end = html.find("<main"), html.find("</main>")
    return html[start:end] if start >= 0 and end > start else ""


def commit(course: Path) -> None:
    env = dict(os.environ, GIT_AUTHOR_DATE=DATE, GIT_COMMITTER_DATE=DATE)
    git = ["git", "-c", f"user.name={AUTHOR}", "-c", "user.email=check@example.org",
           "-c", "commit.gpgsign=false"]
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "Test course"]):
        result = run(git + args, cwd=course, env=env)
        if result.returncode != 0:
            sys.exit(f"error: git {' '.join(args)} failed:\n{result.stdout}")


def version_of_checkout() -> str | None:
    m = re.search(r'^version\s*=\s*"([^"]+)"', (REPO / "pyproject.toml").read_text(), re.M)
    return m.group(1) if m else None


def check_info_logic(c: Checks) -> None:
    """The cases of the generated pages that one test course cannot have at once."""
    c.section("Course information: required fields, fields with two names")

    def general(fields: dict, has_map: bool = False) -> tuple[str, str]:
        with contextlib.redirect_stderr(io.StringIO()) as err:
            return info.general_page({"title": "T", **fields}, False, False, has_map), err.getvalue()

    def assessment(fields: dict) -> tuple[str, str]:
        with contextlib.redirect_stderr(io.StringIO()) as err:
            return info.assessment_page(fields, {}), err.getvalue()

    page, log = general({})
    c.ok("warning: general.yaml: no `organization`" in log and "warning: general.yaml: no `topics`" in log
         and "## Organization" not in page and "## Topics" not in page,
         "no `organization` and no `topics`: a warning for each, and no section", log)
    page, log = general({"organization": "O", "schedule": ["A"]})
    c.ok(not log and "## Organization" in page and "## Schedule" in page and "| 1 | A |" in page,
         "`schedule`: the same as `topics`, under its own heading, no warnings", log)
    page, log = general({"organization": "O", "topics": ["A"], "schedule": ["B"]})
    c.ok("both `topics` and `schedule`" in log and "## Topics" in page and "| 1 | A |" in page and "| 1 | B |" not in page,
         "`topics` and `schedule`: a warning, and `topics` is used", log)
    page, _ = general({"organization": "O", "topics": ["A", "B"]})
    c.ok("| # | Topic |" in page and "Learning outcomes" not in page, "no topic names a learning outcome: two columns")
    outcomes = {"learning_outcomes": [{"id": "LO1", "text": "x"}], "organization": "O"}
    plain = {"topics": ["A", {"title": "B", "outcomes": ["LO1"]}]}
    page, _ = general({**outcomes, **plain})
    c.ok("| 1 | A |  |" in page and "| 2 | B | LO1 |" in page, "a course without an outcome map: the learning outcomes as plain ids")
    page, _ = general({**outcomes, **plain}, has_map=True)
    c.ok("| 2 | B | [LO1](outcomes.qmd#lo1) |" in page, "with an outcome map: links to it")
    page, log = general({"organization": "O", "topics": [{"Digital I/O": "GPIO"}, "B"]})
    c.ok("unknown key `Digital I/O`" in log and "no `title`" in log and "| 1 | B |" in page,
         "a topic with a colon, not quoted, is reported and left out of the numbering", log)

    component = {"name": "Exam", "weight": 100}
    page, log = assessment({"components": [component]})
    c.ok("## Resits" not in page and "resits" not in page and not log, "no rules for resits: no section, no warning", log)
    page, log = assessment({"retake": "G", "components": [component]})
    c.ok("## Resits\n\nG\n" in page and "the rules for resits" in page and not log,
         "`retake` of the course is the same as `resit`, and the default introduction names it", log)
    page, log = assessment({"resit": "G", "retake": "X", "components": [{**component, "retake": "A\n\nB", "resit": "C"}]})
    c.ok("both `resit` and `retake`" in log and "assessment.yaml: Exam: both" in log and "X" not in page and "A" not in page.split("## Resits")[1],
         "`resit` and `retake`: a warning, and `resit` is used", log)
    page, _ = assessment({"components": [{**component, "resit": "A\n\nB"}]})
    c.ok("- **Exam:** A\n\n  B\n" in page, "rules of a component with two paragraphs: one list item")
    page, _ = assessment({"components": [{**component, "resit": "- A\n- B\n"}]})
    c.ok("- **Exam:**\n\n  - A\n  - B\n" in page, "rules of a component that are a list: nested in the item")

    c.section("Course information: coordinators")
    base = {"organization": "O", "topics": ["A"]}
    page, log = general({**base, "coordinator": {"name": "A"}})
    c.ok("| **Coordinator** | A |" in page and not log, "one coordinator: the label is singular", log)
    page, log = general({**base, "coordinator": [{"name": "A", "email": "a@example.org"}, "B"]})
    c.ok("| **Coordinators** | [A](mailto:a@example.org), B |" in page and not log,
         "`coordinator` with a list: all of them, and the label is plural", log)
    page, log = general({**base, "coordinators": [{"name": "A"}]})
    c.ok("| **Coordinator** | A |" in page and not log, "`coordinators` with one person: the label is singular", log)
    page, log = general({**base, "coordinators": {"name": "A"}, "coordinator": {"name": "X"}})
    c.ok("both `coordinators` and `coordinator`" in log and "| **Coordinator** | A |" in page and "X |" not in page,
         "`coordinators` and `coordinator`: a warning, and `coordinators` is used", log)
    page, log = general({**base, "coordinators": [{"name": "A"}, 5]})
    c.ok("`coordinators` must be a person" in log and "| **Coordinator** | A |" in page,
         "a coordinator that is not a person is reported and left out", log)

    c.section("Assessment matrices: Bloom's and Krathwohl's taxonomies")
    two_los = {"learning_outcomes": [{"id": "LO1", "text": "x"}, {"id": "LO2", "text": "y"}]}

    def matrices(*rows: dict, **fields) -> tuple[str, str]:
        components = [{"name": f"C{i}", "weight": 100 / len(rows), "graded": "individual", "matrix": m}
                      for i, m in enumerate(rows, start=1)]
        with contextlib.redirect_stderr(io.StringIO()) as err:
            return info.assessment_page({"components": components, **fields}, two_los), err.getvalue()

    bloom_header = "| LO | Remembering | Understanding | Applying | Analyzing | Evaluating | Creating | Total | Graded |"
    krathwohl_header = "| LO | Receiving | Responding | Valuing | Organizing | Characterizing | Total | Graded |"
    page, log = matrices({"LO1": {"apply": 50}, "LO2": {"create": 50}})
    c.ok(not log and bloom_header in page and "## Bloom's taxonomy {#blooms-taxonomy}" in page
         and "Krathwohl" not in page and "domain" not in page and "| **Total** |" in page,
         "only cognitive learning outcomes: Bloom's levels and legend, as before", log)
    page, log = matrices({"LO1": {"receive": 50}, "LO2": {"organisation": 20, "characterization": 30}})
    c.ok(not log and krathwohl_header in page and "| **LO2** |  |  |  | 20 | 30 | **50** | Individual |" in page
         and "## Krathwohl's taxonomy {#krathwohls-taxonomy}" in page and "Bloom" not in page
         and "levels of [Krathwohl's taxonomy](#krathwohls-taxonomy), and" in page,
         "only affective learning outcomes: Krathwohl's levels (short forms, nouns, British spellings) and legend", log)
    page, log = matrices({"LO1": {"apply": 60}, "LO2": {"understand": 10, "valuing": 30}})
    c.ok(not log and page.count(bloom_header) == 1 and page.count(krathwohl_header) == 1
         and "| **LO2** |  | 10 |  |  |  |  | **10** | Individual |" in page
         and "| **LO2** |  |  | 30 |  |  | **30** | Individual |" in page
         and page.count("| **Subtotal** |") == 2 and "**Total of the component: 100%**" in page
         and "<strong>Cognitive domain</strong>" in page and "#strong[Affective domain]" in page
         and "has a matrix for each" in page and "## Bloom's taxonomy" in page and "## Krathwohl's taxonomy" in page
         and "Bloom's taxonomy of the cognitive domain" in page,
         "a component with both: a table per domain, each with a subtotal and a label, the total of the "
         "component, both legends; an outcome with levels of both is in both tables", log)
    page, log = matrices({"LO1": {"apply": 100}}, {"LO2": {"respond": 100}})
    c.ok(not log and page.count("<strong>Cognitive domain</strong>") == 1 and page.count("<strong>Affective domain</strong>") == 1
         and "Subtotal" not in page and "Total of the component" not in page and "has a matrix for each" not in page,
         "components of one domain each: one table each, labelled, with a total", log)
    page, log = matrices({"LO1": {"apply": 50}, "LO2": {"valuing": 40}})
    c.ok("the matrix of C1 adds up to 90%, not 100%" in log and "**Total of the component: 90%**" in page,
         "both domains together make up 100%", log)
    page, log = matrices({"LO1": {"applying": 100, "caring": 5, "valuing": "x"}})
    c.ok("`caring` is not a level of Bloom's or Krathwohl's taxonomy" in log and "`valuing` must be a number" in log,
         "unknown levels and values that are not numbers are reported", log)
    page, log = matrices({"LO1": {"valuing": 100}}, krathwohl_verbs={"value": ["care"]}, bloom_verbs={"valuing": ["x"]})
    c.ok("| **Valuing** | attach worth to an idea or practice and commit to it | care |" in page
         and "`bloom_verbs`: `valuing` is not a level of Bloom's taxonomy (use `krathwohl_verbs`" in log,
         "`krathwohl_verbs` replaces example verbs; a level of the other taxonomy is reported", log)


def check_tools(c: Checks, course_cmd: list[str]) -> bool:
    c.section("Tools")
    version = run(course_cmd + ["--version"])
    expected = version_of_checkout()
    c.ok(version.returncode == 0 and version.stdout.strip() == expected,
         f"`course --version` is the version in pyproject.toml ({expected})",
         f"got: {version.stdout.strip()!r}. Is the `course` under test this checkout?")
    changelog = (REPO / "CHANGELOG.md").read_text(encoding="utf-8") if (REPO / "CHANGELOG.md").is_file() else ""
    c.ok(re.search(rf"^## {re.escape(expected or '?')}\b", changelog, re.M),
         f"CHANGELOG.md has an entry for {expected}")
    missing = [name for t in tools.TOOLS for plat in t.platforms
               if (name := t.download(t.pinned, plat)[1]) not in tools.SHA256]
    c.ok(not missing, "every pinned download has a SHA-256, for every platform", f"missing: {missing}")
    setup = run(course_cmd + ["setup"])
    c.ok(setup.returncode == 0 and "Downloading" not in setup.stdout,
         "`course setup` keeps the tools that are already set up", setup.stdout.strip())
    doctor = run(course_cmd + ["doctor"])
    return c.ok(doctor.returncode == 0, "`course doctor` finds all tools", doctor.stdout.strip())


def check_build(c: Checks, course_cmd: list[str], course: Path, html_only: bool) -> bool:
    c.section("Build")
    extra = ["--html-only"] if html_only else []
    build = run(course_cmd + ["build", "--source", str(course), "--output", str(course / "dist"),
                              "--site-url", SITE_URL] + extra, cwd=course)
    log = ANSI.sub("", build.stdout)
    if not c.ok(build.returncode == 0, "`course build` succeeds", "\n        ".join(log.splitlines()[-40:])):
        return False
    lines = [line.strip() for line in log.splitlines()]
    unexpected = [line for line in lines
                  if PROBLEM.search(line) and not any(e in line for e in ALLOWED_MESSAGES)]
    c.ok(not unexpected, "no unexpected warnings or errors in the build output", "\n        ".join(unexpected))
    c.ok(REQUIRED_MESSAGES[0] in lines, "a wrongly named week directory is reported")
    c.ok(REQUIRED_MESSAGES[1] in lines, "a wrong Compiler Explorer mode is reported")
    c.ok(REQUIRED_MESSAGES[2] in lines, "a key term defined twice is reported")
    c.ok(REQUIRED_MESSAGES[3] in lines, "an unknown learning outcome in the front matter is reported")
    c.ok(REQUIRED_MESSAGES[4] in lines, "a learning outcome that no page covers is reported")
    c.ok(REQUIRED_MESSAGES[5] in lines, "a file in templates/ that replaces no template is reported")
    c.ok(REQUIRED_MESSAGES[6] in lines, "an unknown learning outcome of a topic is reported")
    missing = [m for m in WIDGET_MESSAGES if not any(line.startswith(m) for line in lines)]
    c.ok(not missing, "widgets with mistakes are reported, with the page and the widget's number", "\n        ".join(missing))
    missing = [m for m in STATEMACHINE_MESSAGES if not any(line.startswith(m) for line in lines)]
    c.ok(not missing, "state machines with mistakes are reported, with the page and the machine's number",
         "\n        ".join(missing))
    missing = [m for m in PUBLISH_MESSAGES if m not in lines]
    c.ok(not missing, "links to files that are not published are reported, with the reason; and a .courseignore "
         "that is not read", "\n        ".join(missing))

    # A second stage with the same options must not change any file.
    stage = run(course_cmd + ["stage", "--source", str(course), "--site-url", SITE_URL] + extra, cwd=course)
    c.ok(stage.returncode == 0 and "(0 files updated)" in stage.stdout,
         "staging again changes nothing", stage.stdout.strip())

    check_incremental_build(c, course_cmd, course, extra, log)
    return True


# A warning about a page, from the stager or from a Lua filter while Quarto renders the page.
PAGE_WARNING = re.compile(r"^warning: \S+\.q?md: ")


def page_warnings(log: str) -> list[str]:
    return sorted({line.strip() for line in log.splitlines() if PAGE_WARNING.match(line.strip())})


LASTMOD = re.compile(rb"<lastmod>[^<]*</lastmod>")


def site_differences(first: Path, second: Path) -> list[str]:
    """The files that differ between two builds of the site. PDFs only by name: Typst puts the time in them;
    the sitemap without the times (`lastmod`: when the page's file was written)."""
    def files(site: Path) -> set[str]:
        return {p.relative_to(site).as_posix() for p in site.rglob("*") if p.is_file()}

    def content(path: Path) -> bytes:
        data = path.read_bytes()
        return LASTMOD.sub(b"", data) if path.name == "sitemap.xml" else data
    a, b = files(first), files(second)
    return ([f"only in {first.name}: {rel}" for rel in sorted(a - b)]
            + [f"only in {second.name}: {rel}" for rel in sorted(b - a)]
            + [f"differs: {rel}" for rel in sorted(a & b)
               if not rel.endswith(".pdf") and content(first / rel) != content(second / rel)])


def check_incremental_logic(c: Checks) -> None:
    c.section("Incremental builds: what to render (incremental.py)")
    with tempfile.TemporaryDirectory() as temporary:
        stage = Path(temporary)
        asset = stage / "asset.bin"
        asset.write_bytes(b"first")
        before = incremental.fingerprints(stage, ["asset.bin"])
        timestamp = asset.stat().st_mtime_ns
        asset.write_bytes(b"other")
        os.utime(asset, ns=(timestamp, timestamp))
        c.ok(incremental.fingerprints(stage, ["asset.bin"]) != before,
             "a file that changed is noticed, also with the same size and time")

        site = stage / "_site"
        site.mkdir()
        (site / "index.html").write_text("site", encoding="utf-8")
        settings = {"course_tools_version": "1.0.0", "quarto_version": "Quarto 1.10.18", "pdf": False}
        pages = ["index.qmd", "lesson.qmd"]
        inputs = {"index.qmd": {"sha256": "1"}, "lesson.qmd": {"sha256": "2"}, "_course/theme.css": {"sha256": "3"},
                  "assets/part.qmd": {"sha256": "4"}}
        warnings = {"lesson.qmd": ["warning: lesson.md: check 1: no option is marked as correct ([x])"]}
        incremental.write_state(stage, inputs, settings, warnings)
        state = incremental.read_state(stage)

        def plan(state=state, inputs=inputs, settings=settings):
            return incremental.plan(stage, state, inputs, pages, settings)

        c.ok(state is not None and state["outputs"] == ["index.html"] and state["warnings"] == warnings,
             "the state keeps the files in _site and the warnings of each page", str(state))
        c.ok(plan() == ([], None), "nothing changed: nothing is rendered", str(plan()))
        c.ok(plan(inputs={**inputs, "lesson.qmd": {"sha256": "5"}}) == (["lesson.qmd"], None),
             "a page changed: that page is rendered")
        for what, changed in (("a style changed", {**inputs, "_course/theme.css": {"sha256": "5"}}),
                              ("a .qmd file that is no page changed", {**inputs, "assets/part.qmd": {"sha256": "5"}}),
                              ("a file was added", {**inputs, "images/new.png": {"sha256": "5"}}),
                              ("a file was removed", {k: v for k, v in inputs.items() if k != "index.qmd"})):
            c.ok(plan(inputs=changed)[0] is None, f"{what}: everything is rendered")
        for key, value in (("pdf", True), ("quarto_version", "Quarto 1.11.0"), ("course_tools_version", "1.0.1")):
            c.ok(plan(settings={**settings, key: value})[0] is None, f"another {key}: everything is rendered")
        c.ok(plan(state={**state, "version": incremental.VERSION - 1})[0] is None
             and plan(state={k: v for k, v in state.items() if k != "warnings"})[0] is None
             and plan(state=None)[0] is None,
             "no state, or one of another version or without warnings: everything is rendered")
        (site / "index.html").unlink()
        c.ok(plan()[0] is None, "a file of _site is missing: everything is rendered")
        incremental.forget(stage)
        c.ok(incremental.read_state(stage) is None, "a state that is forgotten is gone")

        page = incremental.page_of_warning
        c.ok(page("warning: lesson.md: check 1: no option is marked as correct ([x])", stage, pages) == "lesson.qmd"
             and page(f"warning: {stage / 'lesson.qmd'}: widget 2 was not checked by the build", stage, pages)
             == "lesson.qmd"
             and page("warning: other.md: x", stage, pages) is None and page("WARN: lesson.md: x", stage, pages) is None,
             "a warning of the Lua filters belongs to the page it names")

def check_publish_logic(c: Checks) -> None:
    c.section("What is not published: private, hidden, .courseignore (publish.py)")
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        lines = ["# comment", "staff/", "/code/", "*.xlsx", "!keep.xlsx", "docs/**/draft", "old/", "!old/keep.md",
                 "!private/", "!.hidden", "notes.txt   ", "\\#hash", "lessons/week_0[1-3]/*.pptx", "\\!bang"]
        # with a byte order mark and Windows line ends, as an editor on Windows may write it
        (root / publish.IGNORE_FILE).write_bytes(b"\xef\xbb\xbf" + "\r\n".join(lines).encode("utf-8") + b"\r\n")
        rules = publish.Rules.load(root)
        line = {text.strip(): f".courseignore, line {n}: {text.strip()}" for n, text in enumerate(lines, 1)}
        cases = (
            ("staff", True, line["staff/"]),                                   # a folder of that name ...
            ("lessons/week_01/staff/notes.md", False, line["staff/"]),          # ... anywhere
            ("lessons/staff", False, None),                                     # a file is no folder
            ("code/main.c", False, line["/code/"]),                             # from the root ...
            ("lessons/code/main.c", False, None),                               # ... only
            ("references/grades.xlsx", False, line["*.xlsx"]),
            ("references/keep.xlsx", False, None),                              # published again
            ("docs/draft", True, line["docs/**/draft"]),
            ("docs/a/b/draft/x.md", False, line["docs/**/draft"]),
            ("old/keep.md", False, line["old/"]),                               # its folder is not published
            ("lessons/private/answers.md", False, "private"),                  # `!private/` changes nothing
            ("private", False, "private"),
            ("lessons/.hidden", False, "hidden"),                               # nor does `!.hidden`
            ("lessons/notes.txt", False, line["notes.txt"]),                    # trailing spaces do not count
            ("lessons/#hash", False, line["\\#hash"]),
            ("lessons/!bang", False, line["\\!bang"]),
            ("lessons/week_02/lecture.pptx", False, line["lessons/week_0[1-3]/*.pptx"]),
            ("lessons/week_04/lecture.pptx", False, None),
            ("lessons/week_01/lesson1.md", False, None),
        )
        wrong = [f"{rel}: {rules.why(rel, is_dir)!r}, not {expected!r}" for rel, is_dir, expected in cases
                 if rules.why(rel, is_dir) != expected]
        c.ok(not wrong, "gitignore's patterns, with a byte order mark and Windows line ends; `!` cannot bring back "
             "a private or hidden file, or one in a folder that is not published", "\n        ".join(wrong))
        c.ok(rules.why(".github/x.yml", False, hidden=False) is None and rules.why("x/.env", False, hidden=False) is None
             and rules.why("x/private/a", False, hidden=False) == "private",
             "hidden files may be published where they must (starter zips), private folders never")
        c.ok(publish.Rules.load(root / "nothing").patterns == [], "a course without .courseignore")
        c.ok(all(p.regex is None for p in publish.parse("a[b\nx\\\n[[:nope:]]\n")),
             "patterns that match nothing, as in git: `[` not closed, a `\\` at the end, an unknown class")

        for rel in ("lessons/week_01/lesson1.md", "lessons/week_01/staff/notes.md", "lessons/week_01/private/a.md",
                    "lessons/week_01/.x/a.md", "lessons/week_01/sub/.courseignore", "code/big/file.c",
                    "staff/README.md", "templates/genAI/x.md", "README.md", "TODO.md"):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text("x", encoding="utf-8")
        strays: list[Path] = []
        walked = [p.relative_to(root).as_posix() for p in rules.walk(root / "lessons", strays=strays)]
        c.ok(walked == ["lessons/week_01/lesson1.md"] and strays == [root / "lessons/week_01/sub/.courseignore"],
             "walking a folder leaves out what is not published, and finds a .courseignore that is not read",
             f"{walked}, {strays}")

        snap = publish.watched(root, also=("templates",))
        c.ok(sorted(Path(p).relative_to(root).as_posix() for p in snap)
             == [".courseignore", "README.md", "TODO.md", "lessons/week_01/lesson1.md", "templates/genAI/x.md"],
             "course preview watches the course's folders, templates/, the files at the root and .courseignore, "
             "nothing that is not published", str(sorted(snap)))

        def changes(rel: str) -> bool:
            before = publish.watched(root, also=("templates",))
            (root / rel).write_text((root / rel).read_text(encoding="utf-8") + "x", encoding="utf-8")
            return publish.watched(root, also=("templates",)) != before
        c.ok(changes("lessons/week_01/lesson1.md") and changes(publish.IGNORE_FILE)
             and not changes("code/big/file.c") and not changes("lessons/week_01/staff/notes.md"),
             "course preview stages again when a page or .courseignore changes, not for code/ or staff/")


# File and folder names (also on Windows) and pattern pieces of the random .courseignore files.
GIT_NAMES = ("[", "a]b", "a", "b", "ab", "a.c", "b.c", "x.txt", "foo", "bar", "[x]", "#h", "!b", "s p", "a-b", "A",
             "]", "-", "foo.c")
GIT_PIECES = ("a", "b", "c", "x", "foo", "bar", ".", "-", "#", "!", " ", "A", "*", "*", "?", "**", "[ab]", "[!a]",
              "[^b]", "[a-c]", "[[:alpha:]]", "[[:digit:]]", "[]x]", "[x", "[c-a]", "\\*", "\\[", "\\!", "\\#",
              "\\ ", "/", "/", "/", "**/", "/**", "/**/", "\\", "[[:foo:]]", "[[:alpha]", "[a-]", "[-a]", "[\\]]",
              "[a\\-c]", "a**", "**b", "[/]", "\\/", "***", "[[]", "[!]]", "[[:]", "[a-\\c]", "**\\/")


def check_courseignore_git(c: Checks) -> None:
    """publish.py against git itself: random trees and .courseignore files, compared with what
    `git ls-files --ignored` says (case-sensitive, without the user's settings)."""
    c.section("What is not published: .courseignore against git")
    if not shutil.which("git"):
        c.skip(".courseignore against git", "git not found")
        return
    cases = int(os.environ.get("COURSEIGNORE_CASES", "300"))
    seed = int(os.environ.get("COURSEIGNORE_SEED") or int.from_bytes(os.urandom(4), "big"))
    rnd = random.Random(seed)
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    git = ["git", "-c", "core.ignorecase=false", "-c", "core.quotepath=false"]
    differ = []
    with tempfile.TemporaryDirectory() as temporary:
        for case in range(cases):
            root = Path(temporary) / str(case)
            files = {"/".join(rnd.choice(GIT_NAMES) for _ in range(rnd.choice((1, 1, 2, 2, 3, 4)))) for _ in range(60)}
            while clash := files & {f.rsplit("/", i)[0] for f in files for i in range(1, f.count("/") + 1)}:
                files -= clash    # a path is a file or a folder
            for rel in files:
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text("x", encoding="utf-8")
            lines = []
            for _ in range(rnd.randint(1, 5)):
                line = "".join(rnd.choice(GIT_PIECES) for _ in range(rnd.randint(1, 4)))
                line = ("!" if rnd.random() < 0.25 else "") + ("/" if rnd.random() < 0.2 else "") + line
                lines.append(line + ("/" if rnd.random() < 0.2 else "") + (rnd.choice(("  ", "\\ ", " \\ "))
                                                                            if rnd.random() < 0.1 else ""))
            (root / publish.IGNORE_FILE).write_text("\n".join(lines) + "\n", encoding="utf-8")
            if run(git + ["init", "-q"], cwd=root, env=env).returncode != 0:
                c.skip(".courseignore against git", "git init failed")
                return
            out = subprocess.run(git + ["ls-files", "-z", "--others", "--ignored",
                                        f"--exclude-per-directory={publish.IGNORE_FILE}"],
                                 cwd=root, capture_output=True, env=env)
            expected = set(out.stdout.decode("utf-8").split("\0")) - {"", publish.IGNORE_FILE}
            rules = publish.Rules.load(root)
            mine = {rel for rel in files if rules.why(rel) is not None}
            if out.returncode != 0 or mine != expected:
                differ.append(f"{lines!r}: only git {sorted(expected - mine)[:5]}, only course-tools "
                              f"{sorted(mine - expected)[:5]}")
            shutil.rmtree(root)
    c.ok(not differ, f"{cases} random .courseignore files: what is not published is what git ignores "
         f"(COURSEIGNORE_SEED={seed})", "\n        ".join(differ[:5]))


def check_incremental_build(c: Checks, course_cmd: list[str], course: Path, extra: list[str], first_log: str) -> None:
    """Builds after the first: what they render, and that the site is the one a full render makes."""
    c.section("Incremental builds")
    dist, state = course / "dist", course / ".build" / incremental.STATE
    full = course.parent / "dist-full"   # the site of the first build, also for check_build_after_preview
    shutil.copytree(dist, full)
    build_cmd = course_cmd + ["build", "--source", str(course), "--output", str(dist), "--site-url", SITE_URL] + extra

    def build() -> tuple[int, str]:
        result = run(build_cmd, cwd=course)
        return result.returncode, ANSI.sub("", result.stdout)

    code, log = build()
    c.ok(code == 0 and "skipping Quarto render" in log, "a build without changes does not run Quarto", log.strip())
    missing = sorted(set(page_warnings(first_log)) - set(page_warnings(log)))
    c.ok(not missing and any("ce=" in w for w in page_warnings(log)),
         "a build without changes repeats the warnings of the pages (of the Lua filters too)", "\n        ".join(missing))

    # Two pages change; a key term's definition also changes the glossary.
    lesson1 = course / "lessons" / "week_01" / "lesson1.md"
    other = course / "lessons" / "week_02" / "lesson2.md"
    originals = {p: p.read_bytes() for p in (lesson1, other)}
    definition = "An endless loop in `main` that reads inputs"
    untouched = {rel: (dist / rel).read_bytes() for rel in ("lessons/week_01/lesson2.html", "lessons/week_01/lesson2.pdf")
                 if (dist / rel).is_file()}
    changed = ("lessons/week_01/lesson1.qmd", "glossary/index.qmd", "lessons/week_02/lesson2.qmd")
    try:
        text = originals[lesson1].decode("utf-8")
        lesson1.write_text(text.replace(definition, definition.replace("that", "that INCREMENTAL-TERM"))
                           + "\n\nINCREMENTAL-PAGE\n", encoding="utf-8")
        other.write_bytes(originals[other] + b"\n\nINCREMENTAL-OTHER\n")
        code, log = build()
        runs = [line.replace("\\", "/") for line in log.splitlines() if line.startswith("Running: ")]
        c.ok(code == 0 and definition in text and "Rendering 3 changed page(s) only." in log and len(runs) == 1
             and all(f"/.build/{rel}" in runs[0] for rel in changed),
             "only the pages that changed are rendered, in one Quarto run (a key term: the glossary too)", log.strip())
        c.ok("INCREMENTAL-PAGE" in (dist / "lessons/week_01/lesson1.html").read_text(encoding="utf-8")
             and "INCREMENTAL-TERM" in (dist / "glossary/index.html").read_text(encoding="utf-8")
             and "INCREMENTAL-OTHER" in (dist / "lessons/week_02/lesson2.html").read_text(encoding="utf-8")
             and all((dist / rel).read_bytes() == data for rel, data in untouched.items()),
             "the changed pages are new, the other pages keep their files")
        rendered = course.parent / "dist-incremental"
        shutil.copytree(dist, rendered)
        state.unlink()
        code, log = build()
        differences = site_differences(rendered, dist)
        c.ok(code == 0 and "Running full Quarto render" in log and not differences,
             "the site is the same as after a full render (PDFs: the same files)", "\n        ".join(differences))
    finally:
        for path, data in originals.items():
            path.write_bytes(data)
    code, log = build()
    differences = site_differences(full, dist)
    c.ok(code == 0 and "Rendering 3 changed page(s) only." in log and not differences,
         "undoing the changes renders those pages again: the site of the first build", "\n        ".join(differences))

    # A render that fails, after a page that changed back would have been rendered.
    originals = {p: p.read_bytes() for p in (lesson1, other)}
    try:
        lesson1.write_bytes(originals[lesson1] + b"\n\nINCREMENTAL-STALE\n")
        other.write_bytes(originals[other] + b"\n\n{{< include missing-file.md >}}\n")
        code, log = build()
        c.ok(code != 0 and "error: Quarto failed" in log and not state.exists(),
             "a render that fails leaves no state", "\n        ".join(log.strip().splitlines()[-5:]))
    finally:
        for path, data in originals.items():
            path.write_bytes(data)
    code, log = build()
    differences = site_differences(full, dist)
    c.ok(code == 0 and "Running full Quarto render" in log and not differences,
         "after a render that failed, the next build renders everything", "\n        ".join(differences))

    # A file that a page links to, taken off the site by a line of .courseignore, and published again.
    ignore = course / publish.IGNORE_FILE
    original = ignore.read_bytes()
    warning = ("warning: lessons/week_01/lesson2.md: links to ../../references/keep.xlsx, which is not published "
               "(.courseignore, line 9: references/keep.xlsx)")
    try:
        ignore.write_bytes(original + b"references/keep.xlsx\n")
        code, log = build()
        c.ok(code == 0 and "Running full Quarto render" in log and not (dist / "references/keep.xlsx").exists()
             and warning in log.splitlines(),
             "a linked file that .courseignore takes off (the last matching line counts) is gone after the next build",
             "\n        ".join(log.strip().splitlines()[-5:]))
    finally:
        ignore.write_bytes(original)
    code, log = build()
    differences = site_differences(full, dist)
    c.ok(code == 0 and not differences, "published again: the site of the first build", "\n        ".join(differences))


def check_preview_stage(c: Checks, course_cmd: list[str], course: Path) -> None:
    """Stage as `course preview` does (after the build has been checked)."""
    c.section("Preview only: draft pages, editable widgets (course stage --preview)")
    stage = run(course_cmd + ["stage", "--source", str(course), "--preview"], cwd=course)
    build = course / ".build"
    gallery = build / "references" / "gallery.qmd"
    text = gallery.read_text(encoding="utf-8") if gallery.is_file() else ""
    c.ok(stage.returncode == 0 and "DRAFT-ONLY-TEXT" in text and "## Draft" in text and "\ndraft:" not in text
         and "references/gallery.qmd" in (build / "_quarto.yml").read_text(encoding="utf-8"),
         "a draft page is staged for the preview, in the sidebar, with a note", stage.stdout.strip())
    data = json.loads((build / "_course" / "widgets.json").read_text(encoding="utf-8"))
    yaml = [e["yaml"] for e in data["widgets"].values() if "yaml" in e]
    c.ok(len(yaml) == 2 and any(y.startswith("type: number\ntitle: WIDGET-TITLE\neditable: true") for y in yaml),
         "editable widgets have their YAML in the preview", f"found {len(yaml)}")
    data = json.loads((build / "_course" / "statemachines.json").read_text(encoding="utf-8"))
    yaml = [e["yaml"] for e in data["machines"].values() if "yaml" in e]
    c.ok(len(yaml) == 1 and yaml[0].startswith("title: SM-TITLE\ntask: SM-TASK\neditable: true"),
         "editable state machines have their YAML in the preview", f"found {len(yaml)}")
    data = json.loads((build / "_course" / "superloops.json").read_text(encoding="utf-8"))
    yaml = [e["yaml"] for e in data["blocks"].values() if "yaml" in e]
    c.ok(len(yaml) == 1 and yaml[0].startswith("title: SL-TITLE\ntask: SL-TASK\neditable: true"),
         "editable superloop blocks have their YAML in the preview", f"found {len(yaml)}")


def check_build_after_preview(c: Checks, course_cmd: list[str], course: Path, html_only: bool) -> None:
    """After check_preview_stage. `course preview` renders that stage into .build/_site: draft pages, editable widgets."""
    c.section("A build after a preview")
    build = course / ".build"
    c.ok(not (build / incremental.STATE).exists(), "staging for a preview forgets the state of the last build")
    # What `course preview` renders before it serves the site (without --pdf).
    render = run([tools.quarto(), "render", str(build), "--to", "html"], env=tools.environment(pdf=False))
    c.ok(render.returncode == 0 and (build / "_site" / "references" / "gallery.html").is_file(),
         "the preview's site has the draft page", "\n        ".join(render.stdout.strip().splitlines()[-5:]))
    result = run(course_cmd + ["build", "--source", str(course), "--output", str(course / "dist"), "--site-url", SITE_URL]
                 + (["--html-only"] if html_only else []), cwd=course)
    log = ANSI.sub("", result.stdout)
    differences = site_differences(course.parent / "dist-full", course / "dist")
    c.ok(result.returncode == 0 and "Running full Quarto render" in log and not differences,
         "a build after a preview renders everything: no draft page, no editable widgets",
         "\n        ".join(differences or log.strip().splitlines()[-5:]))


# `course standalone`: the pages exported (as named on the command line), and the file each becomes.
STANDALONE = {
    "lessons/week_01/lesson1.md": "lessons-week_01-lesson1.html",     # slides, outcomes, links, Mermaid, maths
    "assignments/week_01/assignment1.md": "assignments-week_01-assignment1.html",   # logbook, GenAI box
    "assignments/week_01/assignment2/index.md": "assignments-week_01-assignment2.html",   # starter files
    "lessons/week_02/lesson4.md": "lessons-week_02-lesson4.html",     # state machines
    "lessons/week_02/lesson5.md": "lessons-week_02-lesson5.html",     # superloop blocks
    "lessons/week_02/lesson3.md": "lessons-week_02-lesson3.html",     # widgets
    "lessons/week_02/lesson6.md": "lessons-week_02-lesson6.html",     # PWM widgets
    "lessons/week_02/lesson1.md": "lessons-week_02-lesson1.html",     # Compiler Explorer links
    "info/assessment": "info-assessment.html",                        # a generated page, by its path on the site
}
# Pages whose screenshots are the same every time (the others animate or run programs when they load),
# and Quarto's whole output of each, in .build-standalone/_site.
STILL = {
    "lessons/week_01/lesson1.md": "lessons/week_01/lesson1.html",
    "assignments/week_01/assignment1.md": "assignments/week_01/assignment1.html",
    "lessons/week_02/lesson1.md": "lessons/week_02/lesson1.html",
    "lessons/week_02/lesson3.md": "lessons/week_02/lesson3.html",
    "info/assessment": "info/assessment.html",
}
BRIGHTSPACE_FONTS = "https://s.brightspace.com/lib/fonts/0.6.1/fonts.css"


class Links(HTMLParser):
    """The href and src of every element (not the text of scripts), and the placeholders' targets."""
    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []     # (tag, value)
        self.todos: list[str] = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.links += [(tag, a[k]) for k in ("href", "src") if a.get(k)]
        if "course-todo-link" in (a.get("class") or "").split():
            self.todos.append(a.get("data-target") or "")


def page_css(html: str) -> str:
    """The style sheets of a page: <style> in its head, and those embedded as data: URLs."""
    head = html[:html.find("</head>")]
    out = re.findall(r"<style\b[^>]*>(.*?)</style>", head, re.S)
    for m in re.finditer(r'data:text/css(;charset=[\w-]+)?(;base64)?,([^"\')]+)', head):
        out.append(base64.b64decode(m.group(3)).decode("utf-8", "replace") if m.group(2) else urllib.parse.unquote(m.group(3)))
    return "\n".join(out)


def markup(html: str) -> str:
    """A page without its scripts and styles."""
    return re.sub(r"<(script|style)\b.*?</\1>", "", html, flags=re.S)


def same_screenshots(chrome: str, a: Path, b: Path) -> list[str]:
    """The widths at which two pages look different (offline, the whole page)."""
    different = []
    with tempfile.TemporaryDirectory() as tmp:
        for width, height in ((1100, 9000), (390, 16000)):
            shots = []
            for i, page in enumerate((a, b)):
                shot = Path(tmp) / f"{i}-{width}.png"
                run([chrome, "--no-sandbox", "--host-resolver-rules=MAP * ~NOTFOUND", "--hide-scrollbars",
                     f"--window-size={width},{height}", "--virtual-time-budget=5000", f"--screenshot={shot}", page.as_uri()])
                shots.append(shot.read_bytes() if shot.is_file() else b"")
            if not shots[0] or shots[0] != shots[1]:
                different.append(f"{width} px")
    return different


def check_standalone(c: Checks, course_cmd: list[str], course: Path) -> None:
    """`course standalone`: pages on their own, for Brightspace (after the build: it adds standalone/)."""
    c.section("Pages on their own, for Brightspace (course standalone)")
    logs, failed = {}, []
    for name in STANDALONE:
        result = run(course_cmd + ["standalone", name, "--source", str(course)], cwd=course)
        logs[name] = ANSI.sub("", result.stdout)
        if result.returncode != 0:
            failed.append(f"{name}: {logs[name].strip()[-800:]}")
    out = course / "standalone"
    c.ok(not failed and all((out / f).is_file() for f in STANDALONE.values()),
         "pages export, each to standalone/<its path on the website>.html", "\n        ".join(failed))

    def read(name: str) -> str:
        p = out / STANDALONE[name]
        return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
    pages = {name: read(name) for name in STANDALONE}

    outside, website = [], []
    for name, html in pages.items():
        for tag, value in Links(html).links:
            if value.startswith(("data:", "#", "mailto:")):
                continue
            if value.startswith(("http:", "https:")):
                if tag in ("script", "link", "img", "iframe", "source") and value != BRIGHTSPACE_FONTS:
                    outside.append(f"{name}: <{tag}> {value}")
            else:
                outside.append(f"{name}: <{tag}> {value}")
        website += [f"{name}: {m}" for m in ('id="quarto-sidebar"', 'id="TOC"', 'class="course-pdf"',
                                             'class="course-history"', "page-navigation", "quarto-search")
                    if m in html]
    c.ok(pages["lessons/week_01/lesson1.md"] and not outside,
         "everything a page uses is in the file; only Brightspace's Lato comes from outside", "\n        ".join(outside))
    c.ok(not website, "no sidebar, table of contents, search, PDF button, page navigation or footer",
         "\n        ".join(website))
    c.ok(not any(SECRET in html for html in pages.values()), "no private content")

    lesson = pages["lessons/week_01/lesson1.md"]
    css = page_css(lesson)
    c.ok(f'<link rel="stylesheet" href="{BRIGHTSPACE_FONTS}"' in lesson and "fonts.googleapis" not in css
         and "--bs-root-font-size: 19px" in css and "--bs-body-color: rgb(32, 33, 34)" in css,
         "Brightspace's body text: its Lato (linked, not Google's), 19px, its text colour")
    c.ok("<math" in lesson and "mathjax" not in lesson.lower() and 'id="mermaid-figure-1"' in lesson
         and "__esbuild_esm_mermaid" not in lesson,
         "maths as MathML and Mermaid as SVG, made at build time (no MathJax, no Mermaid script)")
    c.ok("Open the slides" not in lesson and '<span class="course-outcome"' in lesson
         and '<a class="course-outcome"' not in lesson and "course-term-ref" not in lesson
         and 'class="course-terms"' in lesson,
         "no slides box, outcome badges without a link to the outcome map, key terms without definitions on hover")
    todos = Links(lesson).todos
    c.ok(sorted(set(todos)) == ["info/assessment.qmd", "lessons/week_01/index.qmd", "lessons/week_01/lesson2.qmd",
                                "slides/week_01/lesson1.pdf"] and lesson.count('<span class="course-todo">[TODO]</span>') == len(todos) == 5
         and 'title="Link to lessons/week_01/lesson2"' in lesson,
         "links to other pages and files: their text, marked, with a red [TODO]", str(todos))
    log = logs["lessons/week_01/lesson1.md"]
    c.ok("lesson 2 -> Lesson two (lessons-week_01-lesson2.html) (2 times)" in log
         and "assessment -> Assessment (info-assessment.html)" in log
         and "week overview -> Week 1: Basics (lessons-week_01.html)" in log
         and "slides -> slides/week_01/lesson1.pdf (a file)" in log,
         "the placeholders are listed after the export, with the file each target page becomes", log)
    assignment = pages["assignments/week_01/assignment1.md"]
    c.ok("logbook1" not in assignment and "Generative AI" in assignment
         and Links(assignment).todos == ["info/genai.qmd"],
         "an assignment: no logbook box; the GenAI box, its link to the policy a placeholder")
    c.ok(".zip" not in pages["assignments/week_01/assignment2/index.md"]
         and "Starter files" not in pages["assignments/week_01/assignment2/index.md"], "no box with the starter files")
    c.ok('class="course-todo-link" data-target="exams/exam1.qmd"' in pages["info/assessment"],
         "a generated page, named by its path on the website")

    sizes = {name: len(html.encode("utf-8")) for name, html in pages.items()}
    c.ok(sizes["info/assessment"] < 150_000 and all(size < 400_000 for size in sizes.values()),
         "pages are small: what they cannot use is taken out (a page of text under 150 kB)",
         ", ".join(f"{name}: {size // 1000} kB" for name, size in sizes.items()))
    font = [name for name, html in pages.items() if "bootstrap-icons" in page_css(html) and "@font-face" in page_css(html)
            and re.search(r"@font-face\{[^}]*bootstrap-icons", page_css(html))]
    ce = pages["lessons/week_02/lesson1.md"]
    c.ok(not font and '<svg class="course-icon"' in ce and 'class="bi bi-cpu"' not in ce,
         "no icon font: the Compiler Explorer link's icons are drawn inline", f"with the font: {font}")
    wrong = [name for name, html in pages.items()
             if ("* Bootstrap v5" in html) != ("data-bs-toggle" in markup(html))
             or ('.tippy=t(' in html) != any(h in markup(html) for h in slim.HOVERS)
             or ("data:text/css" in html[:html.find("</head>")])]
    c.ok(not wrong and "* Bootstrap v5" in lesson and "* Bootstrap v5" not in pages["info/assessment"],
         "Bootstrap's script only with tabs or collapsible callouts, tippy only with something to hover; CSS as text",
         str(wrong))

    refused = run(course_cmd + ["standalone", "references/datasheet.pdf", "--source", str(course)], cwd=course)
    c.ok(refused.returncode == 1 and "it is a file, not a page" in refused.stdout,
         "a file is not exported, and the reason is given", refused.stdout.strip())
    refused = run(course_cmd + ["standalone", "glossary/review", "--source", str(course)], cwd=course)
    c.ok(refused.returncode == 1 and "the review deck reads the glossary" in refused.stdout,
         "the review deck is not exported, and the reason is given", refused.stdout.strip())
    refused = run(course_cmd + ["standalone", "lessons/week_01/nothing.md", "--source", str(course)], cwd=course)
    c.ok(refused.returncode == 2 and "is not a page of the course" in refused.stdout,
         "a page that is not there is reported", refused.stdout.strip())
    refused = run(course_cmd + ["standalone", "--source", str(course)], cwd=course)
    c.ok(refused.returncode == 2 and "the menu needs a terminal" in refused.stdout,
         "without a terminal, the menu asks for the page to be named", refused.stdout.strip())
    status = run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=course).stdout
    c.ok(not re.search(r"(standalone|\.build-standalone)/", status),
         "git ignores standalone/ and .build-standalone/ without a change to the course", status)

    try:
        chrome = str(tools.installed("chrome"))
    except tools.ToolError as e:
        c.skip("pages on their own in a browser", str(e))
        return
    # Offline, as a check that nothing is missing: the console stays empty, the diagrams get their size.
    console, sized = [], False
    for name, file in STANDALONE.items():
        shot = run([chrome, "--no-sandbox", "--host-resolver-rules=MAP * ~NOTFOUND", "--enable-logging=stderr", "--v=0",
                    "--virtual-time-budget=8000", "--dump-dom", (out / file).as_uri()])
        console += [f"{name}: {line}" for line in shot.stdout.splitlines() if "CONSOLE" in line]
        if name == "lessons/week_01/lesson1.md":
            sized = bool(re.search(r'id="mermaid-figure-1"[^>]*max-width', shot.stdout))
    c.ok(not console and sized, "offline in Chrome: no errors on the console of any page, the Mermaid diagram at its own size",
         "\n        ".join(console))
    # What was taken out made no difference: each page looks exactly like Quarto's whole output.
    different = []
    for name, whole in STILL.items():
        different += [f"{name}: {d}" for d in same_screenshots(chrome, course / ".build-standalone" / "_site" / whole,
                                                               out / STANDALONE[name])]
    c.ok(not different, "each page looks exactly as before the scripts and CSS it cannot use were taken out "
                        "(screenshots at 1100 and 390 px)", ", ".join(different))
    for script, name in (("statemachine_browser.js", "lessons/week_02/lesson4.md"),
                         ("superloop_browser.js", "lessons/week_02/lesson5.md"),
                         ("pwm_browser.js", "lessons/week_02/lesson6.md")):
        result = run([tools.quarto(), "run", str(REPO / "tests" / script), chrome, str(out / STANDALONE[name])])
        lines = ANSI.sub("", result.stdout).strip().splitlines()
        c.ok(result.returncode == 0 and lines and lines[-1].endswith(" ok, 0 failed"),
             f"tests/{script} passes on the page on its own", "\n        ".join(lines[-12:]))


def check_slim_logic(c: Checks) -> None:
    """slim.py: what a page on its own keeps of the CSS and JavaScript (course standalone)."""
    c.section("Pages on their own: what they keep (slim.py)")
    css = ('/* a comment */ a:not(.btn){color:red}.btn{color:blue}.x .y{a:b}.cw-z.g1{c:d}:root{--v:1}'
           '@media (min-width:1px){.y{e:f}.gone{g:h}}@media print{.gone{i:j}}'
           '@font-face{font-family:"bootstrap-icons";src:url(i.woff)}.bi::before,[class^="bi-"]::before{font-family:bootstrap-icons}'
           '.bi-cpu::before{content:"\\f2d6"}@font-face{font-family:Other;src:url(o.woff)}'
           '@keyframes spin{to{opacity:0}}.spinner{animation:spin 1s}.qq-3{k:l}')
    scripts = "el.className = 'cw-' + kind; el.classList.add(`qq-${n}`);"
    out = slim.purge_css(css, slim.Used('<div class="y"></div>' + scripts, scripts, '<div class="y"></div>'))
    c.ok("a:not(.btn){color:red}" in out and ".btn{" not in out and ":root{--v:1}" in out and "comment" not in out,
         "a class inside :not() is not needed; a rule for a class that is not on the page goes", out)
    c.ok(".x .y" not in out and "@media (min-width:1px){.y{e:f}}" in out and "print" not in out,
         "rules in @media are purged too, and an empty @media goes", out)
    c.ok(".qq-3{k:l}" in out and ".cw-z.g1" not in out,
         "a class that a script builds from a string stays (`qq-${n}`); one that is only partly built goes", out)
    with_widget = slim.purge_css(css, slim.Used(scripts, scripts, '<div class="course-widget"></div>'))
    c.ok(".cw-z.g1{c:d}" in with_widget, "on a page with a widget, every selector with a cw- class stays", with_widget)
    c.ok("bootstrap-icons\";src" not in out and "Other" not in out and "@keyframes" not in out,
         "the icon font goes without a rule for one of its icons; unused fonts and keyframes go", out)
    page = ('<html><head><script>/*!\n  * Bootstrap v5.3.1 (https://getbootstrap.com/)\n */ var b;</script>'
            '<script>/**\n * @popperjs/core v2.11.7 - MIT License\n */ var p;</script>'
            '<link rel="stylesheet" href="data:text/css,.t%7Bcolor%3Ared%7D.u%7Bcolor%3Ablue%7D"></head>'
            '<body><p class="t">text</p></body></html>')
    out = slim.slim(page)
    c.ok("Bootstrap" not in out and "popperjs" not in out and "<style>\n.t{color:red}\n</style>" in out
         and "data:text/css" not in out, "without tabs or hovers, Bootstrap's script and Popper go; the CSS is text", out)
    out = slim.slim(page.replace('<p class="t">', '<a data-bs-toggle="tab" class="t">'))
    c.ok("Bootstrap v5" in out and "popperjs" in out, "with tabs, both stay", out)


def check_menu_logic(c: Checks) -> None:
    """The menu of `course standalone`, driven by key names (menu.py needs no terminal for this)."""
    c.section("The menu of course standalone")
    E = menu.Entry
    lesson = E("Lesson", "lessons/week_01/lesson1.qmd")
    m = menu.Menu("T", [E("Home", "index.qmd"),
                        E("Week 1", children=[E("Week 1", "lessons/week_01/index.qmd"), lesson]),
                        E("datasheet", "references/datasheet.pdf", reason="a file")])
    results = [m.press(k) for k in (menu.UP, menu.DOWN, menu.DOWN, menu.DOWN)]
    c.ok(results == [None] * 4 and m.cursor == 2, "Up and Down move, and stop at the ends")
    c.ok(m.press(menu.ENTER) is None and m.message == "datasheet can't be exported: a file." and m.cursor == 2,
         "Enter on an entry that can't be exported says why, and the menu stays", m.message)
    c.ok(m.press(menu.UP) is None and m.message == "" and m.press(menu.RIGHT) is None and m.cursor == 0
         and m.entries[1] is lesson, "Right opens a section; its own page comes first")
    c.ok(m.press(menu.LEFT) is None and m.cursor == 1 and m.press(menu.ENTER) is None and m.press(menu.DOWN) is None
         and m.press(menu.ENTER) is lesson, "Left goes back to where it was, Enter opens a section and exports a page")
    m.press(menu.ESC)
    c.ok(m.press(menu.ESC) == menu.QUIT and menu.Menu("T", [lesson]).press(menu.QUIT) == menu.QUIT,
         "Esc goes back, and leaves the menu at the top; q leaves it")
    many = menu.Menu("A course with a very long title", [E(f"Page {i:02} with a long name", f"p{i}.qmd") for i in range(30)])
    for _ in range(25):
        many.press(menu.DOWN)
    screen = [re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", line) for line in many.lines(24, 12)]
    c.ok(any("Page 25" in line for line in screen) and "Page 00" not in " ".join(screen)
         and "  (more below)" in screen and all(len(line) <= 24 for line in screen),
         "a long menu scrolls to the cursor, and long lines are cut to the terminal's width", "\n        ".join(screen))


def check_template_command(c: Checks, course_cmd: list[str], course: Path) -> None:
    """`course template list` and `copy` (after the build: the copy adds a file to the course)."""
    c.section("Templates (course template)")
    listed = run(course_cmd + ["template", "list"]).stdout.split()
    c.ok({"genAI/not-allowed.md", "genAI/custom.md", "genAI/assignment-tutor.md"} <= set(listed) and len(listed) == 9,
         "`course template list`: the policy pages and the assignment boxes", " ".join(listed))
    copy = run(course_cmd + ["template", "copy", "genai/Tutor", "--source", str(course)])
    target = course / "templates" / "genAI" / "tutor.md"
    builtin = REPO / "src" / "course_tools" / "assets" / "templates" / "genAI" / "tutor.md"
    c.ok(copy.returncode == 0 and target.is_file() and target.read_bytes() == builtin.read_bytes(),
         "`course template copy` puts the template in the course's templates/ (any case, .md may be left out)",
         copy.stdout.strip())
    again = run(course_cmd + ["template", "copy", "genAI/tutor.md", "--source", str(course)])
    c.ok(again.returncode != 0 and "--force" in again.stdout, "a second copy is refused, unless --force", again.stdout.strip())
    target.unlink()


def compiler_explorer_links(html: str) -> list[tuple[str, dict]]:
    """(mode, first session of the client state) of every Compiler Explorer link."""
    links = []
    for mode, state in re.findall(r'<div class="course-ce" data-ce-mode="(\w+)">'
                                  r'<a href="https://godbolt.org/clientstate/([^"]+)"', html):
        data = json.loads(base64.urlsafe_b64decode(state + "=" * (-len(state) % 4)))
        links.append((mode, data["sessions"][0]))
    return links


def check_practice(c: Checks, read) -> None:
    c.section("Self-checks, predictions and comparisons (lessons/week_02/lesson1)")
    p = main_content(read("lessons/week_02/lesson1.html"))
    kinds = re.findall(r'class="course-check" data-kind="(\w+)"', p)
    c.ok(kinds == ["choice"] * 3 + ["fill"] * 3, "three multiple-choice and three fill-in checks", f"found: {kinds}")
    inputs = re.findall(r'<input type="(radio|checkbox)" name="check-(\d+)"', p)
    c.ok(inputs == [("radio", "1")] * 3 + [("checkbox", "2")] * 2 + [("checkbox", "3")] * 3,
         "radio buttons for one right option; checkboxes for several, or with type=multiple", f"found: {inputs}")
    c.ok(p.count('class="course-feedback" hidden') == 2 and 'class="course-explanation" hidden' in p,
         "feedback per option and an explanation, hidden until checked")
    blanks = [(kind, htmllib.unescape(answer))
              for kind, answer in re.findall(r'class="course-blank[^"]*" data-type="(\w+)" data-answer="([^"]*)"', p)]
    c.ok(blanks == [("int", "42"), ("hex", "0x2A"), ("bin", "101010"), ("float", "0.1"), ("float", "100"),
                    ("text", "volatile"), ("text", "ISR"), ("text", "PORTB |= (1 << 5);")],
         "blanks with their types, guessed or set", f"found: {blanks}")
    c.ok(all(a in p for a in ('data-precision="0.001"', 'data-precision="1%"', 'data-case="sensitive"',
                              'data-spaces="ignore"', 'data-accept="interrupt service routine|interrupt handler"',
                              '<span class="course-blank-unit">ms</span>')),
         "blank options: precision, case, spaces, other accepted answers, unit")
    c.ok('class="course-predict"' in p and "<textarea" in p and 'class="course-answer" hidden' in p
         and "PREDICT-ANSWER" in p, "prediction with a hidden answer")
    c.ok('class="course-compare wrong-right"' in p and p.count('class="course-compare-column"') == 2
         and "Without volatile" in p, "comparison of two code blocks, with labels")

    c.section("Compiler Explorer links")
    links = compiler_explorer_links(p) + compiler_explorer_links(main_content(read("lessons/week_02/lesson2.html")))
    modes = [mode for mode, _ in links]
    c.ok(modes == ["run", "asm", "asm", "asm", "exe", "asm", "run", "asm"], "a link for every code block with ce",
         f"modes: {modes}")
    if len(links) != 8:
        return
    s = [session for _, session in links]

    def compiler(session):
        first = (session.get("compilers") or [{}])[0]
        return first.get("id"), first.get("options")

    arm, x86 = ("carmug1520", "-O2 -mcpu=cortex-m0plus -mthumb"), ("cg152", "-O2")
    c.ok(compiler(s[1]) == arm and compiler(s[2]) == arm, "asm: the course compiler (general.yaml)")
    first = s[0]["compilers"][0]
    c.ok(compiler(s[0]) == x86 and first.get("filters") == {"execute": True}
         and first.get("specialoutputs") == ["compilerOutput"],
         "run: the course's run compiler, assembly and the program's output")
    executor = (s[4].get("executors") or [{}])[0]
    c.ok(not s[4].get("compilers") and executor.get("compiler") == {"id": "cg152", "options": "-O2"}
         and executor.get("stdin") == "Q\nR" and executor.get("arguments") == "-v",
         "exe: only the program's output, with input and arguments")
    c.ok(compiler(s[5]) == ("cavrg1520", "-Os -mmcu=atmega328p") and "ATmega328P" in p,
         "a code block overrides compiler, options and target")
    c.ok(compiler(s[6]) == x86, "ce=\"asm exe\" becomes run")
    c.ok(compiler(s[7]) == ("rv32-cgcc1520", "-O2 -march=rv32imac -mabi=ilp32 --param=max-inline-insns-single=10"),
         "front matter overrides the course settings (and -- in flags stays intact)")
    c.ok("<1>" not in s[3]["source"] and "return x * x;" in s[3]["source"], "annotation markers are left out of the code")
    c.ok(all(session["language"] == "c" for session in s), "the language comes from the code block")
    annotated = p.find('class="code-annotation-container-grid"')
    c.ok(0 < annotated < p.find('class="course-ce"', p.find("square")), "the link comes after the annotations")


def check_terms(c: Checks, read) -> None:
    c.section("Key terms")
    g = main_content(read("glossary/index.html"))
    ids = re.findall(r'<dt><span id="(term-[\w-]+)" class="course-term"', g)
    c.ok(ids == ["term-isr", "term-linker", "term-period", "term-superloop", "term-volatile"],
         "glossary: the terms from A to Z",
         f"found: {ids}")
    c.ok("NOT-A-TERM" not in g, "a key-terms block in a code block is not read")
    c.ok("DUPLICATE-DEFINITION" not in g, "of a term defined twice, the glossary has the first definition")
    c.ok('data-aliases="interrupt service routine|interrupt handler"' in g and 'data-week="2"' in g
         and '<span id="term-linker" class="course-term">' in g,
         "aliases and weeks; no week for a term defined outside the weeks")
    c.ok('Introduced in <a href="../lessons/week_01/lesson1.html#term-isr">' in g
         and 'href="../references/cheatsheet.html#term-linker"' in g, "each term links to where it is introduced")
    c.ok('href="../lessons/week_01/lesson2.html"' in g, "links in definitions work from the glossary")
    lesson = main_content(read("lessons/week_01/lesson1.html"))
    c.ok('class="course-terms"' in lesson and '<span id="term-isr" class="course-term-name">' in lesson,
         "the key-terms box of a lesson, with the ids the glossary links to")
    review = read("glossary/review.html")
    c.ok('class="course-review"' in main_content(review) and 'class="course-pdf"' not in review,
         "the review page, without a PDF button")
    home = read("index.html")
    c.ok('href="./glossary/index.html"' in home and 'href="./glossary/review.html"' in home,
         "a Key terms section in the sidebar")
    c.ok("course-term-ref" in read("lessons/week_02/lesson1.html"), "the definitions-on-first-use script is on the pages")


def check_outcomes(c: Checks, read) -> None:
    c.section("Learning outcomes of pages, outcome map")

    def badges(page: str) -> list[tuple[str, str, str]]:
        """(link, id, shown name) of the learning-outcome badges of a page."""
        banner = re.search(r'<div class="course-outcomes">(.*?)</div>', main_content(read(page)), re.S)
        return [(href, lo_id or name, name) for href, lo_id, name in
                re.findall(r'<a class="course-outcome" href="([^"]+)"[^>]*>(?:<span class="course-outcome-id">'
                           r'([^<]*)</span>)?([^<]*)</a>', banner.group(1) if banner else "")]

    lesson = badges("lessons/week_02/lesson1.html")
    c.ok(lesson == [("../../info/outcomes.html#lo1", "LO1", "Superloops"), ("../../info/outcomes.html#lo2", "LO2", "LO2")],
         "badges show the title (or the id without one) and link to the outcome map", f"found: {lesson}")
    c.ok(badges("assignments/week_01/assignment1.html") == [("../../info/outcomes.html#lo2", "LO2", "LO2"),
                                                            ("../../info/outcomes.html#lo4", "LO4", "Code reviews")],
         "outcome ids in the front matter are not case-sensitive")
    c.ok(badges("exams/exam1.html") == [("../info/outcomes.html#lo2", "LO2", "LO2")], "an unknown outcome is left out")
    c.ok(not badges("lessons/week_01/lesson2.html"), "no badges without outcomes")
    c.ok('data-text="LO1: Write a superloop in C."' in read("lessons/week_02/lesson1.html")
         and re.search(r'about \d+ min read', read("lessons/week_02/lesson1.html")),
         "the whole outcome on hover, and the reading time")
    m = main_content(read("info/outcomes.html"))
    rows = [re.sub(r"<[^>]+>|\s+", " ", r).split() for r in re.findall(r"<tr[^>]*>(.*?)</tr>", m, re.S)]
    c.ok(rows[1:] == [["LO1", "Superloops", "●", "●", "Written", "exam"],
                      ["LO2", "●", "●", "●", "Written", "exam,", "Practical"],
                      ["LO3", "Debugging", "Written", "exam"],
                      ["LO4", "Code", "reviews", "●", "Practical"]],
         "outcome map: the weeks (and other pages) that cover each outcome, and where it is assessed", f"rows: {rows}")
    c.ok('id="lo2"' in m and 'href="../assignments/week_01/assignment1.html"' in m
         and 'href="../exams/exam1.html"' in m and "No pages work towards this outcome yet." in m,
         "outcome map: the pages of each outcome")
    info = main_content(read("info/index.html"))
    c.ok("<strong>LO1: Superloops</strong>" in info and "<strong>LO2</strong>" in info
         and 'href="../info/outcomes.html"' in info, "course information: outcome titles and a link to the map")
    c.ok("<strong>Debugging</strong> – Find bugs" in main_content(read("info/assessment.html")),
         "assessment page: outcome titles")
    c.ok('href="./info/outcomes.html"' in read("index.html"), "the outcome map in the sidebar")


def check_widget_logic(c: Checks) -> None:
    c.section("Widget logic (quarto run tests/widgets.js)")
    try:
        out, lines = run([tools.quarto(), "run", str(REPO / "tests" / "widgets.js")]), []
        lines = ANSI.sub("", out.stdout).strip().splitlines()
    except tools.ToolError as e:
        out, lines = None, [str(e)]
    c.ok(out is not None and out.returncode == 0 and lines and lines[-1].endswith(" ok, 0 failed"),
         "PDF answers checked like a student's answer, for every kind of challenge; encoders and shifts"
         + (f" ({lines[-1]})" if lines else ""), "\n        ".join(lines[-15:]))


def check_statemachine_logic(c: Checks) -> None:
    c.section("State machine logic and layout (quarto run tests/statemachine.js)")
    try:
        out, lines = run([tools.quarto(), "run", str(REPO / "tests" / "statemachine.js")]), []
        lines = ANSI.sub("", out.stdout).strip().splitlines()
    except tools.ToolError as e:
        out, lines = None, [str(e)]
    c.ok(out is not None and out.returncode == 0 and lines and lines[-1].endswith(" ok, 0 failed"),
         "machines run as the examples say, mistakes are reported, layouts do not overlap"
         + (f" ({lines[-1]})" if lines else ""), "\n        ".join(lines[-15:]))


def check_superloop_logic(c: Checks) -> None:
    c.section("Superloop interpreter (quarto run tests/superloop.js)")
    try:
        out, lines = run([tools.quarto(), "run", str(REPO / "tests" / "superloop.js")]), []
        lines = ANSI.sub("", out.stdout).strip().splitlines()
    except tools.ToolError as e:
        out, lines = None, [str(e)]
    c.ok(out is not None and out.returncode == 0 and lines and lines[-1].endswith(" ok, 0 failed"),
         "C's integer rules, undefined behaviour as on a Pico, the lesson programs, goals and the PDF form"
         + (f" ({lines[-1]})" if lines else ""), "\n        ".join(lines[-15:]))


def check_superloop_gcc(c: Checks, course: Path) -> None:
    """The interpreter against gcc: random expressions, and the programs of the test course's blocks (from the build)."""
    c.section("Superloop interpreter against gcc (quarto run tests/superloop_gcc.js)")
    cc = os.environ.get("CC", "gcc")
    if not shutil.which(cc):
        if os.environ.get("CI"):
            c.ok(False, "gcc is installed (CI installs gcc-multilib)", f"{cc} not found")
        else:
            c.skip("the superloop interpreter against gcc", f"{cc} not installed")
        return
    data = json.loads((course / ".build" / "_course" / "superloops.json").read_text(encoding="utf-8"))
    blocks = [{"where": f"block {k[:8]}", "config": json.loads(e["config"])} for k, e in sorted(data["blocks"].items()) if "config" in e]
    path = course.parent / "superloop-blocks.json"
    path.write_text(json.dumps(blocks), encoding="utf-8")
    env = dict(os.environ, SUPERLOOP_REQUIRE_M32="1") if os.environ.get("CI") else None
    try:
        out = run([tools.quarto(), "run", str(REPO / "tests" / "superloop_gcc.js"), str(path)], env=env)
        lines = ANSI.sub("", out.stdout).strip().splitlines()
    except tools.ToolError as e:
        out, lines = None, [str(e)]
    c.ok(out is not None and out.returncode == 0 and lines and lines[-1].endswith(" ok, 0 failed"),
         "random expressions give gcc's values, and undefined behaviour where UBSan (gcc's or clang's) finds it; "
         "C written without extra parentheses is read as gcc reads it, and rejected where gcc rejects it; every block program compiles"
         + (f" ({lines[0]}; {lines[-1]})" if lines else ""), "\n        ".join(lines[-15:]))


def check_superloops(c: Checks, read, dist: Path) -> None:
    c.section("Superloop blocks (lessons/week_02/lesson5)")
    html = read("lessons/week_02/lesson5.html")
    p = main_content(html)
    divs = re.findall(r'<div class="course-superloop" id="([\w-]+)"(?: data-config="([^"]*)")?>', p)
    configs = [json.loads(htmllib.unescape(cfg)) if cfg else {} for _, cfg in divs]
    c.ok(len(divs) == 9, "a block for every ```superloop, not for one shown inside a code block", f"found {len(divs)}")
    if len(divs) == 9:
        c.ok([d[0] for d in divs[:3]] == ["superloop-1", "alarm-challenge", "superloop-3"],
             "every block has an id: the block's own, or superloop-<n>")
        c.ok(configs[1].get("goal", {}).get("outputs") == {"LED_PIN": "off"} and "while (true)" in configs[0]["variants"]["checking"],
             "off stays text (YAML 1.2 booleans: only true and false); the programs as text", json.dumps(configs[1].get("goal")))
    c.ok("NOT-A-SUPERLOOP" in p and p.count('class="sl-error"') == 1 and len(divs) == 9 and not divs[8][1],
         "a block in a code block is shown as code; unreadable YAML is reported on the page (a mistake in a readable block: by the script)")
    c.ok("data-yaml" not in p, "editable blocks have no YAML on the published site")
    c.ok(re.search(r'<script src="[^"]*site_libs/quarto-contrib/course-superloop-\w+/superloop\.js"', html)
         and "course-superloop" not in read("lessons/week_02/lesson4.html"), "the superloop script, only on pages with superloop blocks")
    try:
        chrome = str(tools.installed("chrome"))
    except tools.ToolError as e:
        c.skip("superloop blocks in a browser", str(e))
        return
    out = run([tools.quarto(), "run", str(REPO / "tests" / "superloop_browser.js"), chrome,
               str(dist / "lessons" / "week_02" / "lesson5.html")])
    lines = ANSI.sub("", out.stdout).strip().splitlines()
    c.ok(out.returncode == 0 and lines and lines[-1].endswith(" ok, 0 failed"),
         "in a browser: presses on both variants, a challenge, stepping, undefined behaviour noted, the terminal (tests/superloop_browser.js)"
         + (f" ({lines[-1]})" if lines else ""), "\n        ".join(lines[-15:]))


def check_statemachines(c: Checks, read, dist: Path) -> None:
    c.section("State machines (lessons/week_02/lesson4)")
    html = read("lessons/week_02/lesson4.html")
    p = main_content(html)
    divs = re.findall(r'<div class="course-statemachine" id="([\w-]+)"(?: data-config="([^"]*)")?>', p)
    configs = [json.loads(htmllib.unescape(cfg)) if cfg else {} for _, cfg in divs]
    c.ok(len(divs) == 8, "a state machine for every ```statemachine block, not for one shown inside a code block",
         f"found {len(divs)}")
    if len(divs) == 8:
        c.ok([d[0] for d in divs[:3]] == ["statemachine-1", "debouncer", "statemachine-3"],
             "every state machine has an id: the block's own, or statemachine-<n>")
        states = configs[0].get("states", {})
        c.ok(configs[0].get("initial") == "OFF" and states.get("OFF", {}).get("on") == {"pressed": "ON / LED on"},
             "on:, ON and OFF stay text (YAML 1.2 booleans: only true and false)", json.dumps(configs[0])[:200])
        c.ok(configs[2]["states"]["STOPPED"]["entry"] == "LED on stop limit print \"stopped\"",
             "lines without dashes are one line, as in the browser's YAML reader", configs[2]["states"]["STOPPED"]["entry"])
    c.ok("NOT-A-STATEMACHINE" in p and p.count('class="sm-error"') == 1,
         "a state machine in a code block is shown as code; unreadable YAML is reported on the page")
    c.ok("data-yaml" not in p, "editable state machines have no YAML on the published site")
    lib = re.search(r'<script src="[^"]*site_libs/quarto-contrib/(course-statemachine-\w+)/dagre\.min\.js"></script>\s*'
                    r'<script src="[^"]*site_libs/quarto-contrib/course-statemachine-\w+/statemachine\.js"', html)
    c.ok(lib and (dist / "site_libs" / "quarto-contrib" / lib.group(1) / "dagre.min.js.LEGAL.txt").is_file()
         and "course-statemachine" not in read("lessons/week_02/lesson3.html"),
         "dagre, its licence and the state machine script, only on pages with state machines")
    try:
        chrome = str(tools.installed("chrome"))
    except tools.ToolError as e:
        c.skip("state machines in a browser", str(e))
        return
    out = run([tools.quarto(), "run", str(REPO / "tests" / "statemachine_browser.js"), chrome,
               str(dist / "lessons" / "week_02" / "lesson4.html")])
    lines = ANSI.sub("", out.stdout).strip().splitlines()
    c.ok(out.returncode == 0 and lines and lines[-1].endswith(" ok, 0 failed"),
         "in a browser: clicks move the machines, bounces, timers, text and log (tests/statemachine_browser.js)"
         + (f" ({lines[-1]})" if lines else ""), "\n        ".join(lines[-15:]))


def check_widgets(c: Checks, read) -> None:
    c.section("Widgets (lessons/week_02/lesson3)")
    html = read("lessons/week_02/lesson3.html")
    p = main_content(html)
    divs = re.findall(r'<div class="course-widget" id="([\w-]+)"(?: data-config="([^"]*)")?>', p)
    configs = [json.loads(htmllib.unescape(cfg)) if cfg else {} for _, cfg in divs]
    c.ok(len(divs) == 21, "a widget for every ```widget block, not for one shown inside a code block", f"found {len(divs)}")
    types = [cfg.get("type") for cfg in configs]
    c.ok(types == ["number"] * 4 + ["arithmetic"] * 4 + ["shift"] + ["register"] * 3 + ["frame"] * 4 + ["packet"]
         + ["dial", "register", "number", None], "the configurations of the widgets, as JSON", f"types: {types}")
    if len(configs) == 21:
        c.ok(configs[3].get("value") == "16045690984503111693", "64-bit values are passed as text (no rounding in JavaScript)")
        c.ok(divs[0][0] == "widget-1" and divs[2][0] == "wheel", "every widget has an id: the block's own, or widget-<n>")
        c.ok(configs[0].get("widths") == [8, 16, 32] and configs[5].get("widths") == [4, 8, 32],
             "widths, the choices of the width control, reach the browser")
    c.ok("NOT-A-WIDGET" in p and p.count('class="cw-error"') == 1, "a widget in a code block is shown as code; unreadable YAML is reported on the page")
    c.ok("data-yaml" not in p, "editable widgets have no YAML on the published site")
    c.ok(re.search(r'<script src="[^"]*site_libs/quarto-contrib/course-widgets-\w+/widgets\.js"', html)
         and "course-widgets" not in read("lessons/week_02/lesson1.html"), "the widget script, only on pages with widgets")


def check_pwm(c: Checks, read, dist: Path) -> None:
    c.section("PWM widgets (lessons/week_02/lesson6)")
    p = main_content(read("lessons/week_02/lesson6.html"))
    divs = re.findall(r'<div class="course-widget" id="([\w-]+)"(?: data-config="([^"]*)")?>', p)
    configs = [json.loads(htmllib.unescape(cfg)) if cfg else {} for _, cfg in divs]
    c.ok(len(divs) == 13 and all(cfg.get("type") == "pwm" for cfg in configs), "a widget for every ```widget block", f"found {len(divs)}")
    if len(divs) == 13:
        c.ok(configs[10]["goal"]["frequency"] == "10 kHz +/- 100 Hz" and configs[2]["goal"]["duty"] == "25%" and configs[7]["goal"] == "decode",
             "goals reach the browser as they are written", json.dumps(configs[10]["goal"]))
    data = json.loads((dist.parent / ".build" / "_course" / "widgets.json").read_text(encoding="utf-8"))
    entries = {json.dumps(json.loads(e["config"])): e for e in data["widgets"].values() if '"type":"pwm"' in e.get("config", "")}
    drawn = [entries.get(json.dumps(cfg)) or {} for cfg in configs]
    if len(drawn) == 13:
        c.ok(all(f">{t}<" in drawn[0].get("svg", "") for t in ("wrap = 3", "level A = 1", "level B = 3", "output A", "output B", "SETTINGS: wrap and levels", "RESULT: the outputs")),
             "the PDF picture: a label for every line, the settings apart from the result")
        c.ok("One tick: Δt = 1 / 125 MHz = 8 ns" in drawn[2].get("svg", "") and "wrap = __________" in drawn[2].get("svg", ""),
             "the PDF exercise: the length of a tick, and blanks to fill in")
        c.ok(drawn[6].get("svg") and "exercise" not in drawn[6], "a brightness challenge is a picture only")
        c.ok(drawn[11].get("svg") and "exercise" not in drawn[11], "a goal that cannot be reached is a picture only")
    try:
        chrome = str(tools.installed("chrome"))
    except tools.ToolError as e:
        c.skip("PWM widgets in a browser", str(e))
        return
    out = run([tools.quarto(), "run", str(REPO / "tests" / "pwm_browser.js"), chrome,
               str(dist / "lessons" / "week_02" / "lesson6.html")])
    lines = ANSI.sub("", out.stdout).strip().splitlines()
    c.ok(out.returncode == 0 and lines and lines[-1].endswith(" ok, 0 failed"),
         "in a browser: challenges, dragging by mouse and touch, slow motion, LEDs, reduced motion (tests/pwm_browser.js)"
         + (f" ({lines[-1]})" if lines else ""), "\n        ".join(lines[-15:]))


def check_site(c: Checks, dist: Path, html_only: bool) -> None:
    def read(rel: str) -> str:
        p = dist / rel
        return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""

    c.section("Pages and files")
    missing = [rel for rel in PAGES + FILES if not (dist / rel).is_file()]
    c.ok(not missing, "all pages and files are there", f"missing: {missing}")
    c.ok(not (dist / "lessons" / "week1").exists(), "a wrongly named week directory is not published")
    c.ok(not (dist / "templates").exists(), "the course's templates/ is not published")

    c.section("Private files")
    private = [p.relative_to(dist).as_posix() for p in dist.rglob("*") if "private" in p.relative_to(dist).parts]
    c.ok(not private, "no `private` directory is published", f"found: {private}")
    leaks = [p.relative_to(dist).as_posix() for p in dist.rglob("*")
             if p.is_file() and SECRET.encode() in p.read_bytes()]
    c.ok(not leaks, "no private content in any published file (search index included)", f"found in: {leaks}")
    zip_path = dist / "assignments/week_01/assignment2/week_01-assignment2.zip"
    names = zipfile.ZipFile(zip_path).namelist() if zip_path.is_file() else []
    c.ok(names == ["week_01-assignment2/.clang-format", "week_01-assignment2/main.c"],
         "the starter zip has the starter files (hidden ones too), without private ones and those in .courseignore",
         f"zip contains: {names}")

    c.section("Not published: .courseignore, folders at the root other than the course's own")
    found = sorted(p.relative_to(dist).as_posix() for p in dist.rglob("*")
                   if {"staff", "code", "demo"} & set(p.relative_to(dist).parts) or p.name == "grades.xlsx")
    c.ok(not found, "no root staff/ or code/, no folder or file that .courseignore names is published (even linked)",
         f"found: {found}")
    c.ok("KEEP-XLSX" in read("references/keep.xlsx"), "a file that a `!` line publishes again is published (linked)")
    c.ok(not (dist / ".courseignore").exists() and not (dist / "lessons/week_01/.courseignore").exists(),
         ".courseignore itself is not published")
    lesson = read("lessons/week_01/lesson2.html")
    c.ok('href="../../references/keep.xlsx"' in lesson and 'href="../../code/main.c"' in lesson,
         "the links stay on the page (Quarto's): the warning is the build's")

    c.section("Navigation")
    home = read("index.html")
    sidebar = home[home.find('id="quarto-sidebar"'):home.find("</nav>", home.find('id="quarto-sidebar"'))]
    c.ok("Week 1: Basics" in sidebar and "Week 2: Interrupts" in sidebar,
         "weeks are named after the title of their README")
    c.ok(0 <= sidebar.find("lesson2.html") < sidebar.find("lesson10.html"), "pages are in natural order (2 before 10)")
    c.ok("logbook1" not in sidebar, "a logbook is not in the sidebar")
    html_files = [p for p in dist.rglob("*.html")]
    qmd = [p.relative_to(dist).as_posix() for p in html_files if re.search(r'href="[^"]*\.qmd[#"]', p.read_text(errors="replace"))]
    c.ok(not qmd, "no links to .qmd files", f"in: {qmd}")
    md = [p.relative_to(dist).as_posix() for p in html_files
          if re.search(r'href="(?![^"]*(?:logbook1|staff/notes|private/secret|references/gallery)\.md")[^"]*\.md[#"]',
                       p.read_text(errors="replace"))]
    c.ok(not md, "no links to .md files (except logbook downloads, and pages that are not published on purpose)",
         f"in: {md}")
    try:
        index = json.loads(read("search.json"))
        c.ok(any("Superloops" in json.dumps(e) for e in index), "the search index covers the pages")
    except json.JSONDecodeError as e:
        c.ok(False, "the search index is valid JSON", str(e))

    c.section("Lesson with all Markdown features (lessons/week_01/lesson1)")
    html = read("lessons/week_01/lesson1.html")
    m = main_content(html)
    if html_only:
        c.ok('class="course-pdf"' not in m, "no PDF button without PDFs")
    else:
        c.ok('class="course-pdf"' in m and 'href="lesson1.pdf" target="_blank"' in m, "PDF button, opens in a new tab")
    c.ok("Open the slides" in m and 'href="../../slides/week_01/lesson1.pdf" target="_blank"' in m,
         "slides box with the slides PDF")
    for target, what in (("../../lessons/week_01/lesson2.html", "lesson2.md"),
                         ("../../info/assessment.html", "info/assessment.yaml"),
                         ("../../lessons/week_01/index.html", "README.md")):
        c.ok(f'href="{target}"' in m, f"a link to {what} leads to its page")
    c.ok('class="math inline"' in m and 'class="math display"' in m, "inline and display math")
    c.ok("callout-tip" in m and "CALLOUT-TIP-TEXT" in m, "callout")
    # Quarto makes a callout's text 90 % (.9rem); the theme sets it back, later in the same file
    css = "".join(p.read_text(encoding="utf-8") for p in (dist / "site_libs" / "bootstrap").glob("bootstrap*.min.css"))
    sizes = re.findall(r"\.callout\.callout-style-simple \.callout-body\{[^}]*?font-size:([^;}]+)", css)
    c.ok(sizes[-1:] == ["1rem"], "callout text and code as big as the rest of the page", f"font-size of the callout body: {sizes}")
    c.ok('<span class="callout-teaser">CALLOUT-TEASER-TEXT, <em>in Markdown</em></span>' in m
         and "CALLOUT-FOLDED-TEXT" in m and "teaser=" not in m, "a closed callout with a teaser (Markdown) under its title")
    c.ok(re.search(r"\.callout-header\.collapsed \.callout-teaser\{display:block", css) is not None,
         "the teaser shows only while the callout is closed")
    c.ok("panel-tabset" in m, "tabs")
    c.ok(m.count('class="code-annotation-anchor') == 2 and "&lt;1&gt;" not in m,
         "C code annotations (// <1>) become annotation numbers")
    c.ok(m.count("SHOWN-NEVER-RUN") == 1, "an executable cell is shown, not run")
    c.ok("mermaid-js" in m and 'data-layout-align="center"' in m, "Mermaid diagram, centred")
    c.ok(m.count('<img src="data:image/svg+xml') == 3, "PlantUML diagrams are inline SVG")
    c.ok(m.count('class="course-diagram" style="text-align: center"') == 2,
         "PlantUML diagrams are centred unless they set fig-align")
    svgs = [base64.b64decode(b).decode("utf-8", "replace")
            for b in re.findall(r'<img src="data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)', m)]
    c.ok(any('data-diagram-type="CLASS"' in svg and "GraphvizPin" in svg for svg in svgs),
         "a PlantUML class diagram, laid out by Graphviz")
    c.ok('src="images/figure.svg"' in m, "image")
    c.ok("<hr" in m and "<li>first item</li>" in m, "a rule followed by text, and a list right after text")
    c.ok(all(line in m for line in FOOTER), "footer with the dates and author from git")
    c.ok("classList.add('embedded')" in html, "embedded mode script (Brightspace)")

    c.section("Other lessons")
    lesson2, lesson10 = main_content(read("lessons/week_01/lesson2.html")), main_content(read("lessons/week_01/lesson10.html"))
    c.ok("No presentation yet" in lesson2, "a lesson without slides says so")
    c.ok("No presentation yet" not in lesson10 and "Open the slides" not in lesson10, "`slides: false` hides the box")

    c.section("Assignments and logbooks")
    a1 = main_content(read("assignments/week_01/assignment1.html"))
    a2 = main_content(read("assignments/week_01/assignment2/index.html"))
    logbook = read("assignments/week_01/logbook1.html")
    c.ok("Generative AI: allowed, with citation" in a1 and "GENAI-NOTE-TEXT" in a1,
         "an assignment can allow GenAI, with a note")
    c.ok("Generative AI: not allowed" in a2, "other assignments follow the course policy")
    c.ok("GENAI-OWN-BOX-TEXT" in a2 and 'href="../../../info/genai.html"' in a2 and "GENAI-COMMENT-NOT-SHOWN" not in a2,
         "the course's own template of the GenAI box (templates/genAI/), with the link to the policy page")
    c.ok('href="logbook1.md"' in a1 and "logbook1.html" in a1, "logbook box: download and preview")
    c.ok('href="week_01-assignment2.zip"' in a2, "starter files box with the zip")
    c.ok("assignment1.html" in main_content(logbook) and 'class="course-pdf"' not in logbook,
         "logbook preview links back and has no PDF")
    published = dist / "assignments/week_01/logbook1.md"
    c.ok(published.is_file() and published.read_bytes() == (COURSE / "assignments/week_01/logbook1.md").read_bytes(),
         "the logbook is published unchanged")

    c.section("Course information pages")
    info = main_content(read("info/index.html"))
    c.ok("Write a superloop in C." in info and "course-levels" in info and "Kernighan" in info,
         "course information: learning outcomes, levels, literature")
    c.ok(all(line in info for line in FOOTER), "generated pages have a footer from their YAML file")
    assessment = main_content(read("info/assessment.html"))
    c.ok(assessment.count('class="assessment-matrix"') == 2, "an assessment matrix per component")
    c.ok("RUBRIC-DESCRIPTION-TEXT" in assessment and 'id="blooms-taxonomy"' in assessment
         and 'id="krathwohls-taxonomy"' in assessment and 'href="#krathwohls-taxonomy"' in assessment,
         "rubric, and the legends of Bloom's and Krathwohl's taxonomies, linked from the introduction")
    c.ok(assessment.count('class="assessment-matrix-domain"') == 3 and "Total of the component: 100%" in assessment
         and -1 < assessment.find("Cognitive domain") < assessment.find("RUBRIC-DESCRIPTION-TEXT"),
         "a mixed course: every matrix table says its domain; the practical has a table for each domain")
    c.ok(re.search(r"<strong>Coordinators</strong>.*Test Coordinator.*Second Coordinator", info, re.S),
         "course information: two coordinators")
    c.ok(-1 < info.find("course-levels") < info.find("ORGANIZATION-TEXT") < info.find("TOPIC-PLAIN") < info.find("Kernighan"),
         "course information: organization and topics, after the level and before the literature")
    rows = [re.sub(r"<[^>]+>", "", row).split() for row in re.findall(r"<tr.*?</tr>", info, re.S)]
    c.ok(["1", "TOPIC-PLAIN"] in rows and ["2", "TOPIC-LINKED", "LO1,", "LO2"] in rows and ["3", "TOPIC-UNKNOWN-OUTCOME"] in rows,
         "topics: numbered from 1, with their learning outcomes; an unknown outcome is left out", f"rows: {rows}")
    c.ok('outcomes.html#lo1">LO1</a>' in info, "topics: a learning outcome links to the outcome map")
    c.ok(-1 < assessment.find("weighted average") < assessment.find("RESIT-GENERAL-TEXT")
         < assessment.find("RESIT-EXAM-TEXT") < assessment.find("RETAKE-PRACTICAL-TEXT") < assessment.find('class="assessment-matrix"'),
         "assessment: resits after the final grade, the general rules and then those of the components")
    c.ok(re.search(r"<strong>Written exam:</strong>\s*RESIT-EXAM-TEXT", assessment)
         and re.search(r"<strong>Practical:</strong>.*?<ul>\s*<li>RETAKE-PRACTICAL-TEXT", assessment, re.S),
         "assessment: `resit` and `retake` of a component, with a Markdown list")
    c.ok("Generative AI and academic integrity" in read("info/genai.html"), "GenAI policy page")
    c.ok("House rules" in read("info/rules.html"), "extra page in info/")

    check_practice(c, read)
    check_terms(c, read)
    check_outcomes(c, read)
    check_widgets(c, read)
    check_statemachines(c, read, dist)
    check_superloops(c, read, dist)
    check_pwm(c, read, dist)
    # the PDF pictures, drawn at build time (the stage, before `stage --preview` changes it)
    data = json.loads((dist.parent / ".build" / "_course" / "widgets.json").read_text(encoding="utf-8"))
    svgs = [e.get("svg", "") for e in data["widgets"].values() if '"bit_values":true' in e.get("config", "")]
    values = "".join(re.findall(r'class="cw-wv-val"[^>]*>([01])<', svgs[0])) if svgs else ""
    c.ok(len(svgs) == 1 and values.startswith("00001001001"),
         "bit values under the bit labels: start, D0 … D7, parity and stop of 'H' (0x48, even parity)", f"values: {values[:22]}")

    c.section("Draft pages are not published")
    # lessons/week_01/lesson2.md links to the draft page on purpose (a warning; Quarto keeps the link to the .md)
    deliberate = b'href="../../references/gallery.md"'
    leaks = [p.relative_to(dist).as_posix() for p in [*dist.rglob("*.html"), dist / "search.json"]
             if p.is_file() and (b"DRAFT-ONLY-TEXT" in p.read_bytes()
                                 or b"gallery" in p.read_bytes().replace(deliberate, b""))]
    c.ok(not (dist / "references" / "gallery.html").exists() and not leaks,
         "a page with draft: true is not in the site, the search index or any link "
         "(but the one a page makes on purpose, with a warning)", f"found in: {leaks}")

    if html_only:
        c.skip("PDFs", "--html-only")
        return
    c.section("PDFs")
    expected_pdfs = [rel[:-5] + ".pdf" for rel in PAGES]
    bad = [rel for rel in expected_pdfs
           if not (dist / rel).is_file() or not (dist / rel).read_bytes().startswith(b"%PDF")]
    c.ok(not bad, "every page has a PDF", f"missing or invalid: {bad}")
    c.ok(not (dist / "assignments/week_01/logbook1.pdf").exists(), "a logbook preview has no PDF")
    c.ok(not (dist / "glossary/review.pdf").exists(), "the review page has no PDF")
    pdf = (dist / "lessons/week_01/lesson1.pdf").read_bytes() if (dist / "lessons/week_01/lesson1.pdf").is_file() else b""
    c.ok(f"{SITE_URL}lessons/week_01/lesson2.html".encode() in pdf, "links in PDFs point to the website")
    practice_pdf = dist / "lessons/week_02/lesson1.pdf"
    c.ok(practice_pdf.is_file() and b"https://godbolt.org/clientstate/" in practice_pdf.read_bytes(),
         "Compiler Explorer links in PDFs")
    if shutil.which("pdffonts"):
        fonts = run(["pdffonts", str(dist / "lessons/week_01/lesson1.pdf")]).stdout
        c.ok("Lato-Regular" in fonts and "Lato-Bold" in fonts,
             "PDFs use Lato, which comes with course-tools (CI does not install it)", fonts)
    else:
        c.skip("fonts of the PDFs", "pdffonts not installed")
    if not shutil.which("pdftotext"):
        c.skip("text of the PDFs", "pdftotext not installed")
        return

    def text(rel: str) -> str:
        out = run(["pdftotext", str(dist / rel), "-"])
        # Typst puts a zero-width space before an element with an id.
        return re.sub(r"[\s\u200b]+", " ", out.stdout)

    t = text("lessons/week_01/lesson1.pdf")
    c.ok("Superloops" in t and "CALLOUT-TIP-TEXT" in t and "Open the slides" in t, "lesson PDF: title, callout, slides")
    c.ok("CALLOUT-FOLDED-TEXT" in t and "CALLOUT-TEASER-TEXT" not in t, "lesson PDF: a closed callout is open, without its teaser")
    c.ok("// ①" in t and "① Configure the hardware once." in t, "lesson PDF: code annotations as circled numbers")
    c.ok(all(line in t for line in FOOTER), "lesson PDF: footer from git")
    c.ok("GENAI-NOTE-TEXT" in text("assignments/week_01/assignment1.pdf"), "assignment PDF: GenAI box")
    t = text("lessons/week_02/lesson1.pdf")
    questions, _, key = t.partition(" Answers ")
    c.ok("Question 6." in questions and "Prediction 1." in questions and "PREDICT-ANSWER" not in questions
         and "EXPLANATION-SINGLE" not in questions, "practice PDF: questions without the answers")
    c.ok(all(a in key for a in ("Correct: volatile", "0.1 ms (± 0.001)", "ISR (also right: interrupt service routine",
                                "EXPLANATION-SINGLE", "PREDICT-ANSWER")),
         "practice PDF: answers, feedback and explanations at the end")
    g = text("glossary/index.pdf")
    c.ok("Glossary" in g and "linker" in g and "Introduced in Superloops (Week 1: Basics)" in g, "glossary PDF")
    c.ok("Key terms superloop" in text("lessons/week_01/lesson1.pdf"), "lesson PDF: the key-terms box")
    c.ok("Learning outcomes: Superloops (LO1), LO2 · about" in text("lessons/week_02/lesson1.pdf"),
         "lesson PDF: the learning outcomes and the reading time")
    c.ok("LO3: Debugging" in text("info/outcomes.pdf"), "outcome map PDF")
    t = text("info/index.pdf")
    # pdftotext reads the table column by column.
    c.ok("ORGANIZATION-TEXT" in t and "# Topic 1 TOPIC-PLAIN 2 TOPIC-LINKED 3 TOPIC-UNKNOWN-OUTCOME Learning outcomes LO1, LO2" in t,
         "course information PDF: organization and topics", t)
    c.ok(f"{SITE_URL}info/outcomes.html#lo1".encode() in (dist / "info/index.pdf").read_bytes(),
         "course information PDF: the learning outcome of a topic links to the website")
    t = text("info/assessment.pdf")
    c.ok("Resits RESIT-GENERAL-TEXT" in t and "Written exam: RESIT-EXAM-TEXT" in t and "RETAKE-PRACTICAL-TEXT" in t,
         "assessment PDF: the rules for resits")
    c.ok("Affective domain (Krathwohl’s taxonomy)" in t and "Total of the component: 100%" in t
         and "Characterizing" in t and "Krathwohl’s taxonomy of the affective domain" in t,
         "assessment PDF: the tables of a mixed component, and Krathwohl's legend", t)
    t = text("lessons/week_02/lesson3.pdf")
    questions, _, key = t.partition(" Answers ")
    c.ok("WIDGET-TITLE" in questions and "binary 1101 0010 hexadecimal 0xD2 · uint8_t 210 · int8_t −46" in questions
         and "Try it on the website." in questions, "widget PDF: a picture of the widget, with its title and a link, "
         "the stdint.h types of its readings")
    c.ok("Exercise 5." in questions and "Exercise 6." not in questions and "'O' 0x4F" not in questions,
         "widget PDF: challenges are exercises, without their answers")
    c.ok(all(a in key for a in ("Exercise 1 1101 0010 (0xD2)", "For example A =",
                                "TIMCTRL = 0xC3 (1100 0011): EN = 1, MODE = 2 (periodic), DIV = 3.",
                                "GPIO_CFG = (GPIO_CFG & ~(0x3u << 8)) | (0x2u << 8);", "frame 1: 'O' 0x4F, frame 2: 'K' 0x4B.")),
         "widget PDF: the answers at the end")
    c.ok("This widget cannot be shown: unknown type" in questions, "widget PDF: a widget with a mistake says so")
    c.ok("'\\r' 0x0D" in questions and "'\\n' 0x0A" in questions,
         "widget PDF: C escapes in text data (Hi\\r\\n), frames named by their escapes")
    t = text("lessons/week_02/lesson6.pdf")
    questions, _, key = t.partition(" Answers ")
    c.ok("One slice, two channels" in questions and "Try it on the website." in questions and "Period: T = (wrap + 1) · Δt = (3 + 1) · 8 ns = 32 ns" in questions,
         "PWM PDF: a picture with its title, its numbers and a link")
    c.ok("Exercise 7." in questions and "Exercise 8." not in questions and "wrap = 12499" not in questions and "One tick: Δt = 1 / 125 MHz = 8 ns" in questions,
         "PWM PDF: challenges are exercises that give the tick, without their answers; a brightness challenge is none")
    c.ok(all(a in key for a in ("Exercise 1 wrap = 12499, level A = 3125: 10 kHz, a duty of 25 %.", "pwm_set_wrap(slice, 12499);",
                                "wrap = 65534, level A = 65535: a duty of 100 %.", "clkdiv = 2, wrap = 62499, level A = 31250",
                                "wrap = 4, level A = 3: one period is 5 ticks (40 ns)", "wrap = 12499: 10 kHz.")),
         "PWM PDF: the answers at the end")
    c.ok("Make LED A look half as bright" in questions and "looks 50" not in key, "PWM PDF: a brightness challenge has its task and no answer")
    c.ok("PWM-UNREACHABLE-TASK" in questions and "This widget cannot be shown: wrap is 0 … 65535, not 70000" in questions,
         "PWM PDF: a goal that cannot be reached is a picture; a widget with a mistake says so")
    t = text("lessons/week_02/lesson4.pdf")
    c.ok("SM-TITLE SM-TASK" in t and "State pressed OFF ON | LED on ON OFF | LED off" in t
         and "Try it on the website." in t, "state machine PDF: title, task, picture and transition table, and a link")
    c.ok("Variables: interval = 500, count = 0." in t and "Values of set_blinking: 200, 1000." in t and "[count >= 2] DONE" in t,
         "state machine PDF: the first values of the variables, the values of a button, a guard in the table")
    c.ok("SM-DOOR" in t and "[door closed] ARMED; [door open] RINGING" in t and "door_opening" in t,
         "state machine PDF: a pin's own words for its levels, read by a guard, and an own name for its event")
    c.ok("btn_just_pressed()" in t and "PRESSED | send pressed – PRESSED – RELEASED" in t and 'RUNNING STOPPED | print "lap"' in t,
         "state machine PDF: machines side by side, a dash for an ignored event, an internal action")
    c.ok("This state machine cannot be shown: state A, on presed" in t, "state machine PDF: a machine with a mistake says so")
    t = text("lessons/week_02/lesson5.pdf")
    questions, _, key = t.partition(" Answers ")
    c.ok("SL-TITLE" in questions and "Live on the website In the PDF, this is one run of the program" in questions and "Run it on the website." in questions
         and "SL-TASK sleeping" in questions and "if (gpio_get(BUTTON_PIN)) {" in questions,
         "superloop PDF: title, the note that it runs live (with a link), task, the variant's name and its code")
    c.ok("With the script: BUTTON_PIN pressed at 0.3 s for 0.4 s. The press was never read. At the end: armed = true." in questions
         and "The press was read. At the end: armed = false." in questions, "superloop PDF: the caption of each variant's run")
    c.ok("Exercise 1. SL-CHALLENGE" in questions and "Live on the website This exercise is done on the website" in questions and "Do it on the website." in questions
         and "SL-ANSWER" not in questions, "superloop PDF: a challenge is an exercise, without its answer")
    c.ok("SL-ANSWER Press once, for longer than 50 ms. (BUTTON_PIN pressed at 0.1 s for 0.15 s: armed is false and LED_PIN is off at 0.15 s.)" in key,
         "superloop PDF: the answer at the end, checked: when the goal was met")
    c.ok("count = −2145967296" in questions and "This superloop cannot be shown: \"flavour\" is not a setting" in questions
         and "This superloop cannot be shown: the YAML cannot be read" in questions,
         "superloop PDF: undefined behaviour permitted (the counter wrapped); a block with a mistake says so")
    c.ok('With the script: the terminal opened at 1.5 s, typed "5" at 2 s. One print was dropped (the Pico was not on USB yet).' in questions
         and "The terminal at the end: Playing 5 beeps. Enter a number (1-9):" in questions
         and "Enter a number (1-9): Playing 5 beeps. Enter a number (1-9):" in questions,
         "superloop PDF: the terminal's steps and the dropped print in the caption, the terminal's screen at the end")
    c.ok('(No presses: the terminal shows "t = 1.0" at 1 s.)' in key and "t = 1.250 s" in key,
         "superloop PDF: a goal on the terminal's text, its answer with the screen")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--course", default="course", help='command to run course-tools (default: "course")')
    parser.add_argument("--html-only", action="store_true", help="skip the PDFs (faster)")
    parser.add_argument("--keep", action="store_true", help="keep the build directory")
    args = parser.parse_args()

    course_cmd = shlex.split(args.course)
    # The commands run in the test course; keep a relative PYTHONPATH=src working.
    if os.environ.get("PYTHONPATH"):
        os.environ["PYTHONPATH"] = os.pathsep.join(
            str(Path(p).resolve()) for p in os.environ["PYTHONPATH"].split(os.pathsep) if p)
    if not shutil.which(course_cmd[0]):
        sys.exit(f"error: {course_cmd[0]} not found. Run ./install.sh --local, or see --help.")

    tmp = Path(tempfile.mkdtemp(prefix="course-check-"))
    course = tmp / "course"
    shutil.copytree(COURSE, course)
    commit(course)
    print(f"Test course: {course}")

    c = Checks()
    check_info_logic(c)
    check_widget_logic(c)
    check_statemachine_logic(c)
    check_superloop_logic(c)
    check_slim_logic(c)
    check_menu_logic(c)
    check_incremental_logic(c)
    check_publish_logic(c)
    check_courseignore_git(c)
    if check_tools(c, course_cmd) and check_build(c, course_cmd, course, args.html_only):
        check_superloop_gcc(c, course)   # the blocks as the build read them (before `stage --preview`)
        check_site(c, course / "dist", args.html_only)
        check_preview_stage(c, course_cmd, course)
        check_build_after_preview(c, course_cmd, course, args.html_only)
        check_template_command(c, course_cmd, course)
        check_standalone(c, course_cmd, course)

    print(f"\n{c.passed} passed, {len(c.failed)} failed" + (f", {len(c.skipped)} skipped" if c.skipped else ""))
    if c.failed or args.keep:
        print(f"The build is kept in {course}")
    else:
        shutil.rmtree(tmp, ignore_errors=True)
    return 1 if c.failed else 0


if __name__ == "__main__":
    sys.exit(main())
