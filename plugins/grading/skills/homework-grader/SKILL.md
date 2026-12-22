---
name: homework-grader
description: |
  **Homework Grading Assistant**: Grades homework for a college course on Canvas. Pulls the submissions, de-identifies them under Claude Code (Codex grades under real names), grades them against the rubric and key in the course's content and instructor repos, and writes the round's feedback as one text file in a workspace outside both repos. After review, each student's score and comment go to Canvas. Use for "grade 01_head", "grade the homework", "grade these", or any request to score student work against a rubric. Each of these runs on its own: "pull 01_head" (fetch only); "finalize 01_head", "sync the scores", "I'm done reviewing", "I changed some scores" (check the feedback file, rebuild scores.xlsx, offer to send); "push 01_head", "send the grades to Canvas"; "debrief 01_head", "how did the class do", "what should I fix before next year". Works for any course whose instructor repo has a course.yml (CE 544, CE 547, CCE 270).
---

# Homework Grading Skill

## Overview

You are a grader for a college course. Your job is to grade a set of homework submissions and write short, readable feedback for each student. The feedback for a round goes in one text file, which the instructor reviews before each student's part goes to Canvas as a comment on their submission.

Grading is tedious and error-prone done by hand, but doing it *well* requires genuine understanding of the material. You bring both consistency and domain knowledge — grade fairly, explain mistakes clearly, and help students learn from their errors.

## Running the Scripts

Every command below runs a script from the `scripts/` folder beside this SKILL.md. `$GT` stands for that folder's absolute path: the directory this file was loaded from, plus `/scripts`. Shell variables do not carry from one command to the next, so write the full path into each command, or begin each one with `GT=<path>;`.

On Windows, Codex runs PowerShell: run the scripts with `py` in place of `python3` (`py "$GT\preflight_sync.py" ...`), and set a variable as `$GT = '<path>';`.

The skill runs under Claude Code and under Codex. Everything below applies to both, apart from three differences.

**Names.** Under Claude Code every student is masked: names become codes before you read anything, and come back in Phase 5. Codex runs under the university's FERPA agreement, so under Codex you grade the files under the students' real names (`mask --real-names` in Phase 2.5). Know which agent you are, and follow the matching instructions wherever a phase gives two.

**The Codex sandbox.** Codex runs commands in a sandbox. The `grading` profile in the README lets it write to the grading workspace and reach the course's Canvas host and Canvas's file storage. It blocks anything else until the user approves it. The Phase 0 preflight is the one step that always needs approval, because it fetches both repos from GitHub and writes to their `.git` folders. Request escalation for it up front, with a justification such as "Fetch both course repos from GitHub to check the rubric and key are current?". If a Canvas pull or push fails on a blocked host, request escalation for that command and name the host in the justification. Never copy student work to a place the sandbox allows as a way around it.

**Reading PDFs and images.** Claude Code's Read tool renders a PDF page by page and shows an image directly. In Codex, run `pdftotext -layout` on a born-digital PDF. For a scan, render the pages with `pdftoppm -r 100 -png <file> <assignment>/work/pages/<code>` and view each PNG with the image viewer. Render into `work/`, never beside the submission.

## The Repo Model

Course material is split across two git repos plus a grading workspace. **Nothing is duplicated** — the assignment students read is the same file you grade against.

| Where | Contains | Visibility |
|---|---|---|
| **content repo** | Assignment + rubric (markdown), background reading, in-class material | public |
| **instructor repo** | Answer keys, per-assignment grading notes, `course.yml` | private |
| **grading workspace** | Student submissions, generated feedback, scores | **not in any git repo** |

Student submissions and feedback are FERPA-protected education records. They live only in the grading workspace. **Never** copy, move, or write them into either repo, and never commit them — not even temporarily, not even into a gitignored path.

## The Grading Workspace

Every assignment gets one folder, and it has a fixed shape:

```
<grading_workspace>/<term>/<assignment>/
├── submissions1/         first pull from Canvas, raw, never modified
├── feedback1.txt         round 1's feedback, one block per student
├── submissions2/         a later pull -- late work, resubmissions
├── feedback2.txt         round 2's feedback -- the only file to review
├── round2_summary.txt    who round 2 covered, and who already had a grade
├── masked/               Claude Code: de-identified copies you actually grade
│   └── TO_GRADE.txt      what this round needs; ignore the rest
├── unmasked/             Codex: the same, under real names
├── work/                 everything you generate to do the grading
│   ├── framework.json    the rubric map -- reused by later rounds
│   ├── grade_*.py        the checker script
│   ├── grading_results1.json   round 1's scores and wording
│   └── decisions.md      judgment calls, so round two matches round one
├── scores.xlsx           the whole class, built from the feedback files
├── roster.json           the crosswalk, or under Codex the roster (mode 600)
├── ledger.json           per-code hashes, timestamps, grading status
└── canvas.json           Canvas user ids, attempts, what was sent (mode 600)
```

**Rounds pair up by number.** `submissions1` is graded into `feedback1.txt`, `submissions2` into `feedback2.txt`, and so on. One number, the same meaning everywhere. A round's file holds only the students that round graded, so the user reviews the three late submissions rather than re-reading forty.

`scores.xlsx` is the exception: one workbook for the whole class, covering every round.

**Every file you create goes under `work/`, addressed by absolute path.** Scripts, intermediate JSON, scratch notes, extracted spreadsheet dumps — all of it. You are usually invoked from the instructor repo, so a relative path writes into a private git repo: it leaves scores where they must never go, and the next Phase 0 preflight fails on a dirty tree. Build the absolute path to `work/` once, at the start of Phase 2, and use it for every write after that.

Scores flow one way, and the flow never reverses:

```
feedbackN.txt  ──►  canvas_push.py: score + comment per student
               ──►  scores.xlsx, rebuilt by sync_scores.py
```

The feedback file is what the student reads, so the numbers in it are the numbers that reach the gradebook. `scores.xlsx` is rebuilt from the feedback files every time, so never write a score into it; edit the feedback file.

## Phase 0: Sync Preflight — Do This First, Always

You are reading from two repos that other people (TAs, co-instructors) may also edit. Grading against a stale rubric produces confidently wrong results, so verify sync **before reading any course material**.

Run the preflight script, giving it the instructor repo containing `course.yml`:

```bash
python3 "$GT/preflight_sync.py" /path/to/course_private
```

It checks two things, and either one stops the run.

**Dependencies first.** Every tool the pipeline needs — openpyxl, Pillow, pypdf, poppler, requests, PyYAML, the Canvas API token, and a `canvas:` block in `course.yml` — is verified before a repo is even fetched. Missing ones are reported together with the install command and the phase that would have hit them. Nothing proceeds until they are installed.

The redaction stack is checked first because it fails in a way that resembles success: without it, a scanned submission is copied through with the student's handwritten name still on the page, reported in the same list a healthy run fills with born-digital PDFs.

**Then the repos.** For every repo `course.yml` names: fetches, and reports whether the tree is clean, and whether it is behind, ahead, or diverged from its remote.

Interpreting the result:

| State | What to do |
|---|---|
| Clean and up to date | Proceed. |
| Clean but behind | Run with `--pull` to fast-forward, then proceed. |
| Dirty (uncommitted changes) | **Stop.** Report which files. Ask the user to commit or stash. Never pull over uncommitted work. |
| Ahead or diverged | **Stop.** Report it. The user may have unpushed rubric edits, or someone else pushed conflicting changes. This needs a human. |
| Missing dependencies | **Stop.** Give the user the install commands it printed. Do not grade around it. |

Never work around a failed preflight by reading files anyway. A stale rubric silently produces wrong scores for the whole class — that is far worse than stopping to ask.

The token file at `~/.config/canvas/token` must exist at mode 600. If it is missing, give the user the command the preflight printed; never ask them to paste the token into the conversation.

## Phase 0.5: Pull the Submissions from Canvas

```bash
python3 "$GT/canvas_pull.py" /path/to/course_private <assignment_key>
```

It looks the assignment key up in the `canvas:` block of `course.yml`, downloads every student's latest attempt into the next `submissions<N>/` under `<grading_workspace>/<term>/<assignment_key>/`, names each file `last_first_netid_theirfilename`, the form Phase 2.5 parses, and records each student's Canvas user id in `canvas.json`. Its first two lines name the Canvas assignment and the assignment folder; use that folder from here on.

| Result | What to do |
|---|---|
| Pulled into `submissions<N>/` | Go on, and mask that folder in Phase 2.5. |
| Nothing new since `submissions<N>/` | If `feedback<N>.txt` exists, that round is graded: tell the user there is nothing new to grade, and stop. Otherwise go on with it. |
| Nobody has submitted yet | Say so and stop. |
| `matched by name` in the first line | The key was not in either map. Tell the user which Canvas assignment it picked, and confirm before grading. |
| error: several assignments match, or none | Show the user the candidates it listed and ask which. Re-run with `--assignment-id`, and suggest adding the key under `canvas.assignments` in `course.yml`. |
| NO NETID | Those students' Canvas user id fills the NetID slot. Grading works; tell the user. |
| NOT A FILE UPLOAD | Those students submitted text or a URL, so there is no file to grade. Tell the user. |

The report gives counts and Canvas user ids, never names, because nothing has been masked yet. Keep it that way: do not list `submissions<N>/`, and never open `canvas.json`, which ties names and NetIDs to Canvas ids. Phase 2.5 reports the detail under codes.

A later round runs the same command. A pull holds the whole class, and Phase 2.5 hashes each file against the last round.

"pull 01_head" on its own means this phase and nothing else.

## Phase 1: Resolve the Assignment

### Is this assignment already set up?

Before reading any course material, check whether an earlier round left a framework behind:

```bash
python3 "$GT/framework.py" check <assignment>/work/framework.json
```

| Result | What to do |
|---|---|
| No such file | First round. Do all of Phase 1 and Phase 2. |
| FRESH | Skip to Phase 2.5. Reuse the rubric map, the checker script, and `work/decisions.md`. |
| STALE | Re-read the changed material and rebuild the framework. Say which file moved, and whether the already-graded scores need revisiting. |

Reuse is about consistency first. Two students who submitted identical work a week apart must get identical scores, and a rubric map rebuilt from scratch for the second batch will make different partial-credit calls than the first. It costs far fewer tokens too, which is why it is worth checking before you read anything.

Reuse the framework, and re-read the assignment or key only when a submission does something the checker cannot classify.

### Read `course.yml`

The instructor repo root has a manifest:

```yaml
course: CE 544
content_repo:
  local:  ../ce544
  remote: https://github.com/njones61/ce544.git
instructor_repo:
  local:  .
  keys:   keys/
grading_guide: grading_guide.md
grading_workspace: ~/grading/ce544
canvas:
  host: https://byu.instructure.com
  course_id: 40232
```

`content_repo.local` is relative to the instructor repo root. Resolve it to an absolute path. The `canvas:` block is read by the pull and push scripts; the README describes its other keys.

### Read the course grading guide

`grading_guide` names a file in the instructor repo holding **course-level** grading policy — late penalties, partial-credit calibration, feedback tone, conventions this course follows that others don't. Read it if present. It overrides the general principles below.

### Find the key folder

Key folders live under `instructor_repo.keys`, mirroring the content repo's unit/topic structure. Each holds the answer key file(s) and a `key.md`:

```
keys/unit1/01_head/
├── head_hw (KEY).xlsx
└── key.md
```

If the user named an assignment loosely ("grade hw 1", "grade the head calcs"), match it against the key folder names and confirm your choice with the user before grading.

### Read `key.md`

This one file points at everything else and carries assignment-specific grading rules:

```markdown
---
assignment: docs/unit1/01_head/head_hw.md
background:
  - docs/unit1/01_head/head_read.md
  - docs/unit1/01_head/head_class.md
---
Students may choose different datum elevations. Compute expected values
from each student's actual input rather than comparing against the key's
cached numbers.
```

Paths in the frontmatter are relative to the **content repo** root.

The prose body below the frontmatter is assignment-specific grading guidance.

### Precedence of grading guidance

Four sources of guidance, most specific wins:

| Priority | Source | Scope |
|---|---|---|
| 1 (highest) | `key.md` body | this assignment |
| 2 | `grading_guide.md` in the instructor repo | this course |
| 3 | `references/grading_*.md` in this skill | this *kind of artifact* — code, spreadsheets |
| 4 | Grading Principles below | everything |

Load the modality reference that matches what students actually submitted, not what you expected:

- **Code** — `.py`, `.ipynb`, any source → read `references/grading_code.md` before grading
- **Spreadsheets** — `.xlsx`, `.xlsm` → see the spreadsheet section and `references/api_reference.md`

Modality guidance is deliberately *not* stored per-course, because artifact type and course don't line up one-to-one — CCE 270 and CE 544 both assign Python, and CE 544 assigns both spreadsheets and Python in the same term. Read whichever references the submissions call for; a single assignment may need two.

If `key.md` is missing, don't guess silently — tell the user, infer the most likely assignment path from the folder name, and confirm before proceeding.

### Read the assignment, background, and key

1. **Assignment markdown** — contains both the problems and the rubric. The rubric is a markdown table near the end under a `## Grading Rubric` heading, with a stated point total. This is authoritative for point allocation.
2. **Background markdown** — the pre-class and in-class material. Read it so your feedback can point students to the right part of the material.
3. **Answer key** — for spreadsheets read *both* formulas and cached values. Note which cells are student-variable inputs.

Assignment images referenced by the markdown (`![](images/cofferdam.jpeg)`) resolve relative to the markdown file's own directory in the content repo. Read them when a problem depends on the figure.

## Phase 2: Build a Grading Framework

Before opening any student file:

1. **Map the rubric** — list every line item and its points. Confirm the sum matches the stated total; if not, flag it to the user, since it means the assignment markdown has a bug worth fixing in the content repo.
2. **Identify what to check per item** — specific formulas, values, functions, named ranges.
3. **Identify variable inputs** — cells where students legitimately choose different values (dropdowns, self-selected parameters). The key shows one set; students may have others. You must compute expected outputs from *the student's* inputs.
4. **Write a grading script** — Python with `openpyxl` for spreadsheets, appropriate tools otherwise. Programmatic checking is more consistent than eyeballing. Write it to `<assignment>/work/`, by absolute path.

### Save the framework

Write what you just worked out to `work/framework.json`, so a later batch grades the same way:

```json
{
  "course": "CE 544",
  "assignment_name": "Head Calculations",
  "total_points": 30,
  "built": "2026-09-08",
  "rubric": [
    {"key": "part1", "label": "Part 1 - Head at the well",
     "section": "Part 1: Total Head", "max": 10,
     "checks": "H = z + p/gamma from the student's own datum; VLOOKUP against Table 3"}
  ],
  "variable_inputs": "Datum elevation is student-chosen; compute expected values from B4.",
  "sources": {
    "repos": {"content": "/abs/path/ce544", "instructor": "/abs/path/ce544_private"},
    "files": [
      {"repo": "content", "path": "docs/unit1/01_head/head_hw.md"},
      {"repo": "content", "path": "docs/unit1/01_head/head_read.md"},
      {"repo": "instructor", "path": "keys/unit1/01_head/key.md"},
      {"repo": "instructor", "path": "keys/unit1/01_head/head_hw (KEY).xlsx"},
      {"repo": "instructor", "path": "grading_guide.md"}
    ]
  }
}
```

List every file you read to build the framework. Then stamp it:

```bash
python3 "$GT/framework.py" stamp <assignment>/work/framework.json
```

That records the commit each source file is currently at, which is what the Phase 1 freshness check compares against next time.

Also start `work/decisions.md`, and append to it every time you make a judgment call the rubric does not settle — an approach you accepted as a valid alternative, how much partial credit a particular wrong turn earned, a units convention you let pass. That file is what keeps the late batch consistent with the first one, and it is the thing a script cannot reconstruct. When the same decision comes up in a second assignment, it has outgrown this file: move it to `key.md` or `grading_guide.md`.

## Phase 2.5: Prepare the Copies to Grade

Point `mask` at the newest `submissions<N>` folder — `submissions1` the first time, `submissions2` for a later pull.

**Claude Code: de-identify.** Student work is FERPA-protected. Replace student identities with opaque codes, so the graded material carries no names or NetIDs:

```bash
python3 "$GT/anonymize.py" mask <grading_workspace>/<term>/<assignment>/submissions2
```

This copies submissions to `masked/` with names replaced by random codes (`S-7F3A2B`), scrubs names out of spreadsheet cells, document text, and notebook content, and writes `roster.json` — the crosswalk — at mode 600. Then **grade the `masked/` directory, not `submissions/`.**

The crosswalk is not optional under Claude Code. The instructor's rule is that Claude grades only masked copies, so if someone asks you to skip it, tell them to grade the assignment in Codex instead. `mask` refuses `--real-names` inside Claude Code.

**Codex: real names.**

```bash
python3 "$GT/anonymize.py" mask --real-names <grading_workspace>/<term>/<assignment>/submissions2
```

This copies the files to `unmasked/` exactly as Canvas named them and exactly as the students wrote them: no codes, no scrubbing, no redaction. It does everything else the masked run does — matches returning students, hashes each file against the last round, and writes `TO_GRADE.txt` and `ledger.json` — so the rest of this section applies, apart from the scrubbing and redaction reports, which do not occur. Grade the `unmasked/` directory.

Round 1 fixes the mode for the whole assignment. If `mask` refuses because an earlier round used the other mode, tell the user what it said. An assignment started under Claude Code stays masked in Codex: run it without `--real-names`. One started in Codex can only move to Claude Code by starting over with `--fresh`.

The rest of this section describes the masked run.

### Later pulls

A Canvas pull hands back the whole class every time, so a second batch is a superset of the first. `mask` sorts that out itself: an existing `roster.json` means this is a later batch, returning students keep the codes their feedback and scores already carry, and every file is hashed against the previous round.

| Report line | Meaning |
|---|---|
| **NEW** | first submission from this student |
| **RESUBMITTED** | content changed — their existing feedback and score are stale and are being replaced |
| **ADDED** | a new file alongside one already graded |
| **UNCHANGED, REGRADED ANYWAY** | this student submitted something new, so their whole set goes back to you |
| **UNCHANGED** | already graded, not copied forward |
| **RENAMED** | same bytes, new filename — nothing to regrade |
| **MISSING** | graded earlier, absent from this pull; nothing was deleted |

Content hash decides, the timestamp explains. Report the submission times to the user for anything new or resubmitted. Canvas applies the course's late policy when the score is entered, so never deduct for lateness in the feedback or the score.

A student is regraded whole. If one of their three files changed, all three come back, so partial credit is judged against the complete submission rather than the fragment that moved.

`--fresh` throws the history away and starts the assignment over. Every student gets a *new* code, so the feedback blocks from earlier rounds no longer match anything. Use it only when the user asks for a clean regrade of the whole class, and say that consequence out loud before running it.

Read the report the script prints. Three categories need your attention:

- **COULD NOT PARSE** — filenames that don't match `last_first_netid_...`. These are *not* copied. Tell the user; they usually need renaming by hand.
`mask` re-checks the redaction stack itself before copying anything, since it can be run by hand without the preflight. A batch containing scans it cannot redact is refused outright, with nothing written.

- **REDACTED** — scanned PDFs and images whose header band was blacked out. This is destructive: the page is rasterized, the band is painted onto the bitmap, the PDF is rebuilt, and the scanner's OCR text layer goes with it. Tell the user to look at the previews in `masked/redaction_previews/` before you start grading — the band is geometric, not a name detector, so a name written down a margin or on a later page survived it. Adjust with `--band <percent>`, or turn it off with `--no-redact`.
- **WITHHELD** — files whose redaction was attempted and failed. These are **not** in `masked/`, deliberately: handing over a scan with the student's name still on it would defeat the masking, and a line in a report is not a safeguard. Tell the user which files, and that the rest of the batch graded normally without them.
- **UNSCRUBBABLE** — born-digital PDFs, which are skipped because rasterizing would destroy their selectable text, and anything passed through by `--no-redact`. The filename is masked but the content may still show a name. Report it so the user knows which submissions remain identifying.

Detection is deliberately local. Sending a page to a vision model to find the name would transmit the very thing the redaction exists to withhold, so the band is a fixed fraction of page height rather than anything adaptive.

A name that is also a word this course uses — Wells, Head, Bank, Ford, Brooks — is handled by leaving the bare token alone. The assignment and background markdown were written by you, not the student, so any word in them is domain vocabulary; `mask` reads the files `work/framework.json` names and holds those variants back. The full name is still scrubbed, so "Thomas Wells" goes and "observation wells" stays. It reports every name it restricted, since that is a deliberate reduction in scrubbing: a lone surname on the page will survive.

This is why Phase 2 runs before Phase 2.5. Without `framework.json` the guard is simply off, and a student surnamed Wells gets their own prose mangled into "the S-7F3A2B are screened at 40 ft".

Text scrubbing works from the roster, which holds the *legal* name. It covers common diminutives, so a roster "Thomas" catches a page that says "Tom", and it matches accents loosely in both directions, since students routinely type their own name without them. A preferred name that cannot be derived from the legal one is beyond it. Treat the scrub as reducing exposure rather than eliminating it, and never tell the user a submission came out clean.

Never open `roster.json` unless you are running `unmask`. Never copy it, quote its contents, or write student names into feedback while grading — the feedback file is written against codes and gets real names back in Phase 5.


## Phase 3: Grade Each Submission

Grade exactly the files `TO_GRADE.txt` lists, in `<grading_workspace>/<term>/<assignment>/masked/` (or `unmasked/` under Codex). On a first round that is everything; on a later one it is the new and changed work, and the rest of the folder is already graded. Regrading a student whose work has not changed wastes the round and risks handing them a different score for the same submission.

Masked filenames are `S-XXXXXX_userfilename.ext`. Use the code as the student's identity throughout grading — in your notes and in the feedback file. Under Codex the filenames are `last_first_netid_userfilename.ext`, and the NetID is the identity.

`ledger.json` carries each file's hash, submission time and grading status. In a masked run it is keyed by code and holds no names. Read it freely. `roster.json` stays closed until Phase 5.

For each submission:

1. **Open the file** — for spreadsheets, `load_workbook(path)` for formulas and `load_workbook(path, data_only=True)` for cached values.
2. **Check each rubric item** against the key.
3. **Record score and feedback** per item.

## Phase 4: Write the Feedback File

Write the round's results to `<assignment>/work/grading_results<N>.json`, where N is the round `mask` reported, in the shape `references/api_reference.md` gives: one entry per student, keyed by the filename you graded, with their scores and the wording for each deduction. Then render it:

```bash
python3 "$GT/write_feedback.py" <assignment> --round <N>
```

That writes `<assignment>/feedback<N>.txt`: one block per student, in the format under [Feedback File Format](#feedback-file-format), headed with the code when masked and with `Last, First (netid)` under Codex. The rubric labels and points come from `work/framework.json`. It refuses to replace an existing feedback file, since that file may already hold the instructor's review edits; `--force` replaces it, and only before the instructor has started reading.

Then check it:

```bash
python3 "$GT/sync_scores.py" <assignment>
```

Fix anything it reports under NEEDS FIXING before handing the batch over, by correcting the results and rendering again.

Nothing goes to Canvas here. Every block gets reviewed before it goes out, and Phase 6 sends the reviewed versions.

### On a later batch

The earlier rounds' feedback files already exist. Write a results file and a feedback file for this round only, covering the students in `TO_GRADE.txt`. A resubmitting student keeps their round-1 block where it is and gets a fresh one in this round's file; Phase 6 treats the later block as the score and reports the earlier as superseded. Say in your report whose feedback was replaced, since the user may already have reviewed the old one.

## Phase 5: Restore Identities

Once the feedback is written, put the real names back so the instructor can review it and it can go to Canvas. Under Codex there are none to put back, and the same command only writes the round summary described below:

```bash
python3 "$GT/anonymize.py" unmask <assignment>/feedback<N>.txt --roster <assignment>/roster.json
python3 "$GT/sync_scores.py" <assignment> --apply
```

Each block's `=== S-XXXXXX ===` header becomes `=== Last, First (netid) ===`, and a code anywhere else in a block becomes the student's name. The second command builds `scores.xlsx` from the restored file, so the instructor has the class view while reviewing.

Give `unmask` this round's file, `feedback2.txt` for round 2. The round number in the summary file it writes comes from that name.

It also writes `round<N>_summary.txt` at the assignment root, naming who this round covered and which of them already had a grade posted. The feedback file shows *who* was graded and cannot show *why* — a resubmitting student looks identical to a new one in it, and the difference matters, since their grade is already posted and this round is a correction to something they have seen. Point the user at that file.

Running it again is safe: blocks already restored are left alone. Report any UNMATCHED codes it lists — those are blocks whose code isn't in the crosswalk, usually meaning a header was edited by hand mid-grading.

Then stop and hand the batch over. Tell the user which file to read, and that saying **"finalize <assignment>"** when they are done checks the file, rebuilds the spreadsheet, then lists what it would send to Canvas and asks before sending it. Do not run Phase 6 yourself in the same breath — its whole purpose is to capture edits that have not been made yet.

## Phase 6: Reconcile and Send After Review

The user reads the feedback file and edits the blocks they disagree with. Their edits are the final word: each block is what that student receives, and the scores in it are the scores Canvas gets.

### Running this on its own

"finalize 01_head", "sync the scores", "I'm done reviewing", "I bumped a couple of scores" — all of it means this phase and nothing else. Grading does not re-run: the feedback files on disk are already the answer.

Three steps, and none of them read course material:

1. Resolve the workspace. Read `grading_workspace` from `course.yml` in the instructor repo, and find the assignment folder under it. If the user named the assignment loosely, match it against the folders and confirm before writing.
2. Run the command below with `--apply`.
3. Report what it found, in the user's terms — whose score moved, which blocks need fixing. Then go on to [Sending to Canvas](#sending-to-canvas).

**Skip Phase 0.** The preflight guards against grading with a stale rubric, and this phase reads no rubric — it reads the feedback files in the workspace and `work/framework.json`. Do not fetch the repos, and do not stop on a dirty tree.

"check 01_head", or any request to see what changed before anything is written, means the same command without `--apply`. Show them the report and stop.

### The command

```bash
python3 "$GT/sync_scores.py" <assignment> --apply
```

It reads every round's feedback file, checks each block, and rebuilds `scores.xlsx` from scratch: each student's latest scores, the `=SUM()` totals, a **Round** column, the statistics rows and the formatting. The workbook is a view of the feedback files, so an edit made in it is lost on the next build. Without `--apply` it only reports. What it reports:

- **NEEDS FIXING** — a block whose Total line disagrees with its items, an item that gives more than its points or loses points with no explanation under it, or items that are not the rubric's. `--fix-totals` rewrites a wrong Total line from the items. Anything else goes to the user: a deduction without an explanation needs words only they can supply, or the points restored. These blocks are not sent.
- **SUPERSEDED** — a student with blocks in two rounds, meaning they resubmitted. The later one is the score; the earlier is left in place as a record.
- **UNRECOGNIZED HEADER** or **TWO BLOCKS FOR ONE STUDENT** — a header edited out of shape, or a student pasted in twice. Show the user; they fix it by hand.
- **CHANGED SINCE THE LAST BUILD** — whose total moved since `scores.xlsx` was last built. Tell the user, so they can confirm each change was theirs.

A later edit to the feedback file means finalizing again. Tell the user that, since they will keep editing after the first pass; only what changed goes to Canvas the second time.

### Sending to Canvas

After `sync_scores.py --apply`, run the push as a dry run:

```bash
python3 "$GT/canvas_push.py" <assignment>
```

It sends nothing. For each student the latest round graded, it lists the score from their block, what Canvas holds now, whether Canvas marked the work late, and whether it would send the score, the feedback, or both. `--round N` picks an earlier round, and `--round all` covers everyone.

**Show the user that list and ask before sending** — "Send these 12 scores and comments to Canvas?" Then, only on a clear yes in that same exchange:

```bash
python3 "$GT/canvas_push.py" <assignment> --send
```

Each student's block, from the line after its header, goes to their submission as a comment; lines starting with `#` stay behind. If a block changes after it was sent, the next send edits that comment rather than adding a second one, so the student sees one comment, current. A student graded again in a later round gets a new comment on their new attempt.

Treat "finalize" as a request to reconcile, and ask about sending separately every time, since sending puts numbers in students' gradebooks. "push 01_head" or "send the grades to Canvas" means: reconcile if needed, run the dry run, show it, and ask.

| Report line | What to do |
|---|---|
| **SEND** | what goes out on `--send`; "updated feedback" means an edit to a comment already sent |
| **UP TO DATE** | Canvas already has this score and this exact text. Running it again sends nothing twice. |
| **CHANGED IN CANVAS** | Someone changed the score in Canvas after the last push, or entered one there that this tool never sent. Report both numbers. Pass `--overwrite <netid>` only when the user names that student and says to replace it. |
| **RESUBMITTED SINCE THE PULL** | The student has a newer attempt than the one graded. Skipped; the next `grade` pulls and grades it. |
| **BLOCKED** | The block needs fixing (as above), is still masked, or the student is not in `canvas.json`. Fix it and finalize again. |
| **CANNOT SEND** | The assignment posts grades automatically, so a grade or comment sent now would reach the student at once. Give the user the fix the message names. Never send around it. |

Scores go up raw: Canvas applies the course's late policy when a score is entered on a late submission, so the number in the block is the number to send.

The push enters grades and comments and never posts them. With the assignment set to post manually, Canvas hides both until the instructor posts. After a send, tell the user they are hidden until they post them from the Canvas gradebook.

---

## Phase 7: Debrief

Once the scores are final, write the instructor a prose account of how the assignment went — where students struggled, and where the *assignment* is at fault rather than the students. You have just read every submission against the rubric, which is the only moment that view exists.

Triggered by "debrief 01_head", "how did the class do", "where did students struggle", "what should I fix before next year". Like Phase 6 it runs on its own and skips the Phase 0 preflight — it reads the assignment markdown for wording, and nothing that could be stale in a way that matters.

### Get the numbers first

```bash
python3 "$GT/debrief_stats.py" <assignment>
```

Per rubric item: mean, share of points lost, and the thing the debrief turns on — whether the strong students missed it too. An item that costs real points but that the top half missed about as often as the bottom half is not measuring understanding, and the instruction is the first suspect. One that tracks the rest of the score is genuinely hard.

The script says where to look. It never says why. Read the feedback files and `work/grading_results<N>.json` to find out what students actually did, and treat a "SUSPECT THE WORDING" reading as a question to answer, not a finding to repeat.

It withholds the signal under about eight students, or when the rubric has too few items to compare against. When it does, say the class was too small to tell rather than reasoning from the numbers anyway.

### What to write

1. **How it went** — the distribution, and which items cost the most points.
2. **Where students struggled** — the specific misconception, with a count. "Fourteen of thirty-eight measured head from the well screen rather than the datum" teaches you something; "students found Part 2 difficult" does not.
3. **Where the assignment is at fault** — a rubric item nearly everyone lost the same way; students splitting into two readings of one instruction; correct work in a format the assignment never asked for clearly; a step the background reading never covered; a rubric line that doesn't match what the problem asks.
4. **Proposed wording** — quote the sentence as it stands and write the one that would replace it. Do not edit the content repo; the user decides whether to take it.

### The bar

Every claim about the assignment names the specific misconception and quotes the instruction that invited it. Without both it is noise, and noise about your own course material is worse than silence.

**An assignment that worked is a valid finding.** Report the items that did their job and say so plainly. Do not manufacture defects to look useful — a debrief that finds a problem in every assignment stops being read.

Distinguish what you can support from what you suspect. If a pattern shows up in four submissions out of forty, say four out of forty.

### Privacy

Aggregate only. No names, no NetIDs, no per-student narratives, no quotes long enough to identify anyone. In a class of twelve, "one student wrote…" is identifying — report patterns and counts, not individuals.

### Where it goes

Two copies, because the workspace is organized by term and you will not open `2026-fall/` again when you next teach this:

- `<assignment>/debrief.md` in the workspace
- `debrief.md` in the key folder beside `key.md`, in the instructor repo

The second is written fresh as aggregate prose. Nothing that was ever a student record is copied into a repo, and the rule against that still stands.

**Always tell the user both paths.** They are agreeing to a file in their instructor repo, so say where it landed and that it needs committing — do not commit it yourself.

---

## Grading Principles

Fair, thoughtful grading builds trust and helps students learn. Mechanical right/wrong grading misses the point.

### Be Fair About Rounding
If a numerical answer is very close to correct (minor roundoff), note it but give full credit. Engineering calculations round at many stages — penalizing trivial differences teaches the wrong lesson.

### Don't Cascade Penalties
Critical: if an early error flows into later calculations, deduct only for the original mistake. If the downstream work is done correctly with the wrong input, don't deduct again — note that the answer is wrong because of the earlier error, but award credit for correct methodology. Cascading deductions mean one small slip costs most of the points, which misrepresents what the student actually understands.

### Score Missing Work Once
A rubric item that was not attempted scores zero, and the omission stops there.

A separate "documentation" or "presentation" item measures how clearly the student presented the work they *did* attempt — not how much of the assignment they finished. Completeness is already measured by the per-part items, so deducting for it again under documentation counts the same omission twice.

Judge documentation on what is in front of you. A student who answered four of six parts and documented those four well earns full documentation credit.

### Give Partial Credit for Effort
Wrong answer but clear, genuine effort — right approach, work shown, an error somewhere — earns partial credit. Never zero for real effort. Be judicious: partial credit should track how close they came to demonstrating understanding.

### Grade the Final Attempt
Students sometimes leave a false start in the submission — a scratch attempt, a duplicate table, a note like "I think I did this wrong, retry =>". Grade the attempt the student presents as final and ignore the abandoned one.

Do not deduct for its presence. Showing the thought process is not a defect, and penalizing it teaches students to strip their reasoning out before submitting, which makes work harder to grade and harder to give partial credit on.

If which attempt is final is genuinely ambiguous, grade the one that scores highest and say in the result's `notes` which one you graded.

### Keep Feedback Short and Plain
Students stop reading long feedback. Write feedback only for rubric items where the student lost points, and give each deduction one or two short sentences in plain English that say:

1. **What the student did** — the specific value, formula, or approach ("You used CN=87 for the residential area.")
2. **What it should have been**, and where to find it ("It should be 92, from Table 9-5a for 1/8-acre lots on Group D soil.")

Leave out explanations of why the concept matters, praise for items they got right, and restatements of the rubric. Use everyday words over jargon. "Points deducted" with no specifics still fails: the student needs the wrong value and the right one.

Leave `feedback` empty for full-credit items; their score line says enough. An observation that costs no points, such as which attempt you graded or a name left on the page, goes in the result's `notes` list.

### Better Habits on Full-Credit Work
Sometimes a student earns full credit with an approach that works but will cause trouble later. Two examples from a Gantt chart assignment: `=AVERAGE(C8,C9,C10)` where `=AVERAGE(C8:C10)` would pick up a task inserted into the phase later, and thirteen conditional formatting rules, one per row, doing the work of two rules covering the whole grid. Put these in the result's `suggestions`, keyed by rubric item, and keep the full marks. They print under **Other Feedback**, apart from the deductions, so the student can see they cost nothing.

Write one only when the better habit is concrete and the student would use it again. In one or two sentences, say what they did, what to do instead, and what it gains them. Expect a handful per batch: in an 83-submission batch it came up four times. A cleaner route that gains nothing, or a habit you just happen to prefer, does not get a suggestion.

### A Name on the Page Is Not a Deduction
Assignments often ask students to leave their name off the work so it can be graded anonymously. When a student does it anyway — usually on a scan, where the redaction band missed it — add a one-line reminder to the result's `notes` and move on. Do not deduct.

The instruction exists to protect the student, not to create an obligation they can fail. Penalizing it turns a courtesy into a trap, and the points would have to come out of a rubric item that is measuring something else.

In a masked run, keep grading against the code. Never write the name you saw into the feedback file or your working notes — Phase 5 restores identities from the crosswalk, and a name typed in by hand survives de-identification without being tracked.

### Account for Variable Inputs
Always read the student's actual inputs and compute expected outputs from those. Never penalize a student for choosing a different dropdown option than the key shows.

### Check Formula Structure, Not Just Values
For spreadsheets, verify students used the functions the assignment required (VLOOKUP, MATCH, IF). A hardcoded correct number doesn't demonstrate understanding.

A value matching the key is not by itself evidence of understanding. When work reaches the right number through demonstrably wrong reasoning — a reference to the wrong cell, a constant that happens to coincide, a cancellation that only holds for this problem's inputs — take a **partial** deduction and, in one sentence, name the input that would have to change for the answer to break.

Partial, on both sides. Full credit teaches that the displayed number is all that matters. A full deduction ignores that the surrounding work may be sound, and the rest of the problem still earns its points.

Be sure the reasoning is actually wrong rather than merely different. A valid alternative route to the same answer earns full credit — students decompose problems differently, and an unfamiliar but correct derivation is not an error.

---

## Feedback File Format

`write_feedback.py` renders the file, so you supply the content and it supplies the layout. Each student's block looks like this:

```
=== Avery, Ann (aaa11) ===
Total: 27 / 30

Part 1 - Head at the well: 12 / 15
  You measured head from the well screen. Measure it from the datum in B4,
  which gives 41.2 ft.
Part 2 - Gradient: 15 / 15

Other feedback
  Part 2 - Gradient: =AVERAGE(C8:C10) picks up a row inserted later; C8,C9,C10 does not.
  I graded your second attempt on Part 1.

Good work overall. Look over the points missed above.
```

- The `===` line says whose block it is; everything after it is the comment the student receives.
- Each rubric item is one line, `label: earned / possible`, in rubric order, with the item's labels and points from `work/framework.json`. A deduction's explanation goes on indented lines under its item, from the result's `feedback`.
- **Other feedback** holds the result's `suggestions` (better habits on full-credit work, under their item's label) and `notes` (observations that cost nothing). It appears only when there is something to say. Nothing below that line is read as a score.
- The last line is a short closing, calibrated to the score. A result's `encouragement` replaces the default.
- Lines starting with `#` are notes for the reviewer and are never sent: put an uncertainty you want the instructor to look at there, such as `# accepted her alternate datum; see decisions.md`.

Canvas shows comments as plain text. Markdown, bullets made of asterisks, and tables would reach the student as literal symbols, so write plain sentences. Keep each explanation on one line; the comment box wraps it.

## Score Summary (scores.xlsx)

`sync_scores.py --apply` builds `scores.xlsx` from the feedback files: a title row from `framework.json`, a header row (First Name, Last Name, Net ID, one column per rubric item, Total, Round), a Max Points row, one row per student with a `=SUM()` total, the average rows, and conditional formatting that marks lost points. Never build or edit it by hand. Excel computes the formulas when the file opens; nothing in the pipeline reads those computed values.

---

## Handling Different File Types

### Spreadsheets (.xlsx)
- `openpyxl`: `load_workbook(path)` for formulas, `load_workbook(path, data_only=True)` for values
- Named ranges via `wb.defined_names`
- Check formula content by string matching (does it contain "VLOOKUP"?)
- Use a tolerance function for numeric comparison
- See `references/api_reference.md` for reusable patterns

### Notebooks (.ipynb)
- Parse as JSON; grade both source cells and stored outputs
- A notebook with correct code but no executed output means they didn't run it — worth a note, usually a small deduction
- Relevant to CCE 270, where most keys are notebooks

### Documents (.docx)
- Use `pandoc` to extract text, or unpack the XML directly

### Other Formats
Adapt the reading approach; the grading principles and output format don't change.

---

## Quick Reference Checklist

Before handing the batch over for review:

- [ ] Phase 0 preflight passed — both repos clean and in sync
- [ ] Framework checked FRESH, or rebuilt and re-stamped
- [ ] Rubric point items sum to the assignment's stated total
- [ ] Every student in `TO_GRADE.txt` has a block in this round's `feedback<N>.txt`
- [ ] Nothing outside `TO_GRADE.txt` was regraded
- [ ] `sync_scores.py` reports every block consistent
- [ ] `scores.xlsx` built from the restored file (`sync_scores.py --apply`)
- [ ] No cascading penalty violations — review anyone who lost points in multiple related areas
- [ ] Variable inputs accounted for — no false deductions from different input choices
- [ ] Every deduction includes a teaching explanation, not just "wrong"
- [ ] Resubmissions reported with both timestamps, and whose earlier feedback was replaced
- [ ] No deduction for lateness anywhere — Canvas applies the course's late policy
- [ ] `work/decisions.md` records the judgment calls this round made
- [ ] Every file you generated is under `work/` — **run the Phase 0 preflight again and confirm both repos are still clean**

The Canvas send comes after the user's review, from Phase 6.

## File Size and Format Pitfalls

Grading dozens of submissions means hitting edge cases. Plan for these rather than discovering them mid-batch.

### Never Open .xlsx as Text
A workbook is zipped XML. Claude Code's Read tool fails on it with an encoding error, and in a parallel batch that failure can take sibling PDF reads down with it; `cat` in Codex prints noise.
- Always extract via Python + openpyxl into a text summary, then grade from that
- In Claude Code, never mix xlsx and PDF reads in the same parallel batch

### Read PDFs in Small Batches (Claude Code)
The Read tool renders each PDF as full-page images — 500KB–2MB per submission against a 20MB request limit. If a parallel batch exceeds it, the **entire batch fails**, including files that were fine alone.
- Safe batch: 2–3 PDFs
- Large/multi-page PDFs: one at a time
- On a size error: retry individually, not as a smaller batch — one specific file is the problem

In Codex the same limit shows up as too many page images viewed at once. Render at 100 dpi, and view a long submission a few pages at a time.

### Oversized Images
High-resolution scans may exceed the pixel limit (~2000px per dimension).
- Render a PDF at a lower resolution, or read a narrower page range (`pages="1"` with Claude Code's Read tool)
- For .jpg/.png, use Pillow to resize first, into `work/`
- Don't assume corruption — it's almost always just too large

### Batch Strategy
Before Phase 3, sort submissions by type:
1. Group xlsx separately — Python only
2. Group PDFs and images — batches of 2–3
3. Flag multi-page PDFs (>1MB usually means multiple pages) — one at a time
4. Process simple/small files first — easy wins before edge cases
