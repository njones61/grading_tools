# grading_tools

Plugin marketplace holding the teaching tools shared across BYU courses. Currently one plugin: **grading**, which provides the `homework-grader` skill. The same repo installs into Codex and into Claude Code, and both run the same skill and the same scripts.

New TAs start with [ONBOARDING.md](ONBOARDING.md): what to install and how to grade an assignment, for Mac and Windows.

**This file is the grading manual for every course.** The course repos hold keys and course policy; how the grading workflow itself works is documented here, once, in the same repo as the scripts it describes.

| Course | Content repo | Instructor repo | Workspace |
|---|---|---|---|
| CE 544 | `njones61/ce544` | `njones61/ce544_private` | `~/grading/ce544` |
| CE 547 | `njones61/ce547` | `njones61/ce547_private` | `~/grading/ce547` |
| CCE 270 | `byu-cce270/content` | `byu-cce270/instructor` | `~/grading/cce270` |

Every course uses Canvas from Winter 2027. The grader pulls submissions through the Canvas API and sends each student's score and feedback back the same way, as a comment on their submission, so nothing is downloaded or uploaded by hand.

### Codex or Claude Code

Both run the identical skill, and they differ in how they handle names. Claude Code grades masked copies, as the tool always has: before it reads anyone's work, each student's name becomes a random code, and the names come back once grading is done (the crosswalk, Phase 2.5). Codex runs under the university's FERPA-compliant license, so it grades the files under the students' real names, and the masking and the redaction of scans are skipped. Sign in to Codex with the account that license covers (`codex login`).

Round 1 fixes the choice for the assignment. One started in Claude Code stays masked even if Codex grades its later rounds; one started in Codex can move to Claude Code only by regrading the whole class masked.

---

## One-Time Setup

### 1. Install the plugin

**Codex:**

```bash
codex plugin marketplace add njones61/grading_tools
codex plugin add grading@grading_tools
```

**Claude Code:**

```
/plugin marketplace add njones61/grading_tools
/plugin install grading@grading_tools
```

This repo is public, so installing needs no GitHub access. Each course's instructor repo is private, since it holds the answer keys; graders need access to that one.

In Claude Code, **`/plugin install` enables the plugin for the current project only.** It writes `.claude/settings.json` into whatever repo you ran it from, which limits the skill to that one course and leaves an untracked file that fails the Phase 0 preflight. To get it everywhere, put this in `~/.claude/settings.json` and delete any `.claude/settings.json` the install left behind:

```json
"enabledPlugins": { "grading@grading_tools": true }
```

### Updating later

**Codex:**

```bash
codex plugin marketplace upgrade grading_tools
```

That fetches the new version and installs it in one step.

**Claude Code** needs two commands, then `/reload-plugins` (or a restart) to apply them to the running session:

```
/plugin marketplace update grading_tools
/plugin update grading@grading_tools
```

The first refreshes the catalog and the second refreshes the copy you actually run. Doing only the first leaves you on whatever you installed originally, with the marketplace sitting current beside it. That is what happened to everyone between v1.5.0 and v2.0.0.

To see which version you are on:

```bash
ls ~/.codex/plugins/cache/grading_tools/grading/     # Codex
ls ~/.claude/plugins/cache/grading_tools/grading/    # Claude Code
```

Claude Code's cache keeps every version ever installed, so more than one directory there is normal; the skill runs from the newest.

Version 3.0.0 removed the Learning Suite path. Anyone still finishing a Learning Suite assignment should stay on 2.3.0 until it is done.

### 2. Codex: a profile for grading

Codex runs every command in a sandbox, which by default writes only inside the folder you started in and has no network. Grading writes to `~/grading` and talks to Canvas, so give it a profile that allows both:

```bash
cat > ~/.codex/grading.config.toml <<'EOF'
default_permissions = "grading"

[features]
network_proxy = true
omit_skill_descriptions = false

[permissions.grading.filesystem]
":root" = "read"
":workspace_roots" = "write"
":tmpdir" = "write"
":slash_tmp" = "write"
"~/grading" = "write"

[permissions.grading.network]
enabled = true

[permissions.grading.network.domains]
"*.instructure.com" = "allow"
"*.inscloudgate.net" = "allow"
"instructure-uploads.s3.amazonaws.com" = "allow"
EOF
```

On Windows, save the same lines, from `default_permissions` to the last `allow`, as `%USERPROFILE%\.codex\grading.config.toml`. Then start Codex for grading with `codex --profile grading`.

With this profile, commands can write to the grading workspace, the repo you started in, and the temp folders. The network reaches Canvas and the hosts Canvas stores files on, and nothing else, so student work has nowhere else to go. `omit_skill_descriptions = false` puts each skill's description back in the list Codex hands the model, which recent Codex versions leave out. With the description there, a bare `finalize 01_head` finds this skill; without it, start each request with `$homework-grader`.

Codex asks before anything outside those limits. The Phase 0 preflight always asks, because it fetches both repos from GitHub and the sandbox keeps every `.git` folder read-only. Approve it, or choose the option to remember the approval.

Codex takes either this kind of permissions profile or the older `sandbox_mode` settings, not both. If `~/.codex/config.toml` sets `sandbox_mode` or has a `[sandbox_workspace_write]` table, the profile will not load until those lines go.

### 3. Check out the repos side by side

`course.yml` points at the content repo with a relative path, so they must be siblings:

```bash
cd ~/python_projects
git clone https://github.com/njones61/ce544.git
git clone https://github.com/njones61/ce544_private.git
```

### 4. Install the dependencies

```bash
brew install poppler                 # renders scanned PDFs for redaction and reading
python3 -m pip install openpyxl pillow pypdf requests pyyaml
```

On Windows, in PowerShell:

```powershell
winget install -e --id oschwartz10612.Poppler
winget install -e --id Python.Python.3.13
py -m pip install openpyxl pillow pypdf requests pyyaml
```

openpyxl reads submissions and builds `scores.xlsx`, Pillow and pypdf black out the name band on scans, and requests and PyYAML talk to Canvas and read `course.yml`. Install them for the `python3` that runs the scripts. On a Mac that is usually Apple's own, which puts them in your user folder. Homebrew's Python refuses `pip install` outright; use Apple's, conda, or a virtual environment.

Check them at any time:

```bash
python3 "$GT/check_deps.py"
```

The Phase 0 preflight runs this before it fetches a repo, and refuses to grade until everything is present. The redaction stack matters most, because it fails in a way that looks like success: without it a scanned submission is copied through with the student's handwritten name still on it.

### 5. Create the grading workspace

Student work never goes in a git repo:

```bash
mkdir -p ~/grading/ce544
```

Back this directory up — Time Machine, or a Drive folder outside any repo.

### 6. The Canvas token and the `canvas:` block

**The API token.** In Canvas, open Account → Settings, and under Approved Integrations choose **+ New Access Token**. Canvas shows the token once. Copy it, then:

```bash
mkdir -p ~/.config/canvas
pbpaste > ~/.config/canvas/token
chmod 600 ~/.config/canvas/token
```

On Windows, in PowerShell:

```powershell
New-Item -ItemType Directory -Force "$HOME\.config\canvas" | Out-Null
Get-Clipboard | Set-Content -NoNewline -Encoding ascii "$HOME\.config\canvas\token"
```

Both write it straight from the clipboard, so it never lands in your shell history. A file in your own user folder is private to your account on Windows, which has no `chmod`. The token can do anything your Canvas account can, in every course. The scripts refuse a token file other accounts can read, send it only to the course's Canvas host as a header, and never print it or put it in a URL. Keep it out of every repo.

**`course.yml`** names the Canvas course:

```yaml
canvas:
  host: https://byu.instructure.com
  course_id: 40232
  assignments_file: canvas/state.json   # assignment key -> Canvas assignment id
  assignments_prefix: "hw:"             # whose keys read hw:<key>
```

The course id is the number in the course's Canvas URL. Each semester's Canvas course has its own id, so update it at the start of term. The grader looks up each assignment key (`01_head`) in this order:

1. `assignments:` in the block, written out by hand (`01_head: 1532387`)
2. `assignments_file:`, a JSON file in the instructor repo. CE 544's `canvas/sync.py` writes one as it creates the assignments.
3. The Canvas assignment names, taking the one whose name contains every word of the key. It reports the match; two matches, or none, is an error that lists the candidates.

The term folder in the workspace comes from the Canvas course's term ("2027 Winter" becomes `2027-winter`). `term:` in the block overrides it. The NetID comes from each student's Canvas `login_id`; `netid_field:` changes that if another school's Canvas keeps it elsewhere.

**Make the assignments post grades manually.** In the Canvas gradebook: the gear (Gradebook Settings) → Grade Posting Policy → Manually Post Grades, which covers the whole course. A single assignment's column menu has the same setting. While an assignment posts automatically, any grade entered on it is visible to the student at once, so the push refuses to send to it.

**Set the course's late policy in Canvas.** Gradebook Settings (the gear) → Late Policies → Automatically apply deduction to late submissions, with the percent per day and the lowest grade (CE 544: 10% a day, down to 50%). The grader never deducts for lateness, so without this policy a late submission loses nothing.

---

## The Repo Model

Course material lives in three places. Nothing is duplicated.

```
  content repo (public)         instructor repo (private)      grading workspace
  ────────────────────          ─────────────────────────      ─────────────────
  assignment + rubric           answer keys                    submissions
  background reading            course.yml                     feedback
  in-class material             grading_guide.md               scores.xlsx
                                key.md per assignment          roster.json
```

The assignment students read *is* the file the grader grades against — a markdown file with the rubric inline. There is no PDF to print, download, or keep in sync.

**Student submissions and feedback never enter a git repo.** They are FERPA-protected education records and live only in the grading workspace.

---

## Grading an Assignment

### 1. Start the agent in the instructor repo

```bash
cd ~/python_projects/ce544_private
codex --profile grading      # or: claude
```

### 2. Ask it to grade

```
grade 01_head
```

The skill runs the workflow: sync check, pull from Canvas, assemble the assignment and key, de-identify (Claude Code only), grade, generate feedback, restore names. It stops there, with everything ready for you to read. Grades go out after your review, in step 4.

The pull puts each student's latest attempt, every file in it, into a numbered folder:

```
~/grading/ce544/2027-winter/01_head/
├── submissions1/
│   ├── Last_First_netid_theirfilename.xlsx
│   └── ...
└── canvas.json       each file's Canvas user id, for sending grades back (mode 600)
```

Each file is dated to its Canvas submission time. `pull 01_head` pulls without grading.

### 3. Review the feedback

```
~/grading/ce544/2027-winter/01_head/
├── feedback1.txt   every student's feedback, one block each, real names restored
└── scores.xlsx     class summary with statistics
```

Open `feedback1.txt` in any text editor and read it top to bottom. Each student's block looks like this, and everything below the `===` line is the comment that student will see in Canvas:

```
=== Avery, Ann (aaa11) ===
Total: 27 / 30

Part 1 - Head at the well: 12 / 15
  You measured head from the well screen. Measure it from the datum in B4,
  which gives 41.2 ft.
Part 2 - Gradient: 15 / 15

Other feedback
  Part 2 - Gradient: =AVERAGE(C8:C10) picks up a row inserted later; C8,C9,C10 does not.

Good work overall. Look over the points missed above.
```

Change a score or a sentence in place. **Edit this file, never the spreadsheet** — step 4 rebuilds `scores.xlsx` from it. If you change an item's score, change the Total line to match, or let finalize fix it for you. A line starting with `#` is a note to you and is never sent; the grader uses those to flag a judgment call worth a look.

Items with full credit get no explanation. Under Other feedback the grader puts better habits on full-credit work, which cost no points.

### 4. Send the grades

Ask for it the same way you asked for the grading:

```
finalize 01_head
```

"sync the scores", "I'm done reviewing", "I bumped a couple of scores" all mean the same thing. Nothing is regraded — the feedback file on disk is already the answer, and this reads it.

It checks every block, rebuilds `scores.xlsx`, then lists what it would send: each student's score, what Canvas holds now, and whether Canvas marked the work late. Nothing goes to Canvas until you say yes. Then it enters each score and posts each student's block as a comment on their submission.

Scores go up raw, because Canvas applies the course's late policy itself (CE 544: 10% a day, down to 50%); a late submission shows its deduction in the Canvas gradebook, and the feedback never mentions it. Grades and comments stay hidden from students until you post them in Canvas.

Nothing is sent to a student listed under any of these:

| | |
|---|---|
| **CHANGED IN CANVAS** | a score changed in Canvas since the last send, or entered there directly; it is replaced only if you name the student and say so |
| **RESUBMITTED SINCE THE PULL** | a newer attempt than the one graded; `grade 01_head` again picks it up |
| **UP TO DATE** | Canvas already has this score and this text |
| **BLOCKED** | the block needs fixing (below), or is still masked; fix it and finalize again |
| **CANNOT SEND** | the assignment posts grades automatically (see [setup step 6](#6-the-canvas-token-and-the-canvas-block)) |

A block needs fixing when its Total line disagrees with its items, an item gives more than its points, an item loses points with nothing under it to say why, or the items don't match the rubric. Finalize lists those blocks and can rewrite a wrong Total for you. To see what it found before anything is written, say `check 01_head` instead.

Edit the file again afterward and say `finalize 01_head` again; only what changed goes to Canvas. A changed block replaces the comment sent before, so the student sees one comment, current.

By hand, if you'd rather:

```bash
python3 "$GT/sync_scores.py" ~/grading/ce544/2027-winter/01_head --apply
python3 "$GT/canvas_push.py" ~/grading/ce544/2027-winter/01_head           # lists, sends nothing
python3 "$GT/canvas_push.py" ~/grading/ce544/2027-winter/01_head --send
```

### 5. Late work and resubmissions

Ask for the same thing — `grade 01_head`. It pulls again into `submissions2/`, and if nothing has changed on Canvas since the last pull it says so and makes no folder.

The new folder holds the whole class, so the grader hashes each file against the previous round and only grades what actually changed. Students keep the codes their existing feedback carries, and the report tells you exactly what happened:

| | |
|---|---|
| **NEW** | first submission from this student |
| **RESUBMITTED** | content changed — their old feedback and score are being replaced |
| **ADDED** | a new file alongside one already graded |
| **UNCHANGED** | already graded, skipped |
| **UNCHANGED, REGRADED ANYWAY** | this student submitted something else, so their whole set comes back |
| **RENAMED** | same content under a new filename, nothing to regrade |
| **MISSING** | graded earlier, not in this pull; nothing deleted |

Nothing is ever deleted, and the first pull stays exactly as it was.

Round 2's work lands in its own folders, so review means reading the three late submissions rather than the whole class again:

```
~/grading/ce544/2027-winter/01_head/
├── feedback1.txt       round 1, already sent
├── feedback2.txt       ← the only file to read this time
├── round2_summary.txt  who was new, and whose grade is changing
└── scores.xlsx         the whole class, with a Round column
```

Read `round2_summary.txt` first. The feedback file shows who was graded and can't show why. A student who resubmitted already has a grade posted, so their row corrects something they have seen:

```
Round 2 — graded 2 Feb 2027

NEW (1) — first submission from this student
  Park, Rui (rpark3)     submitted 1 Feb 23:14

RESUBMITTED (1) — already graded and sent; these scores are changing
  Ngo, Alex (ango7)      was 26 Jan 10:02, now 1 Feb 22:40
```

Then `finalize 01_head` again. It rebuilds `scores.xlsx` across every round — one workbook for the class, with a **Round** column recording who was graded when — and sends only the round just graded. `--round all` sends everyone, and still leaves alone any score changed in Canvas.

If someone resubmitted, they have a block in both files. The later one is the score, and `sync_scores.py` says so rather than letting the stale one count. Their new attempt gets a new comment in Canvas; the round 1 comment stays on the attempt it graded.

---

## What Happens Under the Hood

You can run any phase by hand if something goes wrong. These commands need the plugin's script directory:

```bash
# Codex
GT=$(ls -d ~/.codex/plugins/cache/grading_tools/grading/*/skills/homework-grader/scripts | sort -V | tail -1)
# Claude Code
GT=$(ls -d ~/.claude/plugins/cache/grading_tools/grading/*/skills/homework-grader/scripts | sort -V | tail -1)

echo "$GT"    # should end in .../<version>/skills/homework-grader/scripts
```

The cache keeps every version ever installed, so this selects the newest deliberately. Do not search for the directory by name and take the first hit — that returns the marketplace clone and every stale version in arbitrary order, and will happily run a year-old script.

The agent works the path out from where it loaded `SKILL.md`. You only need `$GT` when running a step by hand.

### Phase 0 — Preflight

```bash
python3 "$GT/preflight_sync.py" ~/python_projects/ce544_private --pull
```

Checks the tooling, then the repos, and stops on either.

Dependencies come first and are reported together, with the install command and the phase each would have broken. That covers the Python packages, poppler, the token file at mode 600 (the check looks at the file's mode and never reads the token), and a `canvas:` block in `course.yml`. Then both repos must be clean and current, or you risk grading against a stale rubric. `--pull` fast-forwards a repo that is clean and merely behind; it **stops** rather than pulling if a repo has uncommitted changes or has diverged — those need you.

### Phase 0.5 — Pull from Canvas

```bash
python3 "$GT/canvas_pull.py" ~/python_projects/ce544_private 01_head
```

It finds the Canvas assignment for the key, then downloads every student's latest attempt into the next `submissions<N>/` under `<grading_workspace>/<term>/01_head/`. `--term` or `--dest` puts it somewhere else, and `--assignment-id` skips the lookup.

- **The whole class, every time.** A file pulled before is copied from the earlier folder rather than downloaded again, so `mask` hashes identical bytes and reports the student UNCHANGED.
- **Resubmissions keep their name.** Canvas can rename a re-uploaded file to avoid a clash with the student's earlier copy (`hw1.xlsx` becomes `hw1-1.xlsx`). The pull gives it back the name from the earlier round, so `mask` sees new bytes under the old name and reports RESUBMITTED, where it would otherwise report a new file beside a missing one. A `-1` on a name the student had not used before is left alone.
- **No empty rounds.** Nothing new on Canvas means no new folder. If the newest folder has been neither masked nor graded, a pull replaces it rather than starting another round, as long as it holds only files a pull put there.

It reports counts — new, resubmitted, unchanged, late, no submission — and no names, since nothing is masked yet. A student whose `login_id` gives no usable NetID gets their Canvas user id in the NetID slot, and the report lists them by that id.

`canvas.json` records, for every pull, each file's Canvas user id, attachment id and attempt, and then every score and comment sent. It holds names and NetIDs, so like `roster.json` it stays in the workspace at mode 600.

### Phase 1 — Resolve the assignment

First it checks whether an earlier round already worked this assignment out:

```bash
python3 "$GT/framework.py" check ~/grading/ce544/2027-winter/01_head/work/framework.json
```

The first pass writes its rubric map, its checker script, and a log of the judgment calls it made to `work/`, and stamps the commit each source file was at. A later round reuses all of it, so the late submissions are graded the same way the first batch was — rebuilding the framework from scratch would produce different partial-credit calls on identical work. If the assignment or key has been edited in between, `check` reports STALE and names the file, and the framework gets rebuilt.

Then it reads `course.yml`, finds the key folder, and reads its `key.md`:

```markdown
---
assignment: docs/unit1/01_head/head_hw.md
background:
  - docs/unit1/01_head/head_read.md
---
Assignment-specific grading notes go here.
```

Paths in the frontmatter are relative to the **content repo** root.

### Phase 2 — Build the grading framework

Maps the rubric, works out what to check for each item, writes the checker script, and saves all of it to `work/framework.json` with the commit each source file was at. A later round reuses that.

### Phase 2.5 — De-identify

```bash
python3 "$GT/anonymize.py" mask ~/grading/ce544/2027-winter/01_head/submissions1                 # Claude Code
python3 "$GT/anonymize.py" mask --real-names ~/grading/ce544/2027-winter/01_head/submissions1    # Codex
```

Under Codex, `--real-names` copies the files into `unmasked/` as Canvas named them, with nothing scrubbed or redacted, and does the round-to-round diffing described below. `mask` refuses `--real-names` inside Claude Code, which it recognizes by the `CLAUDECODE` variable Claude Code sets in its shell. The rest of this section is the masked run.

Each student gets a random opaque code (`S-7F3A2B`). Names and NetIDs are scrubbed from spreadsheet cells, document text, and notebook content. The crosswalk lands in `roster.json` at mode 600. Grading then runs against `masked/`, never `submissions1/`.

Point it at a later pull and it becomes a diff: returning students keep their codes, every file is hashed against the previous round, and only new or changed work is copied forward. `masked/TO_GRADE.txt` lists exactly what that round covers. `ledger.json` holds the hashes, submission times and status — keyed by code, no names, so it is safe to read. `--fresh` throws the history away and regrades everyone.

**Read the categories it reports:**

- **COULD NOT PARSE** — filenames not matching `last_first_netid_...`. These are *not* copied. Rename them by hand and re-run.
- **REDACTED** — scans and images whose header band was blacked out. This is destructive: the page is rasterized, the band is painted onto the bitmap, and the scanner's OCR text layer goes with it. **Look at `masked/redaction_previews/` before grading** — the band is geometry, not a name detector, so a name written down a margin or on a later page is still there. `--band <percent>` adjusts the height; `--no-redact` turns it off.
- **UNSCRUBBABLE** — what redaction could not cover, plus born-digital PDFs, which are skipped so they keep their selectable text. These may still identify the student.
- **NAME IS ALSO A COURSE WORD** — a student surnamed Wells, Head or Brooks in a course whose assignment uses that word. Scrubbing the bare token would replace it throughout their own submission and hand the grader prose about "the S-7F3A2B screened at 40 ft", so it is left in place. The full name is still scrubbed; a lone surname on the page is not.

Detection is deliberately local. Sending a page to a vision model to locate the name would transmit the very thing the redaction exists to withhold.

### Phases 3–4 — Grade and write the feedback file

```bash
python3 "$GT/write_feedback.py" ~/grading/ce544/2027-winter/01_head --round 1
```

Grades the files `TO_GRADE.txt` lists and records each student's scores and wording in `work/grading_results1.json`. `write_feedback.py` renders that into `feedback1.txt`, one block per student, with the rubric's labels and points from `work/framework.json`. It refuses to replace a feedback file that already exists, since that file may hold your review edits. Everything generated along the way — the checker script, the intermediate JSON, the notes — goes in `work/`, so nothing lands in a git repo.

### Phase 5 — Restore identities

```bash
python3 "$GT/anonymize.py" unmask ~/grading/ce544/2027-winter/01_head/feedback1.txt \
    --roster ~/grading/ce544/2027-winter/01_head/roster.json
python3 "$GT/sync_scores.py" ~/grading/ce544/2027-winter/01_head --apply
```

`unmask`:

1. turns each block's `=== S-7F3A2B ===` header into `=== Avery, Ann (aaa11) ===`
2. replaces a code anywhere else in a block with the student's name
3. writes `round<N>_summary.txt` — who this round covered, and whose grade is being corrected rather than posted for the first time

Then `sync_scores.py --apply` builds `scores.xlsx` for the review. Safe to run again on a later round: blocks restored earlier are left alone. Under Codex there is nothing to restore, so `unmask` only writes the summary.

### Phase 6 — Reconcile and send after your review

```bash
python3 "$GT/sync_scores.py" ~/grading/ce544/2027-winter/01_head --apply
python3 "$GT/canvas_push.py" ~/grading/ce544/2027-winter/01_head [--send]
```

This is what `finalize 01_head` runs. The feedback files are the scores of record. Without `--apply`, `sync_scores.py` only reports. It:

1. checks each block: the Total line against the sum of the items, no item over its points, an explanation under every item that lost points, and the items against the rubric in `work/framework.json` (`--fix-totals` rewrites a wrong Total line; nothing else is rewritten for you)
2. takes each student's latest round, and reports anyone graded in two rounds as SUPERSEDED
3. rebuilds `scores.xlsx` from scratch, with `=SUM()` totals, a **Round** column, the statistics rows and conditional formatting, and says whose total changed since the last build

`scores.xlsx` is saved with a flag that makes Excel compute every formula when it opens. No step reads those computed values, so the pipeline needs no spreadsheet program of its own.

`canvas_push.py` without `--send` lists and sends nothing. With it, for each student the round graded, it enters the score and posts the student's block as a submission comment in one request, and records the score, the comment's Canvas id and a hash of its text in `canvas.json`. The next push compares against that record. A score in Canvas that differs from the last one sent was changed there, and stays unless `--overwrite <netid>` names the student. A block whose text changed since it was sent edits that same comment, so the student never sees two versions. A block that fails the checks above, or still carries a code, is not sent.

It never posts grades or comments, and refuses to send at all while the assignment posts grades automatically.

### Phase 7 — Debrief

```bash
python3 "$GT/debrief_stats.py" ~/grading/ce544/2027-winter/01_head
```

The per-item numbers behind the write-up. The prose is the grader's work — see [Debriefing an Assignment](#debriefing-an-assignment) below for what it produces and where it lands.

---

## Debriefing an Assignment

Once the scores are final:

```
debrief 01_head
```

You get a prose write-up of how the assignment went: the distribution, where students struggled, and — the part worth having — where the *assignment* is at fault rather than the students.

That distinction rests on a number rather than an impression. For each rubric item the grader checks whether the strong students missed it too, ranking the class by everything *except* that item so it can't place students in its own halves. An item that costs real points but that the top half missed about as often as the bottom half isn't measuring understanding, and the instruction is the first suspect:

```
  Rubric item        max   mean   lost   top½   bot½      r   reading
  P3                   8    6.4    20%    91%    70%   0.74   genuinely hard, or under-taught
  P5                  10    6.0    40%    61%    59%   0.02   SUSPECT THE WORDING
```

The numbers say where to look. What went wrong comes from reading the feedback files, so every claim in the debrief names the specific misconception and quotes the instruction that invited it — "fourteen of thirty-eight measured head from the well screen rather than the datum", not "students found Part 2 hard". Where the wording is at fault it drafts the replacement sentence for you to take or reject; it never edits the content repo.

Under about eight students it says the class was too small to tell rather than reporting noise. An assignment that worked is a valid finding, and the debrief says so plainly instead of manufacturing a problem every time.

**It writes two copies:**

```
~/grading/ce544/2027-winter/01_head/debrief.md     with the rest of the grading
~/python_projects/ce544_private/keys/unit1/01_head/debrief.md
```

Next time you teach this, you'll find the second one: you'd never open `2027-winter/` again, but you will open the key folder. It holds aggregate statistics and no student data, and it's written fresh rather than copied out of the workspace, so nothing that was ever a student record enters a repo. It arrives uncommitted; committing it is yours.

---

## Where Guidance Lives

Four tiers, most specific wins:

| Tier | Location | Scope |
|---|---|---|
| 1 | `key.md` body in the instructor repo | one assignment |
| 2 | `grading_guide.md` in the instructor repo | one course |
| 3 | `plugins/grading/skills/homework-grader/references/grading_*.md` | one artifact type |
| 4 | `SKILL.md` grading principles | everything |

Tier 3 is deliberately not per-course: CCE 270 and CE 544 both assign Python, and CE 544 assigns both spreadsheets and Python in the same term. How to grade Python is a Python fact, not a course fact.

**When you find yourself correcting the grader twice on the same point, write it down at the right tier.** That is the maintenance loop this structure exists to support.

---

## Rules That Do Not Bend

- **Student submissions and feedback never go in a git repo.** They are FERPA-protected education records and live only in the grading workspace.
- **Claude Code grades masked copies only.** Real names go to Codex, under the university license and signed in with that account, and to no other agent.
- **`roster.json` is never shared or committed.** It maps codes back to real students; it is the one file that re-identifies everything. `canvas.json` ties the same students to their Canvas ids and gets the same care.
- **The Canvas token stays in `~/.config/canvas/token`.** Not in a repo, a URL, a script, or a message.
- **Never pull over uncommitted changes.** The preflight refuses to, and so should you.

---

## Releasing a New Version

**Bump `version` in both `plugins/grading/.claude-plugin/plugin.json` and `plugins/grading/.codex-plugin/plugin.json` on every release.** Users are pinned to the version they installed, so an unchanged version string means nobody gets the change — the marketplace updates, the installed copy does not, and the only symptom is that a documented feature appears not to exist. `tests/test_manifests.py` fails if the two disagree.

Use semver against the *user's* workflow: a bump to the minor version for new capability, to the major for anything that changes what they do by hand or removes an artifact they relied on. v2.0.0 was major because `unmask` stopped producing the upload zip and CSV; v3.0.0 because Learning Suite went; v4.0.0 because feedback moved from Word documents to one text file per round, sent as Canvas comments.

After committing the bump:

```bash
python -m pytest tests
claude plugin validate .
claude plugin tag plugins/grading --push
```

`validate` checks the Claude Code marketplace manifest. `tag` creates `grading--v<version>`, refusing if `plugin.json` and the marketplace entry disagree or the tree is dirty — which is the check that would have caught this being forgotten.

Then tell people to update: one command in Codex, two and `/reload-plugins` in Claude Code.

### Why not drop the version field entirely

Claude Code falls back to the commit SHA when `plugin.json` declares no `version`, so every push would reach everyone with no bump to remember — which would make the failure above impossible.

The cost is that the install cache is then named by SHA rather than by version. The `$GT` lookup picks the newest directory with `sort -V`, which is meaningful for `2.0.0` and meaningless for a hash, and there would be no version number to ask a colleague for when something goes wrong. Explicit versions stay, and `claude plugin tag` guards the bump.

## Adding a Course

1. Create a private instructor repo beside the public content repo.
2. Add `course.yml` naming both repos, the grading workspace, and the Canvas course ([setup step 6](#6-the-canvas-token-and-the-canvas-block)).
3. Add `grading_guide.md` for course-level policy.
4. Put keys under `keys/<unit>/<topic>/`, each with a `key.md` pointing at its assignment.
5. Set the Canvas course to post grades manually.

---

## Layout

```
grading_tools/
├── .agents/plugins/marketplace.json    Codex catalog
├── .claude-plugin/marketplace.json     Claude Code catalog
├── tests/                              python -m pytest tests  (Canvas, against a fake API)
└── plugins/grading/
    ├── .codex-plugin/plugin.json
    ├── .claude-plugin/plugin.json
    └── skills/homework-grader/
        ├── SKILL.md                    workflow + grading principles
        ├── references/
        │   ├── grading_code.md          Python, notebooks, scripts
        │   └── api_reference.md         openpyxl patterns, grading results format
        └── scripts/
            ├── preflight_sync.py        verify tooling installed, repos in sync
            ├── check_deps.py            verify every tool the pipeline needs is present
            ├── canvas_pull.py           Canvas -> submissionsN/
            ├── framework.py             stamp / check the cached rubric map
            ├── anonymize.py             mask / unmask, and diff later pulls
            ├── redact_scan.py           black out the header band on scans
            ├── write_feedback.py        grading results -> feedbackN.txt
            ├── feedback_file.py         read and check the feedback file format
            ├── sync_scores.py           feedback files -> checks + scores.xlsx
            ├── canvas_push.py           scores + comments -> Canvas
            ├── canvas_api.py            Canvas client, course.yml canvas block
            └── debrief_stats.py         per-item stats for the debrief
```
