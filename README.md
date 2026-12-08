# course-tools

Shared tooling for Saxion ACS courses. Course content is written in Markdown
in a course repository; course-tools turns it into:

- a **website** on GitHub Pages, with a sidebar organised by week;
- **pages for Brightspace**: the same pages, embedded with a Brightspace web
  link. When a page is shown inside Brightspace (in an iframe), the sidebar,
  header and footer are hidden automatically;
- a **PDF of every page**, linked from a PDF button on the page.

Courses don't contain any build logic. They call the reusable workflow in this
repository, so fixes and improvements here reach all courses.

- [Requirements](requirements.md) and [`install.sh`](install.sh): local tools
- [Authoring guide](docs/authoring.md): how to write course content
- [Course information files](docs/course-info.md): `general.yaml`, `assessment.yaml` and `genAI.yaml`
- [Template course](https://github.com/SaxionACS/course_template): start a new course from it

## How it works

```
course repository ──► course stage ──► .build/ (Quarto project) ──► quarto render ──► dist/
  Markdown, YAML,      (Python)          pages as .qmd, generated                      website + PDFs
  slides PDFs,                           pages, starter zips,
  starter files                          _quarto.yml, theme, filters
```

1. `course` (Python, this repository) scans the course repository: weeks,
   lectures, assignments, slides, exams, references. Everything inside a
   `private` directory, hidden, or named in the course's `.courseignore` is
   skipped, and so is every folder at the root other than the course's own.
2. It generates a [Quarto](https://quarto.org) website project in `.build/`:
   - Markdown pages become `.qmd` files. A leading `# Title` becomes the page
     title, and ```` ```mermaid ```` / ```` ```plantuml ```` blocks become diagrams.
   - The course information, assessment and generative-AI policy pages are
     generated from `info/*.yaml`; the glossary and the review page from the
     key terms of all pages; the outcome map from the learning outcomes that
     pages name in their front matter.
   - Starter files are zipped.
   - Widgets (```` ```widget ```` blocks), state machines
     (```` ```statemachine ```` blocks) and superloop blocks
     (```` ```superloop ```` blocks) are checked, and their PDF form is
     drawn, by their own scripts, run in Quarto's Deno. A superloop block's C
     program runs there with its script, in the block's own sandboxed
     interpreter.
   - The sidebar is generated, organised by week.
3. Quarto renders every page to HTML and, with Typst, to PDF. The Lua filters
   in `src/course_tools/assets/filters` add the PDF button, the slides box
   and the starter-files box, turn self-checks, predictions and comparisons
   into interactive blocks, add Compiler Explorer links, widgets, state
   machines and superloop blocks, and make links absolute in PDFs.

   After the first build, `course build` renders only what changed
   (`incremental.py`): the pages whose staged file changed, in one Quarto
   run, or nothing at all. When any other staged file changed (a style, an
   image, `_quarto.yml`, the data of the widgets), a file was removed, or
   course-tools, Quarto or the output formats changed, it renders everything,
   as it does after `course preview` (which renders into the same `.build/`)
   and after a render that failed or was stopped. The warnings of pages that
   were not rendered again are repeated. `course clean` starts from scratch.
4. The result in `dist/` is a static website, which the workflow publishes to
   GitHub Pages.

## Local use

Install the tools once, on Ubuntu 24.04 (also in WSL) or on macOS with
[Homebrew](https://brew.sh) (see [requirements](requirements.md)):

```bash
curl -LsSf https://raw.githubusercontent.com/SaxionACS/course-tools/v2/install.sh | bash
```

On Windows, use WSL (faster), or PowerShell:

```powershell
irm https://raw.githubusercontent.com/SaxionACS/course-tools/v2/install.ps1 | iex
```

This installs [uv](https://docs.astral.sh/uv/), which installs Python and the
`course` command, and `course setup` downloads the pinned Quarto, PlantUML and
Chrome Headless Shell into a folder of your own (`course doctor` shows it).
Only Graphviz (and git) come from apt or Homebrew; on Windows, `course setup`
downloads Graphviz too.

Then, in a course repository:

```bash
course preview         # live preview on http://localhost:4200 (HTML only)
course preview --pdf   # the same, with the PDFs (slower)
course build           # website + PDFs in dist/ (later builds: only what changed)
course standalone      # one page as a single HTML file for Brightspace, in standalone/ (a menu)
course doctor          # check the installed tools
course setup           # download the tools again after an update of course-tools
course template list   # texts a course can replace, e.g. genAI/not-allowed.md
course template copy genAI/not-allowed.md   # into the course's templates/, to change it
course clean           # remove .build/, dist/ and .build-standalone/
```

## One-time setup on GitHub

These steps need an organisation owner, or someone with admin rights on the
repositories.

1. **Create this repository** as `SaxionACS/course-tools` and push it.
   - Make it **public** (recommended: it contains no course content). Then
     every course repository can use the workflow, and authors can install
     the tools without credentials.
   - If it has to be private: go to *Settings → Actions → General → Access*
     and choose "Accessible from repositories in the SaxionACS
     organization". Authors then install with `./install.sh --local` from a
     clone.
2. **Tag a release.** Courses refer to the major version tag, now `v2`:

   ```bash
   git tag v2.0.0 && git tag -f v2 && git push origin v2.0.0 && git push -f origin v2
   ```

   For a compatible fix, tag `v2.0.1` and move `v2` to it; for a compatible
   new feature, `v2.1.0`. Add the release to [CHANGELOG.md](CHANGELOG.md)
   first. All courses pick up the change on their next build.
   For an incompatible change, release `v3`; courses switch by changing `@v2`
   (and `tools-ref`) in their workflow. `v1` (1.18.0) is frozen. Keep `version` in `pyproject.toml` and
   `__version__` in `src/course_tools/__init__.py` equal to the tag (without
   the `v`), so that `course --version` shows which release a build used.
3. **Create the template repository** from `course_template` and mark it as a
   template (*Settings → General → Template repository*).

### For every new course

1. On GitHub, click *Use this template* on the template repository and create
   the course repository (private or public).
2. In the new repository, go to *Settings → Pages → Build and deployment →
   Source* and choose **GitHub Actions**.
3. Edit `info/general.yaml`, `README.md` and the content, then push to
   `main`. The *Publish* workflow builds the course and publishes it at
   `https://saxionacs.github.io/<repository>/`.

> **Visibility:** a GitHub Pages site is public, even when the repository is
> private. Only `private` directories, what `.courseignore` names and the
> folders at the root other than the course's own (`staff/`, `code/`, ...) stay
> out of the site ([What is published](docs/authoring.md#what-is-published)).
> They are still in the repository, so keep the repository private if it
> contains solutions or exams.

### Linking pages in Brightspace

In Brightspace, add a **link** (web link) topic with the URL of the page, and
make sure it is *not* set to open as an external resource or in a new window.
Brightspace then shows the page embedded, without the website sidebar. (The
exact menu names differ between the classic Content tool and Lessons.)

To check how a page looks when embedded, add `?embed=1` to its URL.

## Versions

The Quarto, PlantUML and Chrome Headless Shell versions are pinned in one
place, [`src/course_tools/tools.py`](src/course_tools/tools.py), with the
SHA-256 of every download. `course setup` installs them, locally and in CI, so
local builds and CI builds are the same. To upgrade, change the version and
its hashes, run the check, and release a new tag. Java comes from the
[jdk4py](https://pypi.org/project/jdk4py/) package, the Lato font of the PDFs
from `src/course_tools/assets/fonts`.

## Developing course-tools

- **Check a change** with `python3 scripts/check.py`. It builds the test
  course in [`tests/course`](tests/course) and checks the website and the
  PDFs. A new feature gets used in the test course and checked there.
- **Work on a branch.** The *Check* workflow runs the same check on every push
  to every branch, without publishing anything. Merge into `main` only when
  it has passed.
- **Record changes** in [CHANGELOG.md](CHANGELOG.md), with platform notes for
  Ubuntu, macOS and Windows.
- [CLAUDE.md](CLAUDE.md) has the rules for AI agents working on this
  repository, including how macOS is kept up to date.
