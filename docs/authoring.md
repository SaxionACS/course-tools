# Authoring guide

Course content is plain Markdown, so it also reads well on GitHub. This
guide describes the repository layout and the Markdown features you can use.

## Repository layout

```
README.md                         home page of the website
info/
  general.yaml                    course information  (see course-info.md)
  assessment.yaml                 assessment components and their matrices
  genAI.yaml                      generative-AI policy for the assignments
  *.md                            extra pages under "Course information"
lessons/
  week_01/
    README.md                     week overview (title = week name)
    lecture1.md                   lectures, in file-name order
    lecture2.md
    images/                       images, data, ... (any name)
assignments/
  week_01/
    README.md                     optional: introduction to the week's assignments
    assignment1.md                a single-page assignment
    es_w1_session1.md             a logbook, named in an assignment's front matter
    assignment2/                  an assignment with files
      index.md                    the assignment (README.md also works)
      starter/                    zipped as week_01-assignment2.zip and linked
slides/
  week_01/
    lecture1.pptx                 the PowerPoint source (not published)
    lecture1.pdf                  exported PDF, shown on lessons/week_01/lecture1.md
exams/
  README.md                       optional introduction
  example_exam.md
references/
  README.md                       optional introduction
  *.md, *.pdf
.courseignore                     optional: what in the folders above is not published
staff/, code/, ...                any other folder is yours: never published
```

- **Weeks** are directories named `week_01`, `week_02`, … `week_10`, … (an
  underscore and at least two digits, so they sort correctly) in `lessons/`,
  `assignments/` and `slides/`. A week appears in the sidebar as soon as one
  of them exists. Add or remove weeks freely. Directories with other names,
  such as `week1`, are ignored, with a warning.
- **Week names** come from the title of `lessons/week_NN/README.md`: the title
  "Stacks and queues" in `lessons/week_02/README.md` gives
  "Week 2: Stacks and queues" in the sidebar.
- **Order:** pages are ordered by file name (`lecture2` before `lecture10`).
  To override this, add `order: 1` (2, 3, …) to the front matter.
- **Not published:** `private` directories, wherever they are (solutions, exam
  answers, hidden tests), files and directories whose names start with `.`,
  what `.courseignore` names, and every folder at the root other than those
  above. See [What is published](#what-is-published).

## What is published

The website is made from the folders above only: `info/`, `lessons/`,
`assignments/`, `slides/` (only the PDFs in `slides/week_NN/`), `exams/`,
`references/`, `assets/` and `images/`, with `README.md` and the pictures and
PDFs at the root of the repository. Of the files in these folders that are not
pages, those that a page links to or shows are published.

Never published:

- **Other folders at the root**, such as `staff/` (instructions for teachers),
  `code/` (software that scripts hand out), `scripts/` or `templates/`, and
  the other files at the root, such as `AUTHORING.md`. Use them freely; `course
  preview` does not even watch them.
- **`private` directories**, wherever they are: solutions, exam answers,
  hidden tests.
- **Files and directories whose names start with `.`**.
- **What `.courseignore` names** (below).

The same goes for the starter-file zips, except that files whose names start
with `.` are zipped (a starter project's `.gitignore` or `.clang-format`; not
`.git`, `.vscode`, `.idea` or `.DS_Store`). All of this is still in the git
repository, so keep the repository private if that matters.

### .courseignore

To keep more off the website, put a file named `.courseignore` at the root of
the repository, with patterns as in a `.gitignore`:

```gitignore
# Notes for teachers, in any week
staff/
# One folder, from the root of the repository
/lessons/week_03/demo/
# Spreadsheets, except one
*.xlsx
!rubric.xlsx
```

- A line without a `/`, or with one only at the end, matches a name at any
  depth: `staff/` is every folder named `staff`, `*.xlsx` every spreadsheet.
- A line with a `/` at the start or in the middle is a path from the root of
  the repository: `/lessons/week_03/demo/`, `assignments/*/tests/`.
- A `/` at the end matches folders only. `*` and `?` match within one name,
  `[abc]` and `[a-z]` one character, and `**` any number of folders:
  `assignments/**/hidden_*.c`.
- `!` publishes again what an earlier line took away; the last line that
  matches counts. As in git, it cannot bring back anything in a folder that is
  not published. Nor can it bring back a `private` directory or a name that
  starts with `.`.
- `#` starts a comment. Write `\#` and `\!` for names that start with them.
- Patterns are case-sensitive, as in git: `Staff/` is not `staff/`.

What `.courseignore` names is left out like a `private` directory: not on the
website, not in the search index, not in starter-file zips. Only the
`.courseignore` at the root is read; the build warns about one anywhere else.

### Links to what is not published

A link or a picture on a page that leads to a file that is not published would
lead nowhere on the website. The build warns about it, with the reason:

```
warning: lessons/week_01/lecture2.md: links to staff/notes.md, which is not published (.courseignore, line 2: staff/)
warning: lessons/week_01/lecture2.md: links to ../../code/main.c, which is not published (code/ is not one of the folders that the website is made from)
```

A picture that is not published also stops the build of the PDFs: Typst cannot
find it (`error: file not found`). The warning above comes first and says why.

## Page titles

The title of a page is, in order of preference:

1. `title:` in YAML front matter;
2. the first line of the file, if it is a level-1 heading (`# Title`);
3. the file name (`lecture1.md` → "Lecture 1").

Option 2 is recommended: it reads well on GitHub. Start sections with `##`.

## Learning outcomes of a page

Name the learning outcomes that a page works towards in its front matter,
with the ids from `info/general.yaml`:

```yaml
---
outcomes: [LO1, LO3]
---
```

The page then shows these outcomes at the top, under the title: by their
`title` (see [course-info.md](course-info.md#learning-outcomes)), or by their
id if they have none. Pointing at an outcome shows the whole outcome; clicking
it opens the outcome map. Next to them is an estimate of the reading time
(about 200 words and 20 lines of code a minute). In the PDF, the outcomes are
one line under the title.

As soon as one page names outcomes, the course gets an **outcome map**
(*Course information* in the sidebar). It shows, for every learning outcome,
the weeks and pages that work towards it and the assessment components that
assess it (from the matrices in `info/assessment.yaml`). The build warns
about an outcome that no page covers, and about ids that are not in
`general.yaml`. Any page can name outcomes: lessons, assignments, exams,
week overviews.

## Slides

Export the PowerPoint slides to PDF (*File → Export → PDF*) and commit the PDF
next to the `.pptx` in `slides/week_NN/`, with the same name as the lecture. The
lecture page `lessons/week_NN/lecture1.md` then shows a "Slides" box linking to
`slides/week_NN/lecture1.pdf`. Without a PDF, the box says "No presentation
yet". The `.pptx` files are not published.

In the front matter of a lecture:

```yaml
slides: intro-and-overview   # use slides/week_NN/intro-and-overview.pdf instead
slides: false                # no slides box on this page
```

## Assignments with starter files

Put the assignment in its own directory with an `index.md` and a `starter/`
directory. The starter directory is zipped (as `week_NN-<name>.zip`) and a
download box is added to the top of the assignment. Anything in a `private`
directory, like a reference solution, or named in `.courseignore`, stays out of
the zip and the website (see [What is published](#what-is-published)).

## Generative AI in assignments

The course's GenAI policy is set in `info/genAI.yaml` (see
[course-info.md](course-info.md#infogenaiyaml)). Every assignment page shows
at the top what is allowed in it: GenAI *allowed, with citation*, *as a tutor
only* (to explain things; nothing generated is handed in) or *not allowed*.
Where the policy permits, an assignment deviates from the course default in
its front matter:

```yaml
---
genai: allowed               # or: tutor, not-allowed
---
```

Add a `note` to explain the exception:

```yaml
---
genai:
  use: allowed
  note: Use it for the tests only; write `is_balanced` yourself.
---
```

## Logbooks

A logbook is a Markdown file that students download, fill in (code,
answers, names) and hand in, for example as a PDF. Name it in the front
matter of its assignment, with a path relative to the assignment:

```yaml
---
logbook: es_w1_session1.md         # several: [session1.md, session2.md]
---
```

The assignment page then gets a *Logbook* box with a link to **download** the
file, published unchanged, and a link to a **preview** on the website. The
preview page links back to the assignment and has no PDF. A file named as a
logbook is not an assignment of its own, so it does not appear in the
sidebar.

## Links

Link to other pages by their Markdown file, with a relative path, as on
GitHub:

```markdown
See [lecture 2](lecture2.md) and the [first assignment](../../assignments/week_01/assignment1.md).
The [course information](info/general.yaml), [assessment](info/assessment.yaml)
and [GenAI policy](info/genAI.yaml).
```

On the website these become links to the pages. In PDFs they become links to
the published website.

Links to PDF files (slides, references, the PDF version of a page, or any PDF
you link to) open in a new tab, in the browser's PDF viewer, also when the page
is embedded in Brightspace. Links to `info/general.yaml`, `info/assessment.yaml`
and `info/genAI.yaml` lead to the generated pages.

## Markdown features

The Markdown is [Pandoc Markdown](https://quarto.org/docs/authoring/markdown-basics.html)
as used by Quarto: everything from GitHub Markdown, plus the features below.
See `lessons/week_01/lecture1.md` in the template course for examples of all of
them.

### Math

```markdown
Inline $O(n \log n)$ and display math:

$$
\sum_{i=1}^{n} i = \frac{n(n+1)}{2}
$$
```

### Callouts

```markdown
::: {.callout-tip}
## Optional title
Text of the tip.
:::
```

The types are `callout-note`, `callout-tip`, `callout-warning`,
`callout-important` and `callout-caution`.

With `collapse="true"` a callout starts closed, and a click on its title
opens it (`collapse="false"`: it starts open and can be closed). Such a
callout can have a `teaser`: a line shown under the title while the callout
is closed, to say what is inside. It is Markdown.

```markdown
::: {.callout-note collapse="true" teaser="Why the compiler may *remove* this loop."}
## For the curious
Text for who wants to know more.
:::
```

In the PDF, callouts are always open and have no teaser.

### Tabs

```markdown
::: {.panel-tabset}
### Python
...
### C
...
:::
```

In the PDF, tabs are shown one after the other.

### Code

Fenced code blocks with a language get syntax highlighting and, on the
website, a copy button. Code is only displayed, never run: even
```` ```{python} ```` is shown as a normal code block.

### Code annotations

Explain lines of code with a numbered comment marker at the end of the line
and a numbered list *directly* after the code block
([Quarto code annotations](https://quarto.org/docs/authoring/code-annotation.html)):

````markdown
```c
int best = values[0];                  // <1>
for (size_t i = 1; i < n; i++) {       // <2>
```
1. Start with the first value as the best so far.
2. Compare every other value with it.
````

Use the comment syntax of the language: `// <1>` in C, C++, Java, JavaScript,
`# <1>` in Python, Bash, YAML, and so on. (Quarto itself only accepts
`/* <1> */` in C; course-tools converts `// <1>` for you.) On the website the
markers become numbers right after the code, aligned in one column; in the PDF
they become circled numbers (`// ①`). Both match the list below the code.

### Diagrams

Mermaid and PlantUML are written in fenced blocks. GitHub shows Mermaid
diagrams in its preview too:

````markdown
```mermaid
flowchart LR
  A --> B
```

```plantuml
@startuml
Alice -> Bob: hello
@enduml
```
````

Diagrams are **centred** on the website and in the PDF. To align one on the
left (or right) instead, start it with a `fig-align` comment line. The comment
marker is `%%` in Mermaid and `'` in PlantUML, so GitHub and the diagram tools
ignore the line:

````markdown
```mermaid
%%| fig-align: left
flowchart LR
  A --> B
```

```plantuml
@startuml
'| fig-align: left
Alice -> Bob: hello
@enduml
```
````

### Images

```markdown
![Caption](images/figure.svg){width=60%}
```

Use paths relative to the page. SVG gives the sharpest result on screen and in
PDFs.

## Self-checks

A self-check is a short question in a lesson that students answer on the
page, as often as they like. Nothing is graded or stored: the checks are for
practice. Use Brightspace quizzes for graded tests.

On the website, students click *Check*. After a wrong attempt, *Show answer*
appears. In the PDF, the question is printed without the answer; the answers,
feedback and explanations are in an *Answers* section at the end of the
page.

### Multiple choice

Write the options as a task list and mark the right ones with `[x]`. Feedback
for an option goes in an indented paragraph under it; students see it after
choosing that option.

```markdown
::: {.check}
Which statements about `volatile` are true?

- [x] Every read of the variable really reads memory.

  Right: the compiler may not keep the value in a register.

- [ ] Accesses to the variable become atomic.

  No. On an 8-bit AVR, reading a 16-bit variable takes two instructions,
  and an interrupt can come in between.

::: {.explanation}
`volatile` is about what the compiler does; atomicity is about the hardware.
:::
:::
```

- One right option gives radio buttons (choose one); more right options give
  checkboxes and the text "Select all that apply". To get checkboxes with one
  right option, so that the question does not give that away, write
  `::: {.check type="multiple"}`.
- The optional `::: {.explanation}` is shown when the answer is right, or
  after *Show answer*. It works for fill-in questions too.

### Fill in the blanks

Put the answer in square brackets with `{.blank}` after it. A check can have
several blanks.

```markdown
::: {.check}
`0x2A` is [42]{.blank} in decimal and [101010]{.blank type=bin} in binary.
:::

::: {.check}
A 10 kHz PWM signal has a period of [0.1]{.blank type=float precision=0.001 unit=ms}.
:::

::: {.check}
The keyword is [`volatile`]{.blank case=sensitive}; an interrupt handler is
also called an [ISR]{.blank accept="interrupt service routine|interrupt handler"}.
:::
```

`type` sets what the student must enter:

| `type` | Answer | Accepted input |
|:--|:--|:--|
| `int` | a whole number | `42`, `-7`, `1 000` |
| `hex` | a hexadecimal number | `2A`, `0x2a`, `2Ah` |
| `bin` | a binary number | `101010`, `0b10_1010` |
| `float` | a number | `0.1`, `0,1`, `1e-1` |
| `text` | text | see `case`, `spaces` and `accept` |

Without `type`, the type follows from the answer: `42` is `int`, `0x2A`
`hex`, `0b1010` `bin`, `3.3` `float`, anything else `text`. Set the type for
a hexadecimal answer without `0x`, and for a decimal number with a tolerance.
Numbers are compared by value, so `0X2A` is right for `0x2A`. A student who
types a hexadecimal number into an `int` blank is told what to enter.

More options for a blank:

- `precision` (`float`): the tolerance, as an amount (`precision=0.001`) or a
  percentage of the answer (`precision=1%`). Without it, the number must be
  exact.
- `case` (`text`): `ignore` (default) or `sensitive`.
- `spaces` (`text`): `normalize` (default: extra spaces don't matter) or
  `ignore` (no spaces matter, useful for code such as `PORTB |= (1 << 5);`).
- `accept` (`text`): other right answers, separated by `|`.
- `unit`: shown after the blank, for example `unit=ms`.
- `width`: the width of the blank in characters.

An answer written as code (`` [`volatile`]{.blank} ``) gets a blank in a code
font.

## Predict

Students predict what code does before they see the answer: the *Reveal*
button only works after they wrote a prediction. Afterwards they mark whether
their prediction was right.

````markdown
::: {.predict}
What does this program print?

```{c ce=run}
#include <stdio.h>
#include <stdint.h>

int main(void) {
    uint8_t x = 200;
    x += 100;
    printf("%u\n", x);
}
```

::: {.answer}
`44`: a `uint8_t` wraps around at 256.
:::
:::
````

Compiler Explorer links (see below) inside a prediction appear only after the
answer is revealed, so that students can run the code to check their
prediction, but not before they made one. In the PDF, the answer is in the
*Answers* section.

## Compare

Two code blocks side by side, each with a label. The lines that differ are
marked. Add `.wrong-right` to show the first label in red and the second in
green.

````markdown
::: {.compare .wrong-right labels="Without volatile|With volatile"}
```c
uint8_t tick;
```

```c
volatile uint8_t tick;
```
:::
````

Text before the first code block appears above the comparison. On a phone,
and in the PDF, the blocks are shown one below the other.

## Compiler Explorer

A link under a code block opens the code in
[Compiler Explorer](https://godbolt.org), compiled with the course's compiler.
Add `ce` to the code block:

````markdown
```{c ce=asm}
int square(int x) {
    return x * x;
}
```
````

| `ce` | Compiler Explorer shows |
|:--|:--|
| `asm` | the assembly |
| `run` | the assembly and the output of the program (`asm run` means the same) |
| `exe` | only the output of the program |

The compiler, its options and the target (a label shown next to the link) are
set for the course in `info/general.yaml` (see
[course-info.md](course-info.md#compiler-explorer)). A page can change them
in its front matter, with the same keys:

```yaml
---
compiler_explorer:
  target: x86-64
  compiler: cg152
  options: -O0
---
```

A code block can change them with attributes:

````markdown
```{c ce=asm ce-compiler=cavrg1520 ce-options="-Os -mmcu=atmega328p" ce-target="ATmega328P"}
````

For `ce=exe`, `ce-stdin` gives the program input (`\n` for a new line) and
`ce-args` its arguments: `` ```{c ce=exe ce-stdin="3\n4"} ``.

Notes:

- Compiler Explorer can only **run** programs for x86-64 (a PC), not for
  ARM, AVR or RISC-V. For `run` and `exe`, the `run` settings are used (see
  course-info.md), so the assembly can be for the microcontroller while the
  program runs on a PC.
- The code of the block is the whole program Compiler Explorer gets, so add
  the `#include`s it needs. Code annotation markers (`// <1>`) are left out.
- The link contains the code itself: it needs no account and does not expire.
  Opening it sends the code to godbolt.org.
- Compiler ids: open the compiler list in Compiler Explorer, or see
  <https://godbolt.org/api/compilers/c> (C) and
  <https://godbolt.org/api/compilers/c++> (C++).

## Key terms

List the key terms of a page in a `::: {.terms}` block, as a definition list:
the term on one line, the definition on the next, starting with `: `.

```markdown
::: {.terms}
superloop
: An endless loop in `main` that reads inputs and updates outputs, over and
  over.

`volatile`
: A qualifier that tells the compiler that a variable can change outside the
  normal program flow.

[ISR]{aliases="interrupt service routine|interrupt handler"}
: A function that the hardware calls when an interrupt occurs.

    A second paragraph is indented by four spaces.
:::
```

From these blocks, the website gets:

- **A *Key terms* box** on the page itself, where you put the block (usually
  near the top).
- **Definitions on first use**, on every page: the first time a key term is
  used on a page, it is underlined; pointing at it (or tapping it) shows its
  definition, with links to the page that introduces it and to the glossary.
  Plurals (*ISRs*) and the other names in `aliases` count too, and so does
  inline code that is exactly the term (`` `volatile` ``). Headings, links,
  code blocks, self-checks and predictions are skipped: there, a definition
  could give the answer away.
- **The glossary** (*Key terms* in the sidebar): all terms from A to Z, each
  linking to where it is introduced. It is also a PDF.
- **Review key terms**: flash cards with spaced repetition. A card that a
  student knows comes back after 1, 3, 7, 16 and 35 days; one they don't
  know comes back the same day. Students choose the weeks to review (terms
  from pages outside the weeks are under *Other*) and whether they are asked
  for the definition or the term. Progress is saved in their browser only.

Notes:

- Define each term once, where it is introduced. If a term is defined twice,
  the build warns and the glossary uses the first definition (in course
  order: course information, weeks, exams, references).
- Links in a definition can be relative to the page, as everywhere: they
  work in the glossary too.
- Without key terms, the course has no glossary and no review page.
- In the PDF of a page, the key terms are a box; there are no tooltips.

## Widgets

Widgets are small interactive tools for bits and bytes: number
representations, binary arithmetic, shifts, registers, data on a wire with
timing diagrams, and PWM. Students change values and see what happens. With a
`goal`, a widget is a challenge that checks the student's answer.

Every widget is a code block with the language `widget` and YAML inside. On
GitHub it reads as plain YAML.

````markdown
```widget
type: number
width: 8
value: 0b11010010
explain: true
```
````

On the website, the block becomes the widget, labelled *Try it* (or
*Challenge*, with a goal). In the PDF it becomes a picture; see
[Widgets in the PDF](#widgets-in-the-pdf).

**Widget gallery.** The course template has a page with every widget in its
different configurations:
[`references/widgets.md`](https://github.com/SaxionACS/course_template/blob/main/references/widgets.md).
Its widgets have `editable: true`, so you can change their YAML on the page
and see what every setting does. It is a [draft](#draft-pages): run
`course preview` in the template and open *References → Widget gallery*.

### Settings of every widget

| Setting | Meaning |
|:--|:--|
| `type` | `number`, `arithmetic`, `shift`, `register`, `frame`, `packet` or `pwm` (required) |
| `view` | a different form of the same type, for `number` and `register` |
| `title` | a title above the widget |
| `task` | what the student should do, shown in a box (plain text) |
| `controls` | what the student may change, for example `[bits, hex]`; per type below |
| `hide` | readouts to hide (numbers), for example `[unsigned, signed]` in a challenge |
| `goal` | makes the widget a challenge; per type below |
| `editable` | `true`: in `course preview`, the YAML under the widget, to change and apply. Never on the published site, so a challenge's goal stays hidden |

Settings that several types share:

- `width`: the number of bits, 1 to 64.
- `widths`: the widths the student can choose from with the `width` control,
  for example `[8, 16, 32]`; `width` must be one of them. Only for `number`
  and `arithmetic`; without `widths`, they offer the choice given below.
- `signed: false` (unsigned only), `true` (signed only) or `both` (the
  default): which readings of a value the widget shows: weights, readouts,
  flags and explanations.
- `convention: arm` (the default) or `intel`: the flag names (C, V, N, Z or
  CF, OF, SF, ZF), the meaning of the carry after a subtraction (ARM: C = 0
  is a borrow; Intel: CF = 1 is a borrow), and the instructions shown for
  shifts.
- Numbers can be written as `42`, `-7`, `0x2A`, `0b101010` or `'A'`; 64-bit
  values such as `0xDEADBEEFCAFEF00D` are kept exactly.

### Numbers

`type: number` shows one value in many forms: bits, binary, hexadecimal,
unsigned and signed decimal. Students click bits or type in any box. At 8,
16, 32 and 64 bits, the decimal readings name their C type from `stdint.h`
(`uint8_t`, `int8_t`, …), on the website and in the PDF.

| Setting | Meaning |
|:--|:--|
| `view` | `converter` (the default) or `wheel`: counting round a 2- to 5-bit wheel, where unsigned and signed numbers wrap |
| `width`, `widths`, `value`, `signed` | see above; default 8 bits, value 0 |
| `explain` | `true`: rows of bit weights (one for unsigned, one for signed: the top bit counts as −128), and the sums |
| `controls` | `bits`, `bin`, `hex`, `unsigned`, `signed`, `width` (a choice of 4, 8, 16, 32 and 64 bits, or `widths`); default: all but `width` |
| `show` | `[char]` adds the ASCII character |
| `goal` | `{signed: -46}`, `{unsigned: 210}` or `{value: 0xD2}`: the bits the student must set |

````markdown
```widget
type: number
task: Set the bits so that, read as a signed 8-bit number, the value is −46.
controls: [bits]
hide: [unsigned, signed]
goal:
  signed: -46
```
````

### Arithmetic

`type: arithmetic` adds (`op: add`) or subtracts (`op: sub`) column by
column, with the carries, the result read as unsigned and signed numbers, and
the flags. A subtraction is shown as A + ~B + 1, the way the hardware does it.

| Setting | Meaning |
|:--|:--|
| `op` | `add` (the default) or `sub` |
| `a`, `b` | the operands; default 0 |
| `width`, `widths`, `signed`, `convention` | see above |
| `step` | `true`: the student adds one column at a time |
| `controls` | `a`, `b`, `width` (4, 8 or 16 bits, or `widths`); default `[a, b]` |
| `goal` | `{flags: {V: 1, C: 0}}` (ARM or Intel names) and/or `{result: 44}` |

````markdown
```widget
type: arithmetic
task: Find two 8-bit numbers whose sum overflows as signed numbers (V = 1), but not as unsigned numbers (C = 0).
goal:
  flags: {V: 1, C: 0}
```
````

### Shifts

`type: shift` shifts or rotates a value one bit at a time, and the bits move
across the screen: the bit that leaves drops into a box (C, the carry, with
`carry: true`); the bit that comes in is a 0, a copy of the sign bit, or the
old carry. Under every operation is its instruction (ARM, or Intel with
`convention: intel`).

| Setting | Meaning |
|:--|:--|
| `value`, `width`, `signed`, `convention` | see above |
| `op` | the operation selected at the start (default `shl`) |
| `ops` | the operations to choose from: `shl` (<<), `shr` (>> logical), `sar` (>> arithmetic), `rol`, `ror` (rotate), `rcl`, `rcr` (rotate through the carry); default `[shl, shr, sar, rol, ror]` |
| `amount` | the number of bits for *Shift n bits* (default 1) |
| `carry` | `true`: show the carry flag for all operations, not only `rcl` and `rcr` |

ARM has no rotate-left instructions; `rcr` is ARM's `rrx`.

### Registers

`type: register` describes a register as in a datasheet. Nothing is tied to a
processor: the name, the width and the fields come from the YAML.

| Setting | Meaning |
|:--|:--|
| `name` | the register's name in C, for example `TIMCTRL` |
| `width` | 1 to 64 bits (default 8) |
| `fields` | a list of fields, see below; bits without a field are reserved |
| `reset`, `value` | the value after reset, and the value at the start (default: the reset value) |
| `view` | `map` (the default): set fields by bits or by meaning, with the C; `ops`: try `\|=`, `&= ~`, `^=` and `=` with a mask; `code`: the student writes C |
| `starter` | `code` view: the code in the editor at the start |
| `goal` | `map`: `{fields: {MODE: 2}}` and/or `{value: 0xC3}`. `code`: `fields`, `set_bits`, `clear_bits` and `toggle_bits` |

A field has `bits` (one bit, `7`, or a range, `6..5`), a `name`, and
optionally `access` (`rw`, the default; `r` for read-only; `w`), `values`
(names for values, which the map offers as a list) and `doc`.

````markdown
```widget
type: register
view: code
name: TIMCTRL
fields:
  - {bits: 7, name: EN, doc: Enable the timer}
  - {bits: 6..5, name: MODE, values: {0: stopped, 1: one-shot, 2: periodic}}
  - {bits: 4, name: IRQ, access: r}
  - {bits: 2..0, name: DIV}
task: Write C that sets MODE to periodic (2) without changing any other bit.
goal:
  fields: {MODE: 2}
```
````

The `code` view runs the student's C (assignments with `=`, `|=`, `&=`, `^=`,
shifts and masks) on 20 starting values, so code that only works by accident
is caught, and shows the bits that end up wrong. CMSIS-style names such as
`TIMCTRL_MODE_Pos` and `TIMCTRL_MODE_Msk` may be used.

### Frames

`type: frame` draws bytes on a wire as a timing diagram, with every signal
line. Pointing at a bit shows what it is. A short diagram is zoomed in to
fill the width of the widget; students can zoom with − and +.

| Setting | Meaning |
|:--|:--|
| `protocol` | `uart` (the default), `spi` or `i2c` |
| UART | `data` (`'Hi\r\n'`, `[0x48, 0x69]` or `"0x48 0x69"`), `baud`, `data_bits` (5 to 9), `parity` (`none`, `even`, `odd`), `stop_bits` (1 or 2), `bit_order` (`lsb`, the default, or `msb`), `gap` (below) |
| SPI | `mosi` and `miso` (bytes), `mode` (0 to 3), `bit_order` (`msb`, the default, or `lsb`), `word_bits` (default 8), `ring: true` (below) |
| I²C | `address` (7 bits), `transfers`: a list of `{write: [...]}` and `{read: [...]}`, joined by repeated starts |
| `bit_values` | `true`: a 0 or 1 under the label of every bit (start, data, parity and stop bits; MOSI and MISO; I²C address, R/W, data and ACK bits). Default `false` |
| `controls` | `data`, `mosi`, `miso`, `parity`, `stop_bits`, `data_bits`, `bit_order`, `baud`, `mode`, `address`, `bit_values` |
| `goal` | `decode`: the values are hidden and the student types what was sent |

Text data can contain C escapes: `\0`, `\n`, `\r`, `\t`, `\"`, `\\`, `\x41`
(two hexadecimal digits), `\101` (octal), `\u0041`, and also `\a \b \f \v \e \' \?`.
Write them in single quotes (`data: 'AT\r\n'`) or without quotes; in double
quotes, YAML reads them itself, which works too, except for octal, `\?` and `\'`.
Students can type escapes in the data box, which shows control characters
the same way, and the frames name them: `'\n' 0x0A`.

UART frames follow each other without a pause: the next start bit comes
right after the stop bit, as when the transmitter always has the next byte
ready. `gap: 3` lets the line idle (high) for 3 bit times between frames
(0 to 20; default 0), for example to show that a receiver waits for the
falling edge of the next start bit.

With `ring: true`, an SPI frame also shows the two shift registers, the
controller's and the target's, as one ring: the student clocks it bit by bit,
the waveform marks the bit, and after 8 clocks the two bytes have swapped.

### Packets

`type: packet` packs fields of any size into bytes and shows them in memory
and on the wire, optionally sent with UART or SPI.

| Setting | Meaning |
|:--|:--|
| `fields` | a list of `{name, bits, value}`, with `signed: true` for a signed field; 1 to 64 bits |
| `byte_order` | `big` (the default) or `little`: for fields of whole bytes |
| `bit_order` | `msb` (the default) or `lsb`: which bit of a byte goes first on the wire |
| `pack` | `msb` (the default): fields smaller than a byte from bit 7 down; `lsb`: from bit 0 up, like C bit-fields on little-endian processors such as ARM |
| `send` | `none` (the default), `uart` or `spi` |
| `mode` | the SPI mode, 0 to 3 |
| `controls` | `byte_order`, `bit_order`, `pack`, `send`, `mode`; default `[byte_order, bit_order]` |

### PWM

`type: pwm` shows one slice of the RP2040's PWM: a counter that counts 0 … wrap
and starts again, the levels of channels A and B, and the outputs, which are
high while the counter is less than their level.

````markdown
```widget
type: pwm
title: One slice, two channels
wrap: 3
levels: {A: 1, B: 3}
controls: [wrap, levels]
show: [counter, outputs, numbers, code, led]
```
````

The picture has the settings (the counter, wrap and the levels) above the
result (the outputs), and a label for every line. It runs in slow motion: a
badge says by how much (*SLOW MOTION · 50 000 000 × slower than real time*), a
playhead moves over the picture, and a line under it compares the counter with
the levels. Students pause it, step with *Next tick* (or *Next change*, for a
wrap above 31) and choose a speed. They change a level with its slider or by
dragging it in the picture.

With `led` in `show`, each channel has two LEDs. The one *in slow motion* blinks
with the picture. The one *at real speed* shows what an eye sees: a steady light,
as bright as that on-time looks (on 50 % of the time looks 76 % bright), which
flickers below about 70 Hz.

| Setting | Meaning | Default |
|:--|:--|:--|
| `wrap` | the counter counts 0 … wrap, 0 to 65535 | `65535` |
| `levels` | the channel levels, `{A: 1, B: 3}`, each 0 to 65535; the channels listed are the ones shown | `{A: 0}` |
| `level` | short for `levels: {A: …}` | |
| `clkdiv` | the clock divider, 1 to 255.9375 in steps of 1/16 (`2.5`, `1.0625`) | `1` |
| `clock` | the system clock, for example `125 MHz` | `125 MHz` |
| `periods` | how many periods the picture shows, 1 to 8 | `3` |
| `show` | the parts to show: `counter`, `outputs`, `numbers`, `code`, `led` | `[counter, outputs, numbers, code]` |
| `controls` | what the student may change: `wrap`, `levels`, `clkdiv` | none |
| `check` | for a challenge: `button` or `live` (below) | `button` |

A challenge asks for settings that meet a `goal`. All parts given must hold:

````markdown
```widget
type: pwm
wrap: 65535
levels: {A: 0}
controls: [wrap, levels]
task: Make a 10 kHz signal with a duty of 25 % on channel A.
goal:
  frequency: 10 kHz
  duty: 25%
```
````

| Goal | Meaning | Met when |
|:--|:--|:--|
| `frequency`, `period` | `10 kHz`, `100 us` (one of the two) | at the nearest whole number of ticks: for 10 kHz, only wrap 12499 |
| `duty` | `25%` (channel A) or `{A: 25%, B: 75%}` | within 0.05 percentage points; 0 % and 100 % exactly |
| `brightness` | how bright the LED looks, `50%` or `{A: 50%}`; the widget shows a goal LED | within 1 percentage point |
| `wrap`, `levels` | exact values: `wrap: 12499`, `levels: {A: 3125}` | exactly |

Any of these (except `wrap` and `levels`) can have a margin, written with `+/-`:
`10 kHz +/- 100 Hz`, `10 kHz +/- 1%`, `100 us +/- 1 us`, `25% +/- 0.1%`.

With `goal: decode`, the settings are hidden and there are no controls: students
read the wrap and the levels from the outputs and type them. A level above wrap
may be any level above wrap: it gives the same signal.

A challenge always shows how long one tick lasts. It is checked in one of two
ways:

- `check: button`: students press *Check*. Until the answer is right, the time
  axis counts ticks and the other numbers are hidden, so that they calculate
  instead of trying. A wrong answer says what is not right and shows *Show the
  answer*.
- `check: live`: the status follows every change and names the current values,
  and the numbers are shown.

Both name typical mistakes: *Close: wrap = 12500 gives wrap + 1 = 12501 ticks per
period, because the counter also counts 0.*

In the PDF, a challenge with `brightness` is a picture with the link to the
website and no exercise: how bright an LED looks cannot be worked out on paper.
The build still reports a brightness that no setting can reach.

**PWM gallery.** The course template has a page with every kind of PWM widget:
[`references/pwm.md`](https://github.com/SaxionACS/course_template/blob/main/references/pwm.md),
a [draft](#draft-pages): run `course preview` in the template and open
*References → PWM gallery*.

### Widgets in the PDF

A PDF cannot be interactive, so every widget becomes a picture of how it
starts, with a link to the widget on the website. A shift shows every step,
and a long timing diagram is split into rows.

A challenge becomes a numbered exercise (*Exercise 1*, …) with empty boxes to
fill in, and its answer goes to the *Answers* section at the end of the page.
Before an answer is printed, it is checked with the same code that checks a
student's answer on the website. For goals with many right answers (flags,
C code), the answer is one example. A goal that no answer can reach is
reported by the build, and the widget is printed as a picture only.

### Mistakes the build reports

The build checks every widget and reports mistakes with the page and the
widget's number, for example
`warning: lessons/week_02/lesson3.md: widget 2 (register): goal: no field MODEX`:

- YAML that cannot be read, an unknown `type`, `view`, setting or control;
- values that do not fit, bit ranges other than `7` or `6..5`, fields that
  overlap;
- goals that ask for something impossible (a read-only field, a value that
  does not fit, flags no operands give, a frequency no wrap and divider give,
  for example `goal: no setting gives 1 kHz: the lowest frequency with clkdiv 1
  is 1.907 kHz. Add clkdiv to controls, or choose a higher frequency`).

On the website, a widget with a mistake shows the same message instead of the
widget.

## State machines

A ```` ```statemachine ```` block draws a state diagram from YAML. On the
website students run it: they press the inputs and watch the current state,
LEDs, a display, timers and a log of every event. Several machines can run
side by side and send each other events, for example a button debouncer that
feeds a bigger machine. In the PDF, every machine becomes a picture with a
transition table.

````markdown
```statemachine
title: The staircase light
inputs:
  pressed: button
outputs:
  LED: amber led
states:
  LIGHT_OFF:
    entry: LED off
    on:
      pressed: LIGHT_ON
  LIGHT_ON:
    entry: LED on
    on:
      pressed: LIGHT_ON
      after 10 s: LIGHT_OFF
```
````

- `inputs:` and `outputs:` declare buttons, pins, LEDs and buzzers by name.
- Each state has `entry:` actions (`LED on`, `print "Ready"`,
  `start T 10 s`, `send pressed`), an optional `do: blink LED 500 ms`, optional
  `exit:` actions, and
  `on:` with its arrows: `event: TARGET`, `event: TARGET / actions`, or
  `event: / actions` (an internal action). The diagram shows `|` instead of
  `/`: `pressed | LED on`.
- Events are inputs (`pressed`, `KEY released`, `pin high for 50 ms`), timers
  that run out, `after 10 s`, and events that another machine sends.
- `variables:` declare numbers and booleans that the machine remembers. Actions
  change them (`lap++`, `stored += now - run_start`), `print "Lap {lap}"` shows
  them, and guards read them: `after 2 s [attempt < 5]: READY`. An event can
  have a value: `set_blinking: button [100, 500]`, with the arrow
  `set_blinking(period): BLINKING / interval = period`.
- A `pin` or `hold button` has a level, which guards and actions can read, and
  a pin can have its own words for it: `door: pin [open, closed]`, with the arrow
  `exit_delay [door closed]: ARMED`. Four words give its events others:
  `door: pin [open, closed, opens, closes]`, `door opens: ALARM`; with `&` for
  the pin's name, a word is a whole name: `&_opening` gives `door_opening`. A `pin` does not bounce; a `bouncy pin` does,
  and has a checkbox and a trace on the website.

Everything a state machine can do, and how it behaves, is in
[State machines](statemachines.md). The course template has a gallery of
machines to try and change:
[`references/statemachines.md`](https://github.com/SaxionACS/course_template/blob/main/references/statemachines.md)
(a [draft](#draft-pages): run `course preview` in the template).

The build checks every machine and reports mistakes and doubtful things (a
timer nobody reacts to, a state that can never be reached) with the page and
the machine's number.

## Superloop blocks

A ```` ```superloop ```` block runs a short C program from a lesson against
simulated time. On the website students press the buttons and watch the
program run: the line that runs or sleeps, the LEDs, the variables, and a
timeline that shows every moment the program read an input, and marks a
press it never read. In the PDF the block becomes the code and the timeline
of one run with scripted presses.

````markdown
```superloop
title: The LED follows the button
inputs:
  BUTTON_PIN: hold button
outputs:
  LED_PIN: red led
code: |
  while (true) {
    bool pressed = gpio_get(BUTTON_PIN);
    gpio_put(LED_PIN, pressed);
  }
script:
  - BUTTON_PIN press at 0.5 s for 1 s
```
````

- `code:` is a whole program (with `main()`) or a fragment as lessons show
  code. The C is as on a Pico: `int` and `long` 32 bits, plain `char`
  unsigned, C's integer rules; undefined behaviour stops the program with a
  message (`undefined_behavior: permit` lets it go on as on a Pico, with a
  warning).
- `inputs:` and `outputs:` are named like the code's pin constants. A
  constant the code does not declare is declared by the block (outputs GP15,
  14, …; inputs GP16, 17, …); `io_setup: code` makes the program set its pins
  up itself.
- `variants:` instead of `code:` gives tabs that all run on the same presses;
  `params: [DELAY_MS]` lets students change a constant in the code;
  `watch:` shows variables; `goal:` makes a challenge.
- A `terminal:` block adds a terminal for `printf` and `getchar` (USB stdio
  as on a Pico: text printed before a terminal is open is lost). Students
  open it (`open: manual`), or it opens by itself (`open: auto`); the program
  starts USB stdio with `stdio_init_all()`, unless `stdio_setup: auto`.
  Scripts open it and type: `- type "5" at 2 s`.

Everything a block can do is in [Superloop](superloop.md). The course
template has a gallery of blocks to try and change:
[`references/superloop.md`](https://github.com/SaxionACS/course_template/blob/main/references/superloop.md)
(a [draft](#draft-pages): run `course preview` in the template).

The build runs every program with its script, in the block's own sandboxed
interpreter (no compiler), and reports mistakes with the page, the block's
number and the line and column of the program.

## Page footer: dates from git

Every page ends with a footer that says when its source file was added to the
repository and when, and by whom, it was last changed:

> Added on 23 February 2026.
> Last changed on 5 September 2026 at 14:32 by Robert Changeling.

The dates and the name come from the git history of the page's source file
(for the course information pages: the YAML file). Times are shown in Dutch
time. Renamed or moved files keep their original date. The name is the
author name of the commit, so set it properly once:
`git config --global user.name "Your Name"`. Files that are not committed yet
have no footer.

## Previewing

Run `course preview` in the course repository. It shows the website on
<http://localhost:4200> and updates the page when you save a file. It
renders the web pages only, so the pages have no PDF button. When a change
affects several pages (a key term also changes the glossary), they are updated
one after the other. With
`course preview --pdf`, the PDFs are rendered too and updated when you save
a page (a few seconds longer per page; the first start renders every PDF).
Run `course build` for the full output, including the PDFs, in `dist/`. Add
`?embed=1` to a page URL to see it as it appears in Brightspace.

After the first build, `course build` renders only the pages you changed (a
changed key term also renders the glossary), and nothing at all when nothing
changed. It renders everything again when anything else changed: an image or
another file, a file in `info/`, a widget, state machine or superloop block,
a page's title (it is in the sidebar), a new or removed page, or an update of
course-tools or Quarto. It does so too after `course preview` and after a
build that failed or that you stopped. The build's warnings about pages it
did not render again are repeated at the end, so a mistake is reported until
you fix it. `course clean` removes the build, so that the next one starts
from scratch. The workflow on GitHub always builds from scratch.

### Draft pages

A page with `draft: true` in its front matter is shown by `course preview`
only, with a note at the top. `course build`, and so the published site,
leaves it out completely: no page, no PDF, no link in the sidebar, nothing in
the search index or the glossary.

```markdown
---
draft: true
---

# Next week's lecture
```

Lectures, assignments, exams, references and pages in `info/` can be drafts;
`README.md` pages (the home page and the overviews) cannot.

## Pages on their own, for Brightspace

A course that keeps its content in Brightspace itself, instead of embedding the
website, can export its pages one at a time, each as a single HTML file:

```bash
course standalone                              # choose the page from a menu
course standalone lessons/week_01/lecture1.md  # or name it
```

The menu shows the course as the website's sidebar does. Up and Down move;
Enter opens a section, or exports the page; Left or Esc goes back; q quits. In
a section, its own page (such as the week's overview) comes first. Without the
menu, name a page by its Markdown file or by its path on the website
(`info/assessment`).

The page goes to `standalone/` in the course, named after its path on the
website: `standalone/lessons-week_01-lecture1.html`. Upload that file to the
Brightspace course. Git ignores `standalone/`, and `.build-standalone/`, where
the pages are made. `course clean` removes `.build-standalone/`, but not the
pages in `standalone/`.

The file contains everything the page uses, and only that: scripts, styles
and pictures. A page of text is about 100–150 kB; with widgets, state machines
or superloop blocks, about 350 kB. Self-checks, widgets, state machines and
superloop blocks work as on the website, also offline. Only the font, Lato, comes from Brightspace, as on
Brightspace's own pages. The page looks like the website, with the text of
Brightspace's pages: 19px and Brightspace's text colour (on a phone, the
website's 16px). Maths and Mermaid diagrams are drawn when the page is
exported, so the file needs no script for them.

The page leaves out:

- the website around it: the sidebar, the table of contents, search, the PDF
  button and the footer with the dates;
- the boxes with files: slides, starter files and logbooks;
- the definitions of key terms on hover, and the links from the learning
  outcomes to the outcome map. The key-terms box and the outcomes stay.

A link to another page of the course, or to a file, has nowhere to go. Its text
stays, marked, with a red **[TODO]** after it. After the export,
`course standalone` lists these links, each with the file that its target
becomes:

```text
2 links to other pages or files can't work on a page on its own; each is marked [TODO] on the page:
  lecture 2 -> Lists and arrays (lessons-week_01-lecture2.html)
  slides -> slides/week_01/lecture1.pdf (a file)
```

Make those links in Brightspace, to the pages and files you uploaded there, or
replace the placeholders in the file before you upload it.

A file (such as a PDF in `references/`) and the review deck of the key terms
can't be exported; `course standalone` says why.
