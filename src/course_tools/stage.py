"""Turn a course repository into a Quarto website project (the "stage").

The stage is a generated directory (``.build/`` by default). It contains the
course pages converted to ``.qmd``, generated pages (course information,
assessment), starter-file zips, the theme/filters from this package, and a
generated ``_quarto.yml``. Only files that changed are rewritten, so that
``quarto preview`` re-renders just what was edited.
"""

from __future__ import annotations

import io
import json
import os
import posixpath
import re
import shutil
import stat
import sys
import urllib.parse
import zipfile
from dataclasses import dataclass
from importlib import resources
from pathlib import Path, PurePosixPath

import yaml

from . import compiler_explorer, genai, history, info, outcomes, publish, statemachine, superloop, templates, terms, widgets
from .course import Course, Page, Week
from .markdown import join_front_matter, links, natural_key, rewrite_fences, separate_thematic_breaks, split_front_matter

ASSETS_DIR = "_course"            # theme, filters and Typst includes inside the stage
MANIFEST = ".course-stage.json"   # files written by the stager (for cleanup)
# Copied whole (without what is not published); of slides/, only the lectures' PDFs.
COPIED_DIRS = tuple(d for d in publish.CONTENT_DIRS if d != "slides")
ROOT_FILE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".pdf"}
# Never in a starter zip; nor is anything that is not published, but other hidden files are (.gitignore, ...).
ZIP_SKIP = {".git", ".DS_Store", "__pycache__", ".idea", ".vscode"}
# Pandoc Markdown, plus what GitHub allows too: a list directly after a line of text.
MARKDOWN_READER = "markdown+lists_without_preceding_blankline"
# At the top of a draft page (draft: true), which only `course preview` shows.
DRAFT_NOTE = ("::: {.callout-note}\n## Draft\nThis page has `draft: true`: it is shown in `course preview` "
              "only, and not published.\n:::\n\n")


@dataclass
class Options:
    site_url: str | None = None
    pdf: bool = True                  # also render a PDF of every page
    plantuml: list[str] | None = None  # command used to run PlantUML
    widget_cache: Path | None = None   # results of the widget checks, kept between builds
    statemachine_cache: Path | None = None   # the same for state machines
    superloop_cache: Path | None = None      # and for superloop blocks
    preview: bool = False              # course preview: draft pages, and editable widgets, state machines and superloop blocks
    standalone: bool = False           # course standalone: pages on their own, for Brightspace (see quarto_config)


# --------------------------------------------------------------------------
# Desired stage content
# --------------------------------------------------------------------------

def _rel_link(from_page: PurePosixPath, target: PurePosixPath) -> str:
    return posixpath.relpath(str(target), str(from_page.parent))


def _zip_bytes(directory: Path, top: str, rules: publish.Rules) -> bytes:
    """Zip a directory deterministically (stable bytes for unchanged input), without what is not
    published (`private`, .courseignore); hidden files are zipped, except those in ZIP_SKIP."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in rules.walk(directory, hidden=False, skip=ZIP_SKIP):
            if path.name.endswith(".pyc"):
                continue
            arcname = f"{top}/{path.relative_to(directory).as_posix()}"
            zi = zipfile.ZipInfo(arcname, date_time=(1980, 1, 1, 0, 0, 0))
            zi.external_attr = (stat.S_IMODE(path.stat().st_mode) | stat.S_IFREG) << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, path.read_bytes())
    return buf.getvalue()


def _page_meta(page: Page, course: Course, extra: dict) -> dict:
    meta = dict(page.meta)
    for key in ("slides", "order", "genai", "logbook", "compiler_explorer", "outcomes", "draft"):
        meta.pop(key, None)
    meta["title"] = page.title
    meta["engine"] = "markdown"   # never execute code; diagrams still work
    course_page = {"kind": page.kind, "dir": str(page.rel.parent) if str(page.rel.parent) != "." else ""}
    if page.week is not None:
        course_page["week"] = meta.pop("course-week", f"Week {page.week}")
    course_page.update(extra)
    meta["course-page"] = course_page
    return meta


def _week_materials(week: Week, page: Page) -> str:
    """Markdown list of a week's materials, appended to the week overview."""
    lines = []
    for p in week.lectures:
        lines.append(f"- [{p.title}]({_rel_link(page.rel, p.rel)})")
    if week.assignments_overview:
        lines.append(f"- [{week.assignments_overview.title}]({_rel_link(page.rel, week.assignments_overview.rel)})")
    for p in week.assignments:
        lines.append(f"- [{p.title}]({_rel_link(page.rel, p.rel)})")
    if not lines:
        return ""
    return "\n\n## This week\n\n" + "\n".join(lines) + "\n"


def desired_files(course: Course, opts: Options) -> dict[str, bytes | Path]:
    """Map of stage-relative path -> content (bytes) or source file to copy."""
    files: dict[str, bytes | Path] = {}
    root = course.root

    # 1. Plain files (images, data, ...) from the content directories; nothing that is not published.
    rules = course.rules or publish.Rules.load(root)
    strays: list[Path] = []
    for d in COPIED_DIRS:
        base = root / d
        if not base.is_dir() or rules.ignored(base, True):
            continue
        for p in rules.walk(base, strays=strays):
            files[p.relative_to(root).as_posix()] = p
    for p in strays:
        print(f"warning: {p.relative_to(root).as_posix()} is not read: only the {publish.IGNORE_FILE} "
              "at the root of the course is", file=sys.stderr)
    for p in sorted(root.iterdir()):
        if p.is_file() and p.suffix.lower() in ROOT_FILE_EXTS and not rules.ignored(p, False):
            files[p.name] = p
    for p in course.drafts:   # draft pages are not published, not even as Markdown
        files.pop(p.relative_to(root).as_posix(), None)
    # Slides: only the exported PDFs are published.
    for week in course.weeks:
        for s in week.slides:
            files[str(s)] = root / s
    for f in course.reference_files:
        files[str(f)] = root / f

    # 2. Pages (Markdown sources replaced by their .qmd version).
    templates.check(root)
    genai_level = genai.level(course.genai, root) if course.genai is not None else None
    if course.genai is None:
        print("warning: no info/genAI.yaml: the course has no generative-AI policy "
              "(Saxion's default applies: allowed, with citation)", file=sys.stderr)
    dates = {} if opts.standalone else history.file_history(root)   # a page on its own has no footer

    def page_history(source: Path | None) -> dict | None:
        """Footer data (added / last changed / author) of a source file, from git; none for a page on its own."""
        if source is None or opts.standalone:
            return None
        return history.footer(dates.get(source.relative_to(root).as_posix()))

    los = info.learning_outcomes(course.general)
    covered = []   # (page, its learning outcomes), for the outcome map
    found_widgets = []
    found_machines = []
    found_loops = []
    for page in course.pages():
        if page.src is not None:
            files.pop(page.src.relative_to(root).as_posix(), None)
        extra: dict = {}
        if found := outcomes.of_page(page.meta.get("outcomes"), los, page.src.relative_to(root).as_posix()):
            extra["outcomes"] = outcomes.badges(page.rel, found)
            covered.append((page, found))
        if found := page_history(page.src):
            extra["history"] = found
        # A page on its own (course standalone) has no boxes with files: slides, starter files, logbooks.
        if page.kind == "lecture" and page.slides_expected and not opts.standalone:
            extra["slides"] = _rel_link(page.rel, page.slides) if page.slides else False
        if page.starter_dir is not None and not opts.standalone:
            week_dir = page.starter_dir.parent.parent.name
            zip_name = f"{week_dir}-{page.starter_dir.parent.name}.zip"
            zip_rel = page.rel.parent / zip_name
            files[str(zip_rel)] = _zip_bytes(page.starter_dir, zip_name[:-4], rules)
            extra["starter"] = zip_name
        if page.logbooks and not opts.standalone:
            extra["logbooks"] = [
                {"title": lb.title,
                 "download": _rel_link(page.rel, PurePosixPath(lb.src.relative_to(root).as_posix())),
                 "preview": _rel_link(page.rel, lb.rel)}
                for lb in page.logbooks
            ]
        if page.kind == "logbook":
            # The original Markdown file is published unchanged, for download.
            files[page.src.relative_to(root).as_posix()] = page.src
            extra["download"] = page.src.name
            extra["assignment"] = {"title": page.assignment.title,
                                   "href": _rel_link(page.rel, page.assignment.rel)}
        if ids := terms.page_ids(course.terms, str(page.rel)):
            extra["terms"] = ids
        ce = compiler_explorer.settings(page.meta.get("compiler_explorer"), page.src.relative_to(root).as_posix())
        if ce:
            extra["compiler-explorer"] = compiler_explorer.encode(ce)
        if page.kind == "assignment":
            rule = genai.assignment_rule(genai_level, page.meta.get("genai"), page.src.relative_to(root).as_posix(), root)
            if rule is not None:
                policy = _rel_link(page.rel, PurePosixPath("info/genai.qmd"))
                extra["genai"] = {**rule, "text": rule["text"].replace("{policy}", policy), "policy": policy}
        body = separate_thematic_breaks(rewrite_fences(page.body))
        source = page.src.relative_to(root).as_posix() if page.src else str(page.rel)
        found_widgets += widgets.find(body, source)
        found_machines += statemachine.find(body, source)
        found_loops += superloop.find(body, source)
        if page.meta.get("draft") is True:
            body = DRAFT_NOTE + body
        if page.kind == "week" and page.meta.get("materials", True) is not False:
            week = next(w for w in course.weeks if w.overview is page)
            body = body.rstrip() + "\n" + _week_materials(week, page)
        meta = _page_meta(page, course, extra)
        meta.pop("materials", None)
        if page.kind == "logbook":
            meta["format"] = "html"   # a preview only; students hand in their own PDF
        files[str(page.rel)] = join_front_matter(meta, body).encode("utf-8")

    if found_widgets:
        files[widgets.DATA] = widgets.data(found_widgets, opts.widget_cache, editable=opts.preview)
    if found_machines:
        files[statemachine.DATA] = statemachine.data(found_machines, opts.statemachine_cache, editable=opts.preview)
    if found_loops:
        files[superloop.DATA] = superloop.data(found_loops, opts.superloop_cache, editable=opts.preview)

    # 3. Generated pages.
    generated = generated_pages(course)
    general_yaml = root / "info" / "general.yaml"
    if "index.qmd" in generated:
        files["index.qmd"] = _generated(info.default_home(course.general), "", page_history(general_yaml))
    files["info/index.qmd"] = _generated(
        info.general_page(course.general, "info/assessment.qmd" in generated, "info/genai.qmd" in generated,
                          outcomes.MAP in generated),
        "info", page_history(general_yaml))
    if outcomes.MAP in generated:
        files[outcomes.MAP] = _generated(
            outcomes.map_page(los, covered, [(w.number, w.label) for w in course.weeks], course.assessment), "info")
    if "info/assessment.qmd" in generated:
        files["info/assessment.qmd"] = _generated(info.assessment_page(course.assessment, course.general),
                                                  "info", page_history(root / "info" / "assessment.yaml"))
    if "info/genai.qmd" in generated:
        # the footer's dates: of the course's own policy page, if it has one
        files["info/genai.qmd"] = _generated(genai.policy_page(genai_level, root), "info",
                                             page_history(genai.policy_file(genai_level, root) or course.genai_file))
    if terms.GLOSSARY in generated:
        files[terms.GLOSSARY] = _generated(terms.glossary_page(course.terms), "glossary", kind="glossary")
        # The review deck works in the browser only: no PDF.
        files[terms.REVIEW] = _generated(terms.review_page(), "glossary", kind="review", html_only=True)

    # 4. Theme, filters, extensions.
    assets = resources.files("course_tools") / "assets"
    for rel, data in _walk_resources(assets):
        if rel.startswith("texts/"):   # used by the stager itself
            continue
        if rel.startswith("fonts/") and not opts.pdf:   # Lato, for the PDFs only
            continue
        target = rel if rel.startswith("_extensions/") else f"{ASSETS_DIR}/{rel}"
        files[target] = data

    # 5. Project configuration.
    files["_quarto.yml"] = yaml.safe_dump(
        quarto_config(course, opts), sort_keys=False, allow_unicode=True, width=1000
    ).encode("utf-8")
    _warn_unpublished_links(course, files, rules)
    return files


_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def _local_target(target: str) -> str | None:
    """The file a link or picture of a page points to, relative to the page; None for a web
    address, an anchor on the page, a path from the site's root or a shortcode."""
    target = target.strip()
    if target.startswith("<") and target.endswith(">"):
        target = target[1:-1].strip()
    if not target or target.startswith(("#", "/", "\\")) or _SCHEME.match(target) or "{{" in target:
        return None
    return urllib.parse.unquote(target.split("#", 1)[0].split("?", 1)[0]) or None


def _why_unpublished(rel: str, rules: publish.Rules, draft: bool) -> str:
    """Why a file of the course (relative to its root) that is not staged is not published."""
    why = rules.why(rel)
    if why == "private":
        return "it is in a `private` folder"
    if why == "hidden":
        return "it is hidden: its name, or a folder's, starts with `.`"
    if why:
        return why     # .courseignore, line N: pattern
    if draft:
        return "it is a draft page, with `draft: true`"
    first = rel.split("/", 1)[0]
    if "/" not in rel:
        return "of the files at the root, only README.md, pictures and PDFs are published"
    if first not in publish.CONTENT_DIRS:
        return f"{first}/ is not one of the folders that the website is made from"
    if first == "slides":
        return "of slides/, only the PDFs in slides/week_NN/ are published"
    return "it is not part of the website"


def _warn_unpublished_links(course: Course, files: dict, rules: publish.Rules) -> None:
    """Warn about links and pictures of pages that point to a file of the course that is not
    published: on the website, they would lead nowhere."""
    root = course.root
    pages = {p.src for p in course.pages() if p.src is not None}
    drafts = set(course.drafts)
    for page in course.pages():
        if page.src is None:
            continue
        source = page.src.relative_to(root).as_posix()
        seen = set()
        for kind, written in links(page.body):
            target = _local_target(written)
            if target is None or (kind, target) in seen:
                continue
            seen.add((kind, target))
            path = Path(os.path.normpath(page.src.parent / target))
            if not path.is_file() or not path.is_relative_to(root) or path in pages:
                continue
            rel = path.relative_to(root).as_posix()
            if rel in files:
                continue
            print(f"warning: {source}: {kind} {target}, which is not published "
                  f"({_why_unpublished(rel, rules, path in drafts)})", file=sys.stderr)


def generated_pages(course: Course) -> list[str]:
    """Generated pages (stage paths): from the YAML files, and the glossary."""
    pages = ["info/index.qmd"]
    if course.home is None:
        pages.append("index.qmd")
    if course.assessment is not None:
        pages.append("info/assessment.qmd")
    if course.genai is not None:
        pages.append("info/genai.qmd")
    if info.learning_outcomes(course.general) and any(p.meta.get("outcomes") for p in course.pages()):
        pages.append(outcomes.MAP)
    if course.terms:
        pages += [terms.GLOSSARY, terms.REVIEW]
    return pages


def _generated(text: str, directory: str, page_history: dict | None = None,
               kind: str = "info", html_only: bool = False) -> bytes:
    meta, body = split_front_matter(text)
    meta["engine"] = "markdown"
    meta["course-page"] = {"kind": kind, "dir": directory}
    if page_history:
        meta["course-page"]["history"] = page_history
    if html_only:
        meta["format"] = "html"
    return join_front_matter(meta, body).encode("utf-8")


def _literal(text: str) -> str:
    """`text` as a metadata string, which Quarto reads as Markdown: a Windows path
    (C:\\Users) or a name like _x_ in a path would change. Escape all punctuation."""
    return re.sub(r"([!-/:-@\[-`{-~])", r"\\\1", text)


def _walk_resources(base, prefix=""):
    for entry in base.iterdir():
        rel = f"{prefix}{entry.name}"
        if entry.is_dir():
            yield from _walk_resources(entry, rel + "/")
        else:
            yield rel, entry.read_bytes()


# --------------------------------------------------------------------------
# _quarto.yml
# --------------------------------------------------------------------------

def _nav_item(page: Page, text: str | None = None):
    return {"href": str(page.rel), "text": text or page.title}


def sidebar(course: Course) -> list:
    contents: list = [{"href": "index.qmd", "text": "Home"}]

    info_section = {"section": "Course information", "href": "info/index.qmd", "contents": []}
    generated = generated_pages(course)
    if "info/assessment.qmd" in generated:
        info_section["contents"].append({"href": "info/assessment.qmd", "text": "Assessment"})
    if "info/genai.qmd" in generated:
        info_section["contents"].append({"href": "info/genai.qmd", "text": "Generative AI"})
    if outcomes.MAP in generated:
        info_section["contents"].append({"href": outcomes.MAP, "text": "Outcome map"})
    info_section["contents"] += [_nav_item(p) for p in course.info_pages]
    contents.append(info_section)

    for week in course.weeks:
        items = [_nav_item(p) for p in week.lectures]
        if week.assignments_overview:
            items.append(_nav_item(week.assignments_overview))
        items += [_nav_item(p) for p in week.assignments]
        section = {"section": week.label, "contents": items}
        if week.overview:
            section["href"] = str(week.overview.rel)
        contents.append(section)

    def add_section(name, overview, pages, files=()):
        if not (overview or pages or files):
            return
        section = {"section": name, "contents": [_nav_item(p) for p in pages]}
        section["contents"] += [{"href": str(f), "text": f.stem.replace("_", " ")} for f in files]
        if overview:
            section["href"] = str(overview.rel)
        contents.append(section)

    if course.terms:
        contents.append({"section": "Key terms", "href": terms.GLOSSARY,
                         "contents": [{"href": terms.REVIEW, "text": "Review key terms"}]})
    add_section("Exams", course.exams_overview, course.exams)
    add_section("References", course.references_overview, course.references, course.reference_files)
    return contents


def quarto_config(course: Course, opts: Options) -> dict:
    general = course.general
    year = general.get("academic_year")
    footer_left = course.title + (f" · {year}" if year else "")
    website = {
        "title": course.title,
        "search": True,
        "page-navigation": True,
        "sidebar": {"style": "docked", "search": True, "collapse-level": 1, "contents": sidebar(course)},
        "page-footer": {"left": footer_left, "right": "Saxion University of Applied Sciences"},
    }
    if opts.site_url:
        website["site-url"] = opts.site_url

    formats = {
        "html": {
            "from": MARKDOWN_READER,
            "theme": ["cosmo", f"{ASSETS_DIR}/theme/saxion.scss"],
            "include-in-header": [f"{ASSETS_DIR}/theme/head.html"],
            # Behaviour of self-checks, predictions and comparisons (filters/practice.lua).
            "include-after-body": [f"{ASSETS_DIR}/theme/practice.html"],
            "toc": True,
            "toc-depth": 3,
            "code-copy": True,
            "link-external-newwindow": True,
            "format-links": False,
            "mermaid": {"theme": "neutral"},
        }
    }
    if opts.pdf:
        formats["typst"] = {
            "from": MARKDOWN_READER,
            "papersize": "a4",
            "mainfont": "Lato",
            # Lato comes with course-tools (assets/fonts): it need not be installed.
            "font-paths": [f"{ASSETS_DIR}/fonts"],
            "fontsize": "10.5pt",
            "margin": {"x": "2.2cm", "y": "2.5cm"},
            "include-in-header": [f"{ASSETS_DIR}/typst/header.typ"],
            "mermaid-format": "png",
            # Code annotations are rendered by filters/course.lua for Typst.
            "code-annotations": False,
        }

    resources_globs = ["assignments/**/*.zip", "slides/**/*.pdf", "references/**/*.pdf"]
    resources_globs += sorted(lb.src.relative_to(course.root).as_posix() for w in course.weeks for lb in w.logbooks)
    pages = sorted((str(p.rel) for p in course.pages()), key=natural_key)
    pages += [p for p in generated_pages(course) if p not in pages]

    if course.terms:
        # Definitions on first use, and the review deck (glossary/).
        formats["html"]["include-after-body"].append(f"{ASSETS_DIR}/theme/terms.html")
    course_site = {"title": course.title, "pdf": opts.pdf, "url": (opts.site_url or "").rstrip("/")}
    ce = compiler_explorer.settings(general.get("compiler_explorer"), "general.yaml")
    if ce:
        course_site["compiler-explorer"] = compiler_explorer.encode(ce)

    engines = {name: False for name in ("asymptote", "cetz", "d2", "dot", "mermaid", "tikz")}
    engines["plantuml"] = {"execpath": [_literal(a) for a in opts.plantuml]} if opts.plantuml else True
    filters = [
        # widgets.lua and superloop.lua before practice.lua: a challenge becomes an exercise in the PDF.
        f"{ASSETS_DIR}/filters/widgets.lua",
        f"{ASSETS_DIR}/filters/statemachine.lua",
        f"{ASSETS_DIR}/filters/superloop.lua",
        f"{ASSETS_DIR}/filters/practice.lua",
        f"{ASSETS_DIR}/filters/compiler-explorer.lua",
        f"{ASSETS_DIR}/filters/terms.lua",
        f"{ASSETS_DIR}/filters/course.lua",
        "diagram",
        f"{ASSETS_DIR}/filters/inline-mediabag.lua",
    ]

    if opts.standalone:
        return _standalone_config(course, formats["html"], course_site, filters, engines, pages)

    return {
        "project": {
            "type": "website",
            "output-dir": "_site",
            "render": pages,
            "resources": resources_globs,
        },
        "website": website,
        "lang": general.get("lang", "en"),
        "format": formats,
        "filters": filters,
        "diagram": {"engine": engines},
        "course-site": course_site,
    }


def _standalone_config(course: Course, html: dict, course_site: dict, filters: list, engines: dict,
                       pages: list[str]) -> dict:
    """`course standalone`: one page at a time, as a single HTML file to upload to Brightspace.

    A plain Quarto project (not a website: no sidebar, search or page
    navigation) whose pages embed everything they use. Maths is MathML and
    Mermaid diagrams are SVG, both made at build time: MathJax and Mermaid
    would otherwise load from a CDN or add 2.7 MB of script. The look is the
    website's with Brightspace's body text (theme/standalone.scss and .html).
    Key terms have no definitions on hover (theme/terms.html needs the
    glossary page), and course.lua turns links to other pages into
    placeholders. The pages are listed (`render`): without the list, Quarto
    leaves out the files that git ignores (all of them, in a course), and
    renders a page without the project's settings.
    """
    html = dict(html)
    html.update({
        "theme": html["theme"] + [f"{ASSETS_DIR}/theme/standalone.scss"],
        "include-in-header": html["include-in-header"] + [f"{ASSETS_DIR}/theme/standalone.html"],
        "include-after-body": [f for f in html["include-after-body"] if not f.endswith("/terms.html")],
        "embed-resources": True,
        "toc": False,
        "html-math-method": "mathml",
        "mermaid-format": "svg",
    })
    return {
        "project": {"type": "default", "output-dir": "_site", "render": pages},
        "lang": course.general.get("lang", "en"),
        "format": {"html": html},
        "filters": filters,
        "diagram": {"engine": engines},
        "course-site": {**course_site, "pdf": False, "standalone": True},
    }


# --------------------------------------------------------------------------
# Writing the stage
# --------------------------------------------------------------------------

def _differs(target: Path, content: bytes | Path) -> bool:
    if not target.is_file():
        return True
    if isinstance(content, Path):
        st, tst = content.stat(), target.stat()
        return tst.st_size != st.st_size or int(tst.st_mtime) != int(st.st_mtime)
    return target.read_bytes() != content


def sync(stage: Path, files: dict[str, bytes | Path], settle=None) -> list[str]:
    """Make ``stage`` contain exactly ``files`` (plus Quarto's own output).

    Pages (``.qmd``) are written after the other files, which filters read
    while a page renders. ``settle(rel)``, if given, is called after a page
    is written when more pages follow: ``course preview`` waits there until
    Quarto has rendered it (see ``cli.cmd_preview``).

    Returns the list of paths that were written or removed.
    """
    stage.mkdir(parents=True, exist_ok=True)
    changed = []
    manifest_path = stage / MANIFEST
    previous = set()
    if manifest_path.is_file():
        previous = set(json.loads(manifest_path.read_text()))

    # Remove stale files first: on a case-insensitive file system (macOS), a
    # file renamed only in case (Lecture1 -> lecture1) is the same file as its
    # new name, which would otherwise be deleted right after it is written.
    for rel in sorted(previous - set(files)):
        target = stage / rel
        if target.is_file():
            target.unlink()
            changed.append(rel)

    todo = [rel for rel, content in files.items() if _differs(stage / rel, content)]
    pages = [rel for rel in todo if rel.endswith(".qmd")]
    for rel in [rel for rel in todo if not rel.endswith(".qmd")] + pages:
        target, content = stage / rel, files[rel]
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, Path):
            shutil.copy2(content, target)
        else:
            target.write_bytes(content)
        changed.append(rel)
        if settle is not None and rel in pages and rel != pages[-1]:
            settle(rel)

    manifest_path.write_text(json.dumps(sorted(files)))
    return changed
