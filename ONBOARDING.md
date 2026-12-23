# Grading tool onboarding for TAs

## What the tool does

The grading tool does the first pass of grading for you to check. It downloads an assignment's submissions from Canvas, grades each one against the assignment's rubric and answer key, and writes feedback for every student. After you have read and corrected that feedback, it sends each student's score and feedback to Canvas.

You run it by typing short requests to Codex, an AI assistant from OpenAI that BYU licenses. You type those requests in a terminal window: the Terminal app on a Mac, or PowerShell on Windows. Where a command differs between the two, this guide gives both.

## How the pieces fit together

Each course keeps its material in two GitHub repositories. A repository is a folder of files stored on GitHub, and during setup you copy both of your course's repositories to your computer.

- The **course repository** holds what students see: the assignments and their rubrics. It is public.
- The **instructor repository** holds the answer keys, so it is private. Inside it, every assignment has its own folder under `keys`. CE 544's Head Calculations homework, for example, is in `keys/unit1/01_head`.

You name an assignment by the last part of its folder: `01_head`. This guide uses that one as its example throughout.

Student work never goes in either repository. The tool keeps submissions, feedback and scores in a separate **grading folder** on your computer, such as `grading/ce544` inside your home folder.

Grading one assignment takes three steps:

1. **Type `grade 01_head`.** Codex downloads the submissions, grades them, and writes `feedback1.txt` in the grading folder, with one section of feedback per student.
2. **Review.** Read `feedback1.txt` and edit any score or sentence you disagree with.
3. **Type `finalize 01_head`.** Codex checks the file, updates `scores.xlsx` (a spreadsheet of every student's scores and the class averages, kept in the grading folder for your reference), lists what it would send, and asks whether to send it. Type `yes` to send it to Canvas.

Late work and resubmissions go through the same three steps: typing `grade 01_head` again grades only what is new or changed, into `feedback2.txt`. Grades and feedback stay hidden from students until the instructor releases them in Canvas.

## Accounts and access

Ask the instructor for these three before you install anything:

| Access | What it is for | How you get it |
| --- | --- | --- |
| GitHub access to your course's instructor repository | it holds the answer keys, so it is private; everything else the tool uses is public | send the instructor your GitHub username |
| Codex under BYU's license | the AI assistant that does the grading. BYU's license covers student records under FERPA, the federal student-privacy law | sign in with the BYU account the license covers, never a personal ChatGPT account |
| TA role in the Canvas course | the tool downloads submissions and enters grades under your Canvas account | the instructor adds you on the course's People page |

Your course's repositories and grading folder:

| Course | Course repository (public) | Instructor repository (private) | Grading folder |
| --- | --- | --- | --- |
| CE 544 | `njones61/ce544` | `njones61/ce544_private` | `~/grading/ce544` |
| CE 547 | `njones61/ce547` | `njones61/ce547_private` | `~/grading/ce547` |
| CCE 270 | `byu-cce270/content` | `byu-cce270/instructor` | `~/grading/cce270` |

During setup you will also make your own **Canvas API key**, which lets the tool use Canvas as you; the steps are under [Course repositories, grading folder and Canvas API key](#course-repositories-grading-folder-and-canvas-api-key).

`~` stands for your home folder (on Windows, `C:\Users\<you>`). The examples below use CE 544; for another course, swap in its names from this table.

## Install the tools

Run these one step at a time.

**On a Mac**, in Terminal:

1. **Homebrew**, the Mac's package installer, if `brew --version` says it is not installed. Its installer ends by printing a few "Next steps" commands; run them, then open a new Terminal window.

   ```bash
   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
   ```

2. **poppler, the GitHub command-line tool, and Codex.** poppler lets the tool read scanned PDFs and black out names on them; the GitHub tool signs you in to GitHub.

   ```bash
   brew install poppler gh
   brew install --cask codex
   ```

3. **Python packages**, which the tool's scripts need. If a window pops up offering to install the command line developer tools, click Install, wait for it to finish, and run the line again.

   ```bash
   python3 -m pip install openpyxl pillow pypdf requests pyyaml
   ```

**On Windows**, in PowerShell:

1. **Git, the GitHub command-line tool, poppler, and Python**, using winget, the installer built into Windows. Close PowerShell and open a new window afterward.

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

3. **Python packages**, which the tool's scripts need.

   ```powershell
   py -m pip install openpyxl pillow pypdf requests pyyaml
   ```

**Then, on either system:**

1. **Sign in to GitHub**, so you can copy the private instructor repository. Choose GitHub.com, HTTPS, and log in with a web browser, and press Enter (yes) when it asks whether to authenticate Git with your GitHub credentials.

   ```bash
   gh auth login
   ```

2. **Sign in to Codex** with your BYU account.

   ```bash
   codex login
   ```

## Set up Codex for grading

Add the grading tool to Codex:

```bash
codex plugin marketplace add njones61/grading_tools
codex plugin add grading@grading_tools
```

Then create a grading profile, a small settings file. To protect your computer, Codex normally cannot change files outside the folder you start it in, and cannot reach the internet. Grading has to write to your grading folder and talk to Canvas, and this profile allows those two things and nothing more. Copy this block:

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

Copy it as written. `~` means your home folder, and `~/grading` is where the tool keeps every course's grading files. (To share that folder with other graders through OneDrive, see the end of the next section.) Then save it with the line for your system:

```bash
# Mac
pbpaste > ~/.codex/grading.config.toml

# Windows (PowerShell)
Get-Clipboard | Set-Content -Encoding ascii "$HOME\.codex\grading.config.toml"
```

The only internet addresses it allows belong to Canvas, so student work cannot be sent anywhere else. For anything outside these limits, Codex shows the command it wants to run and waits for you to choose Yes or No. Each time you start grading, it asks to download the latest version of your course's repositories from GitHub; choose Yes.

If you have used Codex before and your `~/.codex/config.toml` file contains a `sandbox_mode` line or a `[sandbox_workspace_write]` section, delete them: Codex will not use this profile while they are there.

## Course repositories, grading folder and Canvas API key

**Copy your course's two repositories to your computer.** Put them in the same folder, side by side, which is where the tool looks for them.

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

**Sharing a grading folder through OneDrive (optional).** Graders can share one grading folder, so everyone sees the same submissions, feedback and scores. One person creates a `grading` folder in OneDrive and shares it with the others, and each person adds it to their own OneDrive ("Add shortcut to My files"). Then each person, instead of creating `~/grading` as above (delete it first if you already made it empty), links it to the shared folder:

```bash
# Mac: type "ln -s ", drag the shared folder from Finder into Terminal, type " ~/grading", press Return
ln -s <shared folder> ~/grading
readlink ~/grading

# Windows (PowerShell)
New-Item -ItemType Junction -Path "$HOME\grading" -Target "<shared folder>"
(Get-Item ~/grading).Target
```

The second line prints the shared folder's full location. Codex will not write through a link, so open your grading profile (`open -e ~/.codex/grading.config.toml` on a Mac, `notepad $HOME\.codex\grading.config.toml` on Windows) and replace `"~/grading"` with that location in quotes, written with forward slashes (`/`) even on Windows.

Only one person should grade or finalize a given assignment at a time, and OneDrive should finish syncing before the next person starts on it. Two people working on the same assignment at once can overwrite each other's files.

**Make a Canvas API key**, a long password-like code that lets the tool use Canvas as you. Canvas calls it an access token. In Canvas, open Account, then Settings, and under Approved Integrations choose **+ New Access Token**. Give it a purpose such as "grading tool" and an expiry at the end of the semester. Canvas shows the key only once: copy it, then save it straight from the clipboard into a file only you can read. The tool reads the key from this file and nowhere else. If you already have a key from Canvas and still have the key itself, you can save that one here instead of making a new one.

```bash
# Mac
mkdir -p ~/.config/canvas
pbpaste > ~/.config/canvas/token
chmod 600 ~/.config/canvas/token

# Windows (PowerShell)
mkdir -Force ~/.config/canvas
Get-Clipboard | Set-Content -NoNewline -Encoding ascii "$HOME\.config\canvas\token"
```

The key can do anything your Canvas account can, in every course you have. Keep it in that file. Never paste it into Codex, an email, a chat or a repository.

## Check your setup

This check looks for every tool, the API key file and both repositories, and ends with **Ready to grade** when all is well. Run it from the instructor repository's folder:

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

Anything it lists under MISSING comes with the command that installs it. If it says a repository is **behind**, GitHub has a newer version: run `git pull` in that repository's folder. If it says **dirty** or **diverged**, files in that folder were changed on your computer; ask the instructor before doing anything about it. Codex runs the same check every time you ask it to grade, and will not grade until it passes.

## Grading an assignment

The instructor will tell you which assignment to grade. To see the names of all of them, list the folders under `keys` in the instructor repository (`ls keys/*` on a Mac, `ls keys\*` on Windows).

1. **Start Codex in the instructor repository's folder**, using the grading profile.

   ```bash
   cd ~/python_projects/ce544_private
   codex --profile grading
   ```

2. **Type `grade 01_head`.** Codex first asks permission to download the latest course repositories from GitHub; choose Yes. It then downloads the submissions from Canvas, grades them, and tells you where the feedback is. If Codex does not seem to understand the request, type `$homework-grader grade 01_head` instead.

3. **Review the feedback.** Open `~/grading/ce544/<semester>/01_head/feedback1.txt` in any text editor, such as TextEdit or Notepad. `<semester>` is a folder the tool names after the Canvas term, such as `2027-winter`. Each student has a section like this, and everything below the `===` line is what that student sees in Canvas:

   ```text
   === Avery, Ann (aaa11) ===
   Total: 27 / 30

   Part 1 - Head at the well: 12 / 15
     You measured head from the well screen. Measure it from the datum in B4, which gives 41.2 ft.
   Part 2 - Gradient: 15 / 15

   Good work overall. Look over the points missed above.
   ```

   Change a score or a sentence in place. If you change a score, change the Total line to match, or let finalize fix it. A line starting with `#` is a note for you and is never sent; Codex uses those to flag a judgment call worth a second look. Leave `scores.xlsx` alone, since it is rebuilt from this file.

4. **Type `finalize 01_head`.** Codex checks every student's section, rebuilds `scores.xlsx`, and lists each student's score next to what Canvas holds now. Read the list. Codex then asks whether to send; type `yes` to send, or anything else to stop. A student marked BLOCKED has a problem in their section that needs fixing first.

5. **Leave the grades unreleased.** They reach Canvas hidden from students. The instructor decides when to release them.

**Late homework and resubmissions.** Students can keep submitting after the due date until the assignment closes in Canvas. When the instructor asks you to grade what came in late, type `grade 01_head` again. Codex downloads the whole class again but grades only students whose work is new or changed. Their feedback goes in a new file, `feedback2.txt` (then `feedback3.txt`, and so on), so you only review those students. Codex also writes `round2_summary.txt`, listing who submitted for the first time and who resubmitted after already being graded. Review `feedback2.txt`, then type `finalize 01_head`; only those students are sent.

Grade late work exactly as you would on-time work, with no deduction for lateness. Canvas applies the course's late penalty itself when the score arrives, so a late student sees a lower score in the gradebook than the Total in their feedback. The list `finalize` shows marks each late student with how late they were.

**Edits after sending.** Edit the file and type `finalize 01_head` again. Only what changed goes out, and a changed section replaces that student's earlier feedback in Canvas.

Other requests: `check 01_head` shows what finalize would find without changing anything, `pull 01_head` downloads submissions without grading them, and `debrief 01_head` writes up how the class did once the scores are final.

## Rules for student data

Student submissions, feedback and scores are protected by FERPA.

- Keep them in your grading folder. Never copy them into a repository, an email or a chat.
- Leave `roster.json` and `canvas.json` in the grading folder alone. The tool uses them to match students to their Canvas records.
- Grade in Codex, signed in under the BYU license, which covers Codex reading students' work under their real names.
- Your Canvas API key stays in its file.
- Never take points off for lateness. Canvas applies the late penalty itself.

**Using Claude Code instead.** The same tool runs in Claude Code, Anthropic's AI assistant. There it replaces every student's name with a code before reading any work, and puts the names back afterward. To add it to Claude Code, type these inside Claude Code, then add `"enabledPlugins": { "grading@grading_tools": true }` to the file `~/.claude/settings.json`:

```text
/plugin marketplace add njones61/grading_tools
/plugin install grading@grading_tools
```

An assignment keeps the way its first round was graded. One started in Claude Code keeps using codes even when Codex grades its late work, and one started in Codex can move to Claude Code only by regrading the whole class.

## Updates and help

When the instructor announces a new version, update with one command, then start Codex again:

```bash
codex plugin marketplace upgrade grading_tools
```

The full manual, including what each step does behind the scenes, is the [README](README.md). When something fails, send the instructor the exact message Codex or the setup check printed.
