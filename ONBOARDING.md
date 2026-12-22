# Grading tool onboarding for TAs

## What the tool does

The grading tool pulls an assignment's submissions from Canvas, grades them against the course's rubric and answer key, and, once you have reviewed its work, sends each student's score and a feedback comment back to Canvas. You run it by typing short requests to Codex in a terminal window: Terminal on a Mac, PowerShell on Windows. Where a command differs between the two, both versions are given.

Every request names an assignment by its folder in the instructor repo, under `keys/`. In the examples here that is `01_head`, CE 544's Head Calculations homework, whose folder is `keys/unit1/01_head`.

A round of grading takes three requests:

1. **`grade 01_head`** — Codex pulls the submissions, grades them, and writes `feedback1.txt` in the assignment's grading folder, one block of feedback per student.
2. **You review** — read `feedback1.txt` and edit any score or sentence you disagree with.
3. **`finalize 01_head`** — Codex checks the file, updates `scores.xlsx` (a spreadsheet of every student's scores and the class averages, kept in the same folder for your reference), lists what it would send, and asks whether to send it. Type `yes` in the Codex window to send it to Canvas.

Late work and resubmissions go through the same three steps: `grade 01_head` again grades only what is new or changed, into `feedback2.txt`. Grades and comments stay hidden from students until the instructor posts them in Canvas.

## Accounts and access

Ask the instructor for these three before you install anything:

| Access | What it is for | How you get it |
| --- | --- | --- |
| GitHub: your course's instructor repo | the answer keys, which are kept private; the tool and the course content are public and need no access | send the instructor your GitHub username |
| Codex under BYU's license | the agent that does the grading; the license covers student records under FERPA | sign in with the BYU account the license covers, never a personal ChatGPT account |
| TA role in the Canvas course | the tool pulls submissions and enters grades under your Canvas account | the instructor adds you in the course's People page |

Your course's repos and grading folder:

| Course | Content repo (public) | Instructor repo (private) | Grading folder |
| --- | --- | --- | --- |
| CE 544 | `njones61/ce544` | `njones61/ce544_private` | `~/grading/ce544` |
| CE 547 | `njones61/ce547` | `njones61/ce547_private` | `~/grading/ce547` |
| CCE 270 | `byu-cce270/content` | `byu-cce270/instructor` | `~/grading/cce270` |

The examples below use CE 544. For another course, swap in its names from this table.

## Install the tools

Run these one step at a time.

**On a Mac**, in Terminal:

1. **Homebrew**, if `brew --version` says it is not installed. Its installer ends by printing a few "Next steps" commands; run them, then open a new Terminal window.

   ```bash
   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
   ```

2. **poppler, the GitHub CLI and Codex.** poppler reads and redacts scanned PDFs.

   ```bash
   brew install poppler gh
   brew install --cask codex
   ```

3. **Python packages**, for the Mac's own `python3`. If a window pops up offering to install the command line developer tools, click Install, wait for it to finish, and run the line again.

   ```bash
   python3 -m pip install openpyxl pillow pypdf requests pyyaml
   ```

**On Windows**, in PowerShell:

1. **Git, the GitHub CLI, poppler and Python.** Close PowerShell and open a new window afterward.

   ```powershell
   winget install -e --id Git.Git
   winget install -e --id GitHub.cli
   winget install -e --id oschwartz10612.Poppler
   winget install -e --id Python.Python.3.13
   ```

2. **Codex.**

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://chatgpt.com/codex/install.ps1 | iex"
   ```

3. **Python packages.**

   ```powershell
   py -m pip install openpyxl pillow pypdf requests pyyaml
   ```

**Then, on either system:**

1. **Sign in to GitHub**, so you can clone the private instructor repo. Choose GitHub.com, HTTPS, and log in with a web browser, and press Enter (yes) when it asks whether to authenticate Git with your GitHub credentials.

   ```bash
   gh auth login
   ```

2. **Sign in to Codex** with your BYU account.

   ```bash
   codex login
   ```

## Set up Codex for grading

Install the grading plugin:

```bash
codex plugin marketplace add njones61/grading_tools
codex plugin add grading@grading_tools
```

Then create a grading profile. Codex runs every command in a sandbox that, by default, can write only inside the folder you started it in and has no network. Grading writes to your `grading` folder and talks to Canvas, and this profile allows exactly that. Copy this block:

```toml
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
```

then save it with the line for your system:

```bash
# Mac
pbpaste > ~/.codex/grading.config.toml

# Windows (PowerShell)
Get-Clipboard | Set-Content -Encoding ascii "$HOME\.codex\grading.config.toml"
```

The network list allows Canvas and the hosts Canvas stores files on, and nothing else, so student work has nowhere else to go. Before doing anything outside these limits, Codex shows the command it wants to run and waits for you to choose Yes or No. At the start of each grading session it asks to fetch the course repos from GitHub; choose Yes.

If you have used Codex before and your `~/.codex/config.toml` sets `sandbox_mode` or has a `[sandbox_workspace_write]` section, delete those lines: Codex refuses a profile like this one while they are there.

## Course repos, grading folder and Canvas token

**Clone your course's two repos side by side.** The instructor repo finds the content repo by a relative path, so they must share a parent folder.

```bash
# Mac
mkdir -p ~/python_projects && cd ~/python_projects
git clone https://github.com/njones61/ce544.git
git clone https://github.com/njones61/ce544_private.git

# Windows (PowerShell)
mkdir -Force ~/python_projects; cd ~/python_projects
git clone https://github.com/njones61/ce544.git
git clone https://github.com/njones61/ce544_private.git
```

**Create the grading folder.** Student submissions, feedback and scores live here and nowhere else.

```bash
# Mac
mkdir -p ~/grading/ce544

# Windows (PowerShell)
mkdir -Force ~/grading/ce544
```

**Make a Canvas API token.** In Canvas, open Account, then Settings, and under Approved Integrations choose **+ New Access Token**. Give it a purpose such as "grading tool" and an expiry at the end of the semester. Canvas shows the token once: copy it, then save it straight from the clipboard into a file only you can read:

```bash
# Mac
mkdir -p ~/.config/canvas
pbpaste > ~/.config/canvas/token
chmod 600 ~/.config/canvas/token

# Windows (PowerShell)
mkdir -Force ~/.config/canvas
Get-Clipboard | Set-Content -NoNewline -Encoding ascii "$HOME\.config\canvas\token"
```

The token can do anything your Canvas account can, in every course you have. Keep it in that file. Never paste it into Codex, an email, a chat or a repo.

## Check your setup

The preflight checks every tool, the token file and both repos, and ends with **Ready to grade** when all is well. Run it from the instructor repo:

```bash
# Mac
cd ~/python_projects/ce544_private
GT=$(ls -d ~/.codex/plugins/cache/grading_tools/grading/*/skills/homework-grader/scripts | sort -V | tail -1)
python3 "$GT/preflight_sync.py" .

# Windows (PowerShell)
cd ~/python_projects/ce544_private
$GT = (Resolve-Path ~/.codex/plugins/cache/grading_tools/grading/*/skills/homework-grader/scripts | Select-Object -Last 1).Path
py "$GT\preflight_sync.py" .
```

Anything it lists under MISSING comes with the command that installs it. A repo marked behind needs `git pull` in that repo; one marked dirty or diverged means something there was edited, so ask the instructor before touching it. Codex runs the same check at the start of every grading session and will not grade until it passes.

## Grading an assignment

The instructor will tell you which assignment to grade. To see every assignment's name, list the folders under `keys/` in the instructor repo (`ls keys/*` on a Mac, `ls keys\*` on Windows).

1. **Start Codex in the instructor repo.**

   ```bash
   cd ~/python_projects/ce544_private
   codex --profile grading
   ```

2. **Type `grade 01_head`.** Codex first asks permission to fetch the course repos from GitHub; choose Yes. It then pulls the submissions from Canvas, grades them, and tells you where the feedback is. If Codex does not seem to know the request, type `$homework-grader grade 01_head` instead.

3. **Review the feedback.** Open `~/grading/ce544/<term>/01_head/feedback1.txt` in any text editor, such as TextEdit or Notepad (`~` is your home folder; on Windows, `C:\Users\<you>`). Each student has a block like this, and everything under the `===` line is what that student sees in Canvas:

   ```text
   === Avery, Ann (aaa11) ===
   Total: 27 / 30

   Part 1 - Head at the well: 12 / 15
     You measured head from the well screen. Measure it from the datum in B4, which gives 41.2 ft.
   Part 2 - Gradient: 15 / 15

   Good work overall. Look over the points missed above.
   ```

   Change a score or a sentence in place. If you change a score, change the Total line to match, or let finalize fix it. A line starting with `#` is a note for you and is never sent; Codex uses those to flag a judgment call worth a second look. Leave `scores.xlsx` alone, since it is rebuilt from this file.

4. **Type `finalize 01_head`.** Codex checks every block, rebuilds `scores.xlsx`, and lists each student's score with what Canvas holds now. Read the list. Codex then asks whether to send; type `yes` to send, or anything else to stop. Anything it marks BLOCKED needs fixing in the file first.

5. **Leave the grades unposted.** They reach Canvas hidden from students. The instructor decides when to post them.

**Late work and resubmissions.** Type `grade 01_head` again. Codex pulls again and grades only what is new or changed, into `feedback2.txt`, and writes `round2_summary.txt` saying who is new and whose grade is changing. Review `feedback2.txt`, then `finalize 01_head`.

**Edits after sending.** Edit the file and `finalize 01_head` again. Only what changed goes out, and a changed block replaces that student's earlier comment.

Other requests: `check 01_head` shows what finalize would find without writing anything, `pull 01_head` fetches submissions without grading, and `debrief 01_head` writes up how the class did once the scores are final.

## Rules for student data

Student submissions, feedback and scores are education records protected by FERPA.

- Keep them in `~/grading`. Never copy them into a git repo, an email or a chat.
- Leave `roster.json` and `canvas.json` where they are. They tie each student to a code and a Canvas id.
- Grade in Codex, signed in under the BYU license. Codex reads students' work under their real names, which that license covers.
- Your Canvas token stays in `~/.config/canvas/token`.
- Never take points off for lateness. Canvas applies the course's late policy when the score is entered.

**Using Claude Code instead.** The same tool runs in Claude Code, which replaces every name with a code before it reads anything and puts the names back afterward. It refuses to grade under real names. To install it, run these inside Claude Code, then add `"enabledPlugins": { "grading@grading_tools": true }` to `~/.claude/settings.json` so it works in every course repo:

```text
/plugin marketplace add njones61/grading_tools
/plugin install grading@grading_tools
```

An assignment stays with the agent that graded its first round. One started in Claude Code stays masked if Codex grades its late work; one started in Codex can move to Claude Code only by regrading the whole class.

## Updates and help

When the instructor announces a new version, update it with one command, then start Codex again:

```bash
codex plugin marketplace upgrade grading_tools
```

The full manual, including what each step does under the hood, is the [README](README.md). When something fails, send the instructor the exact message Codex or the preflight printed.
