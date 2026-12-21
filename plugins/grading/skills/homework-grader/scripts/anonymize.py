#!/usr/bin/env python3
"""De-identify student submissions before grading, and restore names afterward.

Implements the coded de-identification pattern FERPA contemplates at
34 CFR 99.31(b)(2): each student gets an opaque code that is *not* derived
from their name, NetID, or any other personal information, and the crosswalk
mapping codes back to students never leaves this machine.

    anonymize.py mask   <submissions_dir> [--out DIR] [--roster FILE] [--fresh]
                        [--real-names]
    anonymize.py unmask <feedback_dir>    --roster FILE [--scores FILE]

`mask` copies submissions into a working directory with student-identifying
filenames replaced by codes, scrubs names out of file formats that store
text, and writes the crosswalk. Grade the masked copies.

`mask` is incremental. Run it again against a later pull -- late work,
resubmissions -- and it reuses each returning student's existing code, hashes
every file against the previous round, and copies forward only what actually
needs grading. `ledger.json` records the per-file hashes and submission times
that make that comparison possible; unlike the crosswalk it holds no names,
so it is the file to read when you want to know what state a batch is in.
`masked/TO_GRADE.txt` lists what this round needs -- grade that, not the whole
of `masked/`, which still holds every earlier round's copies.

Rounds are numbered by the submissions folder: `submissions2` is round 2, and
is graded into `feedback2`.

`--real-names` is for grading with Codex, which the university's FERPA
agreement covers. It keeps every file's real name and content: no codes, no
scrubbing, no redaction. The copies go to `unmasked/` instead of `masked/`,
and the round logic is unchanged -- returning students are matched, files are
hashed against the previous round, and TO_GRADE.txt lists what changed. The
roster records the mode, and every later round must use the same one. It is
refused inside Claude Code, which always grades masked copies.

`--fresh` ignores an existing roster and starts the assignment over. Every
student gets a new code, so feedback and scores from the earlier rounds no
longer match anything -- it is for regrading a class from scratch, not for
recovering from a bad batch.

`unmask` renames the generated feedback documents back to real student
filenames and substitutes real names into scores.xlsx. It also writes
`round<N>_summary.txt` beside the assignment folder, naming who that round
covered and which of them already had a grade posted. It is safe to run
repeatedly: documents already restored in an earlier round are recognized and
left alone.

Nothing goes to Canvas from here. sync_scores.py and canvas_push.py send the
documents after a human has read them.

IMPORTANT LIMITS -- read the report `mask` prints:
  * Scanned PDFs and images cannot be scrubbed. A handwritten name or a
    photo of a signed page stays identifying no matter what the file is
    called. These are listed as UNSCRUBBABLE.
  * Scrubbing is best-effort text replacement. It catches a name typed into
    a spreadsheet cell or a notebook markdown cell; it will not catch a name
    embedded in a chart image or a screenshot pasted into a workbook.
  * The variants come from the roster, which holds the legal name. Common
    diminutives are covered (a roster "Thomas" catches "Tom") and accents are
    matched loosely in both directions ("Jose" finds "Jose"), but a preferred
    name that cannot be derived from the legal one -- Wei-Ling going by Cindy
    -- is beyond any table. Nothing here claims a file came out clean.
De-identification reduces exposure. It does not by itself resolve whether
sending student work to a given service is permitted -- that is a question
for your institution's registrar or FERPA officer.
"""

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import sys
import unicodedata
import zipfile
from datetime import datetime
from pathlib import Path

# last_first_netid_whatever.ext -- the names canvas_pull.py gives each file.
SUBMISSION_RE = re.compile(r"^(?P<last>[^_]+)_(?P<first>[^_]+)_(?P<netid>[^_]+)_(?P<rest>.+)$")

# Formats that are zipped XML and can have text rewritten in place.
OOXML = {".xlsx", ".xlsm", ".docx", ".pptx"}
# Formats that are JSON text.
JSON_LIKE = {".ipynb"}
# Formats whose content we cannot inspect or scrub.
OPAQUE = {".pdf", ".png", ".jpg", ".jpeg", ".heic", ".zip", ".vsd", ".vsdx"}

SKIP_NAMES = {"Icon\r", "Icon", ".DS_Store", "Thumbs.db"}


def skip(p):
    return (p.name in SKIP_NAMES or p.name.startswith("~$")
            or p.name.startswith("._") or p.name.startswith(".~lock"))


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def when(ts):
    """A file timestamp as a readable local string."""
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def load_ledger(path):
    if path.exists():
        try:
            return json.loads(path.read_text())
        except Exception:
            pass
    return {"batches": [], "students": {}}


MASKED, REAL_NAMES = "masked", "real_names"


def under_claude_code():
    """Claude Code sets CLAUDECODE in every shell it starts."""
    return bool(os.environ.get("CLAUDECODE"))


def new_code(used):
    """Opaque, random, not derived from any student attribute."""
    while True:
        code = "S-" + secrets.token_hex(3).upper()
        if code not in used:
            used.add(code)
            return code


# Diminutives, so a roster "Thomas" still catches a page that says "Tom".
# Read both ways: either side of a pair pulls in the other. Anglo-centric by
# construction and nowhere near complete -- a student whose preferred name is
# not derivable from their legal one is beyond any table, which is why the
# report never claims a file came out clean.
DIMINUTIVES = [
    ("abigail", "abby"), ("alexander", "alex"), ("alexandra", "alex"),
    ("andrew", "andy"), ("andrew", "drew"), ("anthony", "tony"),
    ("benjamin", "ben"), ("bradley", "brad"), ("catherine", "kate"),
    ("catherine", "cathy"), ("charles", "charlie"), ("charles", "chuck"),
    ("christopher", "chris"), ("daniel", "dan"), ("daniel", "danny"),
    ("david", "dave"), ("deborah", "debbie"), ("douglas", "doug"),
    ("edward", "ed"), ("edward", "eddie"), ("elizabeth", "liz"),
    ("elizabeth", "beth"), ("emily", "em"), ("frederick", "fred"),
    ("gregory", "greg"), ("jacob", "jake"), ("james", "jim"),
    ("james", "jamie"), ("jeffrey", "jeff"), ("jennifer", "jen"),
    ("jennifer", "jenny"), ("jonathan", "jon"), ("joseph", "joe"),
    ("joshua", "josh"), ("katherine", "kate"), ("katherine", "katie"),
    ("kenneth", "ken"), ("lawrence", "larry"), ("madeline", "maddie"),
    ("margaret", "maggie"), ("margaret", "peggy"), ("matthew", "matt"),
    ("megan", "meg"), ("michael", "mike"), ("nathaniel", "nate"),
    ("nicholas", "nick"), ("patricia", "pat"), ("patrick", "pat"),
    ("peter", "pete"), ("philip", "phil"), ("rebecca", "becca"),
    ("richard", "rick"), ("richard", "dick"), ("robert", "bob"),
    ("robert", "rob"), ("ronald", "ron"), ("samuel", "sam"),
    ("stephen", "steve"), ("steven", "steve"), ("susan", "sue"),
    ("theodore", "ted"), ("thomas", "tom"), ("timothy", "tim"),
    ("victoria", "vicky"), ("william", "will"), ("william", "bill"),
    ("zachary", "zach"),
    # -y forms and a few the list above skipped entirely.
    ("thomas", "tommy"), ("james", "jimmy"), ("robert", "bobby"),
    ("william", "billy"), ("john", "johnny"), ("john", "jack"),
    ("ronald", "ronnie"), ("albert", "al"), ("alfred", "al"),
    ("arthur", "art"), ("harold", "harry"), ("henry", "hank"),
    ("raymond", "ray"), ("russell", "russ"), ("stanley", "stan"),
    ("vincent", "vince"), ("walter", "walt"), ("eugene", "gene"),
    ("leonard", "len"), ("howard", "howie"), ("gabriel", "gabe"),
    ("dominic", "dom"), ("maxwell", "max"), ("oliver", "ollie"),
    ("sophia", "sophie"), ("isabella", "bella"), ("natalie", "nat"),
    ("olivia", "liv"), ("samantha", "sam"), ("cassandra", "cassie"),
    ("veronica", "roni"), ("terrence", "terry"), ("matthew", "matty"),
    ("joseph", "joey"),
]

_NICKNAMES = {}
for _a, _b in DIMINUTIVES:
    _NICKNAMES.setdefault(_a, set()).add(_b)
    _NICKNAMES.setdefault(_b, set()).add(_a)

# Two-letter names that are also ordinary English words. Scrubbing "An" out of
# a submission would replace every article on the page, so the bare token is
# left alone -- the surname still catches the full name.
SHORT_WORDS = {
    "an", "as", "at", "be", "by", "do", "go", "he", "if", "in", "is", "it",
    "me", "my", "no", "of", "on", "or", "so", "to", "up", "us", "we", "am",
}


def fold(s):
    """Strip diacritics: Jos\u00e9 -> Jose."""
    return "".join(c for c in unicodedata.normalize("NFKD", s)
                   if not unicodedata.combining(c))


WORD_RE = re.compile(r"[A-Za-z][A-Za-z\u00c0-\u024f'-]+")


def domain_words(paths):
    """Vocabulary from the assignment and background, lowercased and folded.

    Anything in this text was written by the instructor, not the student, so a
    name variant that appears in it is a word this course uses -- Wells, Head,
    Bank, Ford, Brooks. Scrubbing the bare token would replace it throughout
    the submission and hand the grader prose about "the S-7F3A2B screened at
    40 ft", which is a grading problem, not a privacy one.
    """
    words = set()
    for path in paths:
        path = Path(path)
        files = sorted(path.rglob("*.md")) if path.is_dir() else [path]
        for f in files:
            try:
                text = f.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            words |= {fold(w).lower() for w in WORD_RE.findall(text)}
    return words


def in_domain(word, domain):
    """Whether the course's own text uses this word, allowing for a plural.

    A student surnamed Wells reads an assignment that says "observation well".
    Exact matching misses that by one letter and scrubs their surname out of
    every sentence they wrote, so the obvious plural counts as the same word.
    """
    if word in domain:
        return True
    if len(word) < 4:
        return False
    for stripped in (word[:-1] if word.endswith("s") else None,
                     word[:-2] if word.endswith("es") else None):
        if stripped and stripped in domain:
            return True
    return f"{word}s" in domain or f"{word}es" in domain


def name_variants(last, first, netid, domain=frozenset()):
    """Strings worth scrubbing from file contents, longest first.

    Returns (variants, restricted): `restricted` names the bare tokens held
    back because this course's own material uses them as ordinary words. The
    full-name forms survive either way, so "Thomas Wells" is still scrubbed
    even when a bare "Wells" is not.
    """
    firsts = {first} | {n for n in _NICKNAMES.get(first.lower(), set())}
    compound, bare = set(), {last} | firsts
    for f in firsts:
        compound |= {f"{f} {last}", f"{last}, {f}", f"{f}{last}", f"{last} {f}"}

    keep, restricted = {netid}, []
    for v in compound:
        keep.add(v)
    for v in bare:
        if len(v) < 2:
            continue
        folded = fold(v).lower()
        if len(v) == 2 and folded in SHORT_WORDS:
            continue
        if in_domain(folded, domain):
            restricted.append(v)
            continue
        keep.add(v)
    keep = {v for v in keep if len(v) >= 2}
    return sorted(keep, key=len, reverse=True), sorted(set(restricted))


def _accent_classes():
    """Unaccented letter -> every letter that folds to it. 'e' -> eeeee..."""
    equiv = {}
    for cp in range(0x00C0, 0x0250):        # Latin-1 Supplement + Extended-A/B
        ch = chr(cp)
        f = fold(ch)
        if len(f) == 1 and f.isalpha() and f.lower() != ch.lower():
            equiv.setdefault(f.lower(), set()).add(ch)
    return equiv


ACCENTS = _accent_classes()


def _accent_insensitive(v):
    """Escape a variant so each letter also matches its accented forms.

    Students type their own name without the accent constantly, and the roster
    carries it -- so 'Jose' on the page has to match 'Jos\u00e9' in the crosswalk, and
    the reverse when the roster is the plain one. Folding both sides would be
    simpler, but the replacement has to land on the original text, so the
    tolerance goes into the pattern instead.
    """
    parts = []
    for ch in v:
        base = fold(ch).lower()
        alts = ACCENTS.get(base)
        if alts and ch.isalpha():
            parts.append("[" + re.escape("".join(sorted({base, ch.lower()} | alts))) + "]")
        else:
            parts.append(re.escape(ch))
    return "".join(parts)


def compile_variants(variants):
    """Word-boundary patterns, longest first.

    Bare substring matching is not safe here: 'Nora' occurs inside the OOXML
    attribute name 'mc:Ignorable', and replacing it produces invalid XML that
    Excel refuses to open. Anchor every variant to word boundaries.
    """
    out = []
    for v in variants:
        lead = r"\b" if v[0].isalnum() else ""
        tail = r"\b" if v[-1].isalnum() else ""
        out.append(re.compile(lead + _accent_insensitive(v) + tail, re.IGNORECASE))
    return out


def scrub_text(text, patterns, code):
    hits = 0
    for pat in patterns:
        text, n = pat.subn(code, text)
        hits += n
    return text, hits


# XML text nodes only -- everything between '>' and the next '<'. Never
# touches tag names or attribute values, which is where the corruption risk is.
TEXT_NODE = re.compile(r">([^<>]+)<")


def scrub_xml_part(xml, patterns, code):
    hits = 0

    def repl(m):
        nonlocal hits
        scrubbed, n = scrub_text(m.group(1), patterns, code)
        hits += n
        return f">{scrubbed}<"

    return TEXT_NODE.sub(repl, xml), hits


def scrub_ooxml(path, variants, code):
    """Rewrite an OOXML package, scrubbing identifying strings from text nodes.

    Covers cell text (sharedStrings.xml), document body text, and the
    creator / lastModifiedBy fields in docProps -- all of which are text
    nodes. Markup is left untouched.
    """
    patterns = compile_variants(variants)
    tmp = path.with_suffix(path.suffix + ".tmp")
    hits = 0
    try:
        with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename.endswith(".xml"):
                    try:
                        text = data.decode("utf-8")
                        text, n = scrub_xml_part(text, patterns, code)
                        hits += n
                        data = text.encode("utf-8")
                    except UnicodeDecodeError:
                        pass
                zout.writestr(item, data)
        tmp.replace(path)
        return hits, None
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        return 0, str(exc)


CODE_RE = re.compile(r"S-[0-9A-F]{6}")


def restore_ooxml_text(path, by_code):
    """Replace masked codes with real names inside an OOXML package's text.

    unmask renames feedback files, but a document that shows "Student: S-7F3A2B"
    in its body still reaches the student that way. This rewrites text nodes
    only -- the same narrow surface scrub_ooxml touches -- so formatting,
    formulas, and cached values all survive untouched.
    """
    tmp = path.with_suffix(path.suffix + ".tmp")
    hits = 0

    def repl(m):
        nonlocal hits
        def sub_code(cm):
            nonlocal hits
            st = by_code.get(cm.group(0))
            if not st:
                return cm.group(0)
            hits += 1
            return f"{st['first']} {st['last']} ({st['netid']})"
        return ">" + CODE_RE.sub(sub_code, m.group(1)) + "<"

    try:
        with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename.endswith(".xml"):
                    try:
                        data = TEXT_NODE.sub(repl, data.decode("utf-8")).encode("utf-8")
                    except UnicodeDecodeError:
                        pass
                zout.writestr(item, data)
        tmp.replace(path)
        return hits, None
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        return 0, str(exc)


def header_columns(ws):
    """Locate the First Name / Last Name / Net ID columns in a scores sheet.

    Returns (header_row, {field: column_index}) or (None, {}) if the sheet
    has no recognizable header row.
    """
    wanted = {"firstname": "first", "lastname": "last", "netid": "netid"}
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 10)):
        found = {}
        for cell in row:
            if not isinstance(cell.value, str):
                continue
            key = re.sub(r"[^a-z]", "", cell.value.lower())
            if key in wanted:
                found[wanted[key]] = cell.column
        if "netid" in found:
            return row[0].row, found
    return None, {}


def scrub_json(path, variants, code):
    """Scrub a notebook by walking parsed JSON, touching values but never keys."""
    patterns = compile_variants(variants)
    hits = 0

    def walk(node):
        nonlocal hits
        if isinstance(node, str):
            out, n = scrub_text(node, patterns, code)
            hits += n
            return out
        if isinstance(node, list):
            return [walk(x) for x in node]
        if isinstance(node, dict):
            return {k: walk(v) for k, v in node.items()}
        return node

    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps(walk(doc), indent=1), encoding="utf-8")
        return hits, None
    except Exception as exc:
        return 0, str(exc)


def scrub_copy(dest, variants, code, do_redact, band, errors, unscrubbable, redacted,
               withheld):
    """Scrub or redact one masked copy in place, recording what happened.

    A file whose redaction was attempted and failed is deleted rather than left
    in masked/. Copying it through would put the student's handwritten name in
    front of the grader with only a line in a report to say so, and a report
    line is not a safeguard.
    """
    ext = dest.suffix.lower()
    if ext in OOXML:
        _, err = scrub_ooxml(dest, variants, code)
        if err:
            errors.append((dest.name, err))
    elif ext in JSON_LIKE:
        _, err = scrub_json(dest, variants, code)
        if err:
            errors.append((dest.name, err))
    elif ext in OPAQUE:
        # A scan carries the name as pixels. Black out the header band
        # locally -- before anything is read, and without sending the page
        # anywhere to work out where the name is.
        status, detail = ("skipped", "redaction disabled")
        if do_redact:
            try:
                from redact_scan import redact
                status, detail = redact(dest, band_pct=band)
            except ImportError:
                status, detail = ("skipped", "redact_scan.py not importable")
            except Exception as exc:
                status, detail = ("error", str(exc))
        if status == "redacted":
            redacted.append((dest.name, detail))
        elif status == "error":
            # Could not redact. Do not hand it over.
            dest.unlink(missing_ok=True)
            withheld.append((dest.name, detail))
        else:
            # A deliberate skip: a born-digital PDF, or --no-redact. The page
            # was never going to be rasterized, and that is a documented
            # trade-off rather than a failure.
            unscrubbable.append(dest.name)
    else:
        unscrubbable.append(dest.name)


# A file needing to be graded, versus one already accounted for last round.
NEEDS_GRADING = {"new", "resubmitted", "added"}


def resolve_domain_sources(root, explicit):
    """Files whose vocabulary counts as this course's, not a student's."""
    if explicit:
        return [Path(p).expanduser() for p in explicit]

    fw = root / "work" / "framework.json"
    if not fw.exists():
        return []
    try:
        doc = json.loads(fw.read_text())
        src = doc.get("sources", {})
        repos = {k: Path(v).expanduser() for k, v in src.get("repos", {}).items()}
        out = []
        for entry in src.get("files", []):
            repo = repos.get(entry.get("repo"))
            if repo:
                out.append(repo / entry["path"])
        return out
    except Exception:
        return []


def check_redaction_stack(files, do_redact):
    """Refuse to start if this batch has scans and the tooling cannot redact them.

    A missing dependency here does not announce itself. Redaction is skipped,
    the file is copied anyway, and the run reports it in a list -- the same
    list a clean run fills with born-digital PDFs, so it reads as normal. The
    result is a submission that is de-identified in its filename and not at
    all on the page. That is worse than not running: it looks like the
    protection happened.

    So this stops before anything is written, names what is missing, and says
    how to install it.
    """
    try:
        from redact_scan import REDACTABLE_EXT, capabilities
    except ImportError:
        REDACTABLE_EXT, capabilities = None, None

    scans = [f for f in files
             if REDACTABLE_EXT is None or f.suffix.lower() in REDACTABLE_EXT]
    if not scans:
        return          # nothing here carries a name as pixels

    if capabilities is None:
        sys.exit("error: redact_scan.py could not be imported, and this batch has "
                 f"{len(scans)} file(s) that need redacting.\n"
                 "       Nothing was copied. Reinstall the plugin, or pass "
                 "--no-redact to accept unredacted scans.")

    if not do_redact:
        print(f"\n  --no-redact: {len(scans)} scan(s) will be copied through with the")
        print("  student's name still on the page. You asked for this; nothing else")
        print("  in the pipeline removes it.\n")
        return

    missing = capabilities()
    if not missing:
        return

    lines = ["error: this batch has "
             f"{len(scans)} file(s) that need redacting, and the tooling to do it",
             "       is incomplete. Nothing was copied.", ""]
    for m in missing:
        lines.append(f"       MISSING  {m['name']}")
        lines.append(f"                {m['why']}")
        lines.append(f"                {m['install']}")
        lines.append("")
    lines += [
        "       Refusing rather than continuing, because continuing looks like it",
        "       worked: the filename would be masked, the scan would be copied",
        "       unredacted, and the student's handwritten name would reach the",
        "       grader with one line in a report to say so.",
        "",
        "       Install the above and run again. To grade unredacted scans",
        "       deliberately, pass --no-redact.",
    ]
    sys.exit("\n".join(lines))


def mask(args):
    src = args.submissions_dir.expanduser().resolve()
    if not src.is_dir():
        sys.exit(f"error: no such directory: {src}")

    real = bool(getattr(args, "real_names", False))
    if real and under_claude_code():
        sys.exit("error: --real-names is for Codex, which the FERPA agreement covers.\n"
                 "       Claude Code grades masked copies: run this without --real-names.")

    out = (args.out or src.parent / ("unmasked" if real else "masked")).expanduser().resolve()
    roster_path = (args.roster or src.parent / "roster.json").expanduser().resolve()
    ledger_path = (args.ledger or src.parent / "ledger.json").expanduser().resolve()

    # An existing crosswalk means this assignment has been masked before, so
    # this is a later batch: returning students keep the codes their round-one
    # feedback and scores already carry.
    prior, ledger = {}, {"batches": [], "students": {}}
    if roster_path.exists() and not args.fresh:
        try:
            doc = json.loads(roster_path.read_text())
            prior = {s["netid"].lower(): s for s in doc.get("students", [])}
        except Exception as exc:
            sys.exit(f"error: could not read {roster_path}: {exc}")
        # Round 1 fixes the mode. Mixing them would give one assignment masked
        # copies for some students and real names for others, under two
        # naming schemes that later rounds could not match up.
        was = doc.get("mode", MASKED)
        if was == REAL_NAMES and not real:
            sys.exit("error: round 1 of this assignment kept real names (graded in "
                     "Codex).\n       Grade the later rounds in Codex with --real-names. "
                     "To grade it with\n       Claude Code instead, pass --fresh: every "
                     "student is masked and graded again.")
        if was == MASKED and real:
            sys.exit("error: round 1 of this assignment was masked, so the later rounds "
                     "stay masked.\n       Run this without --real-names.")
        ledger = load_ledger(ledger_path)
    incremental = bool(prior)

    if not incremental and out.exists() and any(out.iterdir()):
        sys.exit(f"error: {out} exists and is not empty -- remove it, pass --out, "
                 f"or run against a roster to add a later batch")
    out.mkdir(parents=True, exist_ok=True)

    files = [f for f in sorted(src.iterdir()) if f.is_file() and not skip(f)]
    if not files:
        sys.exit(f"error: no submissions found in {src}")

    if not real:
        check_redaction_stack(files, not args.no_redact)

    # The assignment and background tell us which words this course uses, so a
    # student surnamed Wells does not get "observation wells" scrubbed out of
    # their own submission. framework.json names those files; Phase 2 writes it
    # before this runs.
    domain = (frozenset() if real else
              domain_words(resolve_domain_sources(src.parent, args.domain)))

    # code -> {masked filename: record} from every earlier round.
    prior_files = {code: {rec["masked"]: rec for rec in st.get("files", [])}
                   for code, st in ledger.get("students", {}).items()}

    students = dict(prior)
    used = {s["code"] for s in prior.values()}
    unparsed, unscrubbable, redacted, errors, withheld = [], [], [], [], []
    restricted = []
    seen = {}          # code -> set of masked names in this batch
    batch = {}         # code -> list of (file, dest_name, sha, mtime, status)

    for f in files:
        m = SUBMISSION_RE.match(f.stem)
        if not m:
            unparsed.append(f.name)
            continue
        last, first, netid = m["last"], m["first"], m["netid"]
        key = netid.lower()
        is_new_student = key not in students
        if is_new_student:
            # With real names the "code" is the student's own filename prefix,
            # so every copy, and every feedback document named after one,
            # carries last_first_netid as Canvas named it.
            code = f"{last}_{first}_{netid}" if real else new_code(used)
            students[key] = {
                "code": code, "last": last, "first": first,
                "netid": netid, "files": [],
            }
        st = students[key]
        code = st["code"]
        dest_name = f"{code}_{m['rest']}{f.suffix}"
        sha = sha256_of(f)
        pf = prior_files.get(code, {})
        seen.setdefault(code, set()).add(dest_name)

        if is_new_student:
            status = "new"
        elif dest_name in pf:
            status = "unchanged" if pf[dest_name].get("sha256") == sha else "resubmitted"
        elif any(rec.get("sha256") == sha for rec in pf.values()):
            status = "renamed"
        elif not pf and (out / dest_name).exists():
            # Masked in an earlier round that predates the ledger: the masked
            # copy is the only evidence, and it cannot be hashed against the
            # source because scrubbing changed it. Take its presence as proof.
            status = "unchanged"
        else:
            status = "added"

        batch.setdefault(code, []).append(
            {"file": f, "masked": dest_name, "sha256": sha,
             "submitted": f.stat().st_mtime, "status": status})

    # A student is regraded whole. If any one file is new or changed, every
    # file they submitted goes back to the grader, so partial credit is judged
    # against the complete submission rather than the fragment that changed.
    regrade = {code for code, recs in batch.items()
               if any(r["status"] in NEEDS_GRADING for r in recs)}

    renames, to_grade = [], {}
    for code, recs in batch.items():
        st = next(s for s in students.values() if s["code"] == code)
        variants, held = ([], []) if real else name_variants(
            st["last"], st["first"], st["netid"], domain)
        if held:
            restricted.append((code, held))
        for r in recs:
            if r["status"] == "renamed":
                # Same bytes under a new name: refresh the masked copy's name
                # so the folder matches the ledger, but nothing needs regrading.
                old = next(name for name, rec in prior_files.get(code, {}).items()
                           if rec.get("sha256") == r["sha256"])
                renames.append((old, r["masked"]))
                (out / old).unlink(missing_ok=True)
            elif code not in regrade:
                continue
            shutil.copy2(r["file"], out / r["masked"])
            if not real:
                scrub_copy(out / r["masked"], variants, code, not args.no_redact,
                           args.band, errors, unscrubbable, redacted, withheld)
        # Keep the crosswalk's file list a union across rounds -- unmask reads it.
        known = {e["masked"] for e in st["files"]}
        for r in recs:
            if r["masked"] not in known:
                st["files"].append({"original": r["file"].name, "masked": r["masked"]})
        if code in regrade:
            # A withheld file was never copied, so it must not be queued --
            # the grader would go looking for something that is not there.
            gone = {name for name, _ in withheld}
            names = [r["masked"] for r in recs if r["masked"] not in gone]
            if names:
                to_grade[code] = names

    # Files this batch did not include, but earlier rounds did. A file the
    # student renamed is still here under its new name, so it is not missing.
    renamed_away = {old for old, _ in renames}
    missing = [(code, name) for code, pf in prior_files.items()
               for name in pf
               if name not in seen.get(code, set()) and name not in renamed_away]

    roster = {
        "mode": REAL_NAMES if real else MASKED,
        "source": str(src),
        "masked": str(out),
        "students": list(students.values()),
    }
    roster_path.write_text(json.dumps(roster, indent=2))
    os.chmod(roster_path, stat.S_IRUSR | stat.S_IWUSR)  # 600 -- owner only

    # The ledger carries hashes, timestamps and status but no names, so it is
    # safe to read while grading. The crosswalk stays closed.
    if src.name not in ledger["batches"]:
        ledger["batches"].append(src.name)
    # Folders pair up by number: submissions2 is graded into feedback2. One
    # number, the same meaning everywhere,
    # so the round comes from the folder's own digit rather than from the order
    # folders happened to be masked in -- masking submissions3 first must still
    # produce feedback3. A folder with no digit (the plain `submissions/` of an
    # assignment started before rounds existed) falls back to that order.
    m = re.search(r"(\d+)$", src.name)
    rnd = int(m.group(1)) if m else ledger["batches"].index(src.name) + 1
    fb_dir = f"feedback{rnd}"
    ledger["updated"] = datetime.now().isoformat(timespec="seconds")
    for code, recs in batch.items():
        entry = ledger["students"].setdefault(code, {"files": [], "status": "needs_grading"})
        by_name = {e["masked"]: e for e in entry["files"]}
        for name, _ in renames:
            by_name.pop(name, None)
        for r in recs:
            prior = by_name.get(r["masked"], {})
            rec = {
                "masked": r["masked"], "sha256": r["sha256"],
                "submitted": datetime.fromtimestamp(r["submitted"]).isoformat(timespec="seconds"),
                "batch": src.name, "round": rnd, "change": r["status"],
            }
            if r["status"] == "resubmitted" and prior.get("submitted"):
                rec["previous_submitted"] = prior["submitted"]
            elif r["status"] == "unchanged":
                # Keep the round that first graded it, not the one that saw it again.
                rec["round"] = prior.get("round", rnd)
            by_name[r["masked"]] = rec
        entry["files"] = [by_name[k] for k in sorted(by_name)]
        if code in regrade:
            entry["status"] = "needs_grading"
            entry["queued_by"] = src.name
            entry["round"] = rnd
    ledger_path.write_text(json.dumps(ledger, indent=2))

    todo = out / "TO_GRADE.txt"
    if to_grade:
        todo.write_text("\n".join(
            name for code in sorted(to_grade) for name in sorted(to_grade[code])) + "\n")
    else:
        todo.write_text("")

    # ---- report ----
    print(f"\nRound {rnd}: {'copied, real names kept,' if real else 'masked'} "
          f"{sum(len(v) for v in batch.values()) - len(withheld)} file(s) for "
          f"{len(batch)} student(s) from {src.name}/")
    print(f"  {'copies' if real else 'masked copies':<14}: {out}")
    print(f"  {'roster' if real else 'crosswalk':<14}: {roster_path}  (mode 600)")
    print(f"  {'ledger':<14}: {ledger_path}\n")

    def show(header, rows, note=None):
        if not rows:
            return
        print(f"  {header} ({len(rows)}):")
        for r in rows:
            print(f"      {r['masked']}   submitted {when(r['submitted'])}")
        if note:
            print(f"  {note}")
        print()

    def having(status, regraded=None):
        return [r for code, recs in sorted(batch.items()) for r in recs
                if r["status"] == status
                and (regraded is None or (code in regrade) == regraded)]

    show("NEW -- first submission from this student", having("new"))
    show("RESUBMITTED -- content changed since the last round", having("resubmitted"),
         "Their existing feedback document and score are now stale and are being replaced.")
    show("ADDED -- new file alongside one already graded", having("added"))
    show("UNCHANGED, REGRADED ANYWAY -- this student submitted something new, so their "
         "whole\n  submission goes back to the grader", having("unchanged", regraded=True))
    show("UNCHANGED -- already graded, not copied forward",
         having("unchanged", regraded=False))

    if renames:
        print(f"  RENAMED ({len(renames)}) -- same content, new filename:")
        for old, new in renames:
            print(f"      {old}  ->  {new}")
        print()
    if missing:
        print(f"  MISSING ({len(missing)}) -- graded earlier, absent from this pull.")
        print("  Nothing was deleted; their feedback and scores stand:")
        for code, name in sorted(missing):
            print(f"      {name}")
        print()
    if withheld:
        print(f"  WITHHELD ({len(withheld)}) -- redaction failed, so these were NOT copied")
        print("  into masked/. The student's name is still on the page, and handing the")
        print("  file over unredacted would defeat the point of masking it:")
        for n, why in withheld:
            print(f"      {n}: {why}")
        print("  Fix the file, or redact it by hand, then run this again. Grading the")
        print("  rest of the batch without them is fine -- they are simply not here.\n")
    if restricted:
        print(f"  NAME IS ALSO A COURSE WORD ({len(restricted)}) -- the bare token was left")
        print("  in place, because this assignment's own text uses it. The full name is")
        print("  still scrubbed; a lone surname on the page is not:")
        for code, held in sorted(restricted):
            print(f"      {code}: {', '.join(held)}")
        print()
    if unparsed:
        print(f"  COULD NOT PARSE ({len(unparsed)}) -- not copied, handle by hand:")
        for n in unparsed:
            print(f"      {n}")
        print()
    if redacted:
        print(f"  REDACTED ({len(redacted)}) -- header band blacked out, OCR text layer removed:")
        for n, d in redacted:
            print(f"      {n}  ({d})")
        print("  The band is geometric, not a name detector. Look at the previews in")
        print(f"  {out / 'redaction_previews'} before grading -- a name written down a")
        print("  margin or on a later page is still there.\n")
    if unscrubbable:
        print(f"  UNSCRUBBABLE ({len(unscrubbable)}) -- filename is masked, but content")
        print(f"  may still identify the student (handwriting, scans, embedded images):")
        for n in unscrubbable:
            print(f"      {n}")
        print()
    if errors:
        print(f"  ERRORS ({len(errors)}):")
        for n, e in errors:
            print(f"      {n}: {e}")
        print()

    if to_grade:
        print(f"  GRADE THESE {sum(len(v) for v in to_grade.values())} file(s) "
              f"for {len(to_grade)} student(s) -- listed in {todo}")
        print(f"  Write their feedback documents into {src.parent / fb_dir}/ -- one folder")
        print(f"  per round, so the user reads only what this round produced.")
    else:
        print("  Nothing to grade: every file in this batch was graded in an earlier round.")
    if real:
        print("  Grade the copies in unmasked/. They carry real names: grade them in Codex")
        print("  only. Do not commit the roster or the ledger to git.\n")
    else:
        print("  Grade the masked copies. Do not commit the crosswalk to git.\n")
    return 1 if (unparsed or errors or withheld) else 0


FEEDBACK_DIR = re.compile(r"^feedback[_-]?(\d+)?$")

CHANGE_SECTIONS = [
    ("new", "NEW", "first submission from this student"),
    ("resubmitted", "RESUBMITTED",
     "already graded and sent; these scores are changing"),
    ("added", "ADDED", "a new file alongside one already graded"),
]


def pretty(iso):
    """An ISO timestamp as something you would say out loud."""
    try:
        return datetime.fromisoformat(iso).strftime("%-d %b %H:%M")
    except (TypeError, ValueError):
        return iso or "unknown"


def write_round_summary(fb, by_code, rnd):
    """Say who this round covered, and which of them already had a grade posted.

    The feedback folder shows who was graded; it cannot show why. A student
    who resubmitted looks exactly like a new one there, and the difference
    matters -- their grade is already posted, so this round is a correction to
    something they have seen. Written at the assignment root rather than inside
    the feedback folder, which holds only the documents students receive.
    """
    ledger_path = fb.parent / "ledger.json"
    if not ledger_path.exists():
        return None
    try:
        ledger = json.loads(ledger_path.read_text())
    except Exception:
        return None

    # code -> its strongest change this round, and the timestamps behind it.
    found = {}
    for code, entry in ledger.get("students", {}).items():
        for rec in entry.get("files", []):
            if rec.get("round") != rnd or rec.get("change") == "unchanged":
                continue
            rank = {"new": 3, "resubmitted": 2, "added": 1}.get(rec.get("change"), 0)
            if rank > found.get(code, (0,))[0]:
                found[code] = (rank, rec)
    if not found:
        return None

    lines = [f"Round {rnd} -- graded {datetime.now().strftime('%-d %b %Y')}", ""]
    for change, heading, note in CHANGE_SECTIONS:
        rows = [(code, rec) for code, (_, rec) in sorted(found.items())
                if rec.get("change") == change]
        if not rows:
            continue
        who = []
        for code, rec in rows:
            st = by_code.get(code)
            name = (f"{st['last']}, {st['first']} ({st['netid']})" if st else code)
            when_txt = f"submitted {pretty(rec.get('submitted'))}"
            if rec.get("previous_submitted"):
                when_txt = (f"was {pretty(rec['previous_submitted'])}, "
                            f"now {pretty(rec.get('submitted'))}")
            who.append((name, when_txt))
        width = max(len(n) for n, _ in who)
        lines.append(f"{heading} ({len(who)}) -- {note}")
        lines += [f"  {n.ljust(width)}   {w}" for n, w in who]
        lines.append("")

    out = fb.parent / f"round{rnd}_summary.txt"
    out.write_text("\n".join(lines))
    return out, sum(1 for _ in found)


def unmask(args):
    roster_path = args.roster.expanduser().resolve()
    if not roster_path.exists():
        sys.exit(f"error: no crosswalk at {roster_path}")
    roster = json.loads(roster_path.read_text())

    by_code = {s["code"]: s for s in roster["students"]}
    fb = args.feedback_dir.expanduser().resolve()
    if not fb.is_dir():
        sys.exit(f"error: no such directory: {fb}")

    # Late batches mean unmask runs more than once, so the feedback folder is a
    # mix: documents restored last round already carry real names. Recognize
    # them by their NetID rather than reporting them as failures.
    known_netids = {s["netid"].lower() for s in roster["students"]}

    def already_restored(name):
        m = SUBMISSION_RE.match(Path(name).stem)
        return bool(m) and m["netid"].lower() in known_netids

    real = roster.get("mode") == REAL_NAMES
    renamed, orphans, restored_bodies, skipped = 0, [], 0, 0
    for f in ([] if real else sorted(fb.iterdir())):
        if not f.is_file() or skip(f):
            continue
        m = re.match(r"^(S-[0-9A-F]{6})_(.*)$", f.name)
        if not m:
            if already_restored(f.name):
                skipped += 1
            else:
                orphans.append(f.name)
            continue
        code, rest = m.group(1), m.group(2)
        st = by_code.get(code)
        if not st:
            orphans.append(f.name)
            continue
        new_name = f"{st['last']}_{st['first']}_{st['netid']}_{rest}"
        f = f.rename(f.with_name(new_name))
        renamed += 1
        # The code is in the document body too, not just the filename.
        if f.suffix.lower() in OOXML:
            hits, err = restore_ooxml_text(f, by_code)
            if err:
                print(f"warning: could not rewrite text in {f.name}: {err}")
            elif hits:
                restored_bodies += 1

    if real:
        print(f"\nThis assignment kept real names, so {fb.name}/ has nothing to restore.")
    else:
        print(f"\nRestored {renamed} feedback file(s) in {fb}")
    if restored_bodies:
        print(f"  and replaced the code inside {restored_bodies} document body/bodies")
    if skipped:
        print(f"  ({skipped} already carried real names from an earlier round -- left alone)")

    if args.scores and not real:
        scores = args.scores.expanduser().resolve()
        try:
            import openpyxl
            wb = openpyxl.load_workbook(scores)
            replaced, named = 0, 0
            for ws in wb.worksheets:
                _, cols = header_columns(ws)
                for row in ws.iter_rows():
                    for cell in row:
                        if not (isinstance(cell.value, str) and cell.value.strip() in by_code):
                            continue
                        st = by_code[cell.value.strip()]
                        in_netid_col = cols.get("netid") == cell.column
                        cell.value = st["netid"]
                        replaced += 1
                        # Only fill names alongside a code that sat in the Net ID
                        # column -- a code elsewhere is not a student row.
                        if in_netid_col:
                            for field in ("first", "last"):
                                col = cols.get(field)
                                if col:
                                    ws.cell(row=cell.row, column=col, value=st[field])
                                    named += 1
            # openpyxl leaves formulas without cached values; this asks Excel
            # to recompute them on open, so the totals are there to read.
            wb.calculation.fullCalcOnLoad = True
            wb.save(scores)
            msg = f"Replaced {replaced} code(s) with NetIDs in {scores.name}"
            if named:
                msg += f", and filled {named} name cell(s)"
            print(msg)

        except ImportError:
            print("warning: openpyxl not installed -- scores.xlsx left unmodified")
        except Exception as exc:
            print(f"warning: could not rewrite {scores.name}: {exc}")

    m = FEEDBACK_DIR.match(fb.name)
    rnd = int(m.group(1) or 1) if m else 1
    try:
        summary = write_round_summary(fb, by_code, rnd)
    except Exception as exc:
        summary = None
        print(f"warning: could not write the round summary: {exc}")
    if summary:
        out, n = summary
        print(f"\nWrote {out.name} -- what round {rnd} covered, and who already had "
              f"a grade posted")

    # Nothing is sent from here. Every feedback document gets read and often
    # edited before it goes out, so finalize sends what was actually approved.
    print("\nNext: review the feedback documents. Finalize then reconciles scores.xlsx")
    print("      with them and lists what it would send to Canvas:")
    print(f"      python sync_scores.py {fb.parent} --apply")
    print(f"      python canvas_push.py {fb.parent}")

    if orphans:
        print(f"\n  UNMATCHED ({len(orphans)}) -- left as-is:")
        for n in orphans:
            print(f"      {n}")
    print()
    return 1 if orphans else 0


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("mask", help="de-identify submissions before grading")
    m.add_argument("submissions_dir", type=Path)
    m.add_argument("--out", type=Path, help="where masked copies go (default: ../masked)")
    m.add_argument("--roster", type=Path, help="crosswalk path (default: ../roster.json)")
    m.add_argument("--ledger", type=Path, help="grading state (default: ../ledger.json)")
    m.add_argument("--fresh", action="store_true",
                   help="ignore an existing roster and start the assignment over")
    m.add_argument("--domain", action="append", metavar="PATH",
                   help="assignment/background markdown whose words are course "
                        "vocabulary, not names (default: whatever "
                        "work/framework.json lists)")
    m.add_argument("--band", type=float, default=6.0,
                   help="percent of page height to black out on scans (default: 6)")
    m.add_argument("--no-redact", action="store_true",
                   help="copy scans through untouched instead of redacting the header band")
    m.add_argument("--real-names", action="store_true",
                   help="Codex only: keep real names and content, into unmasked/ "
                        "(refused inside Claude Code)")
    m.set_defaults(func=mask)

    u = sub.add_parser("unmask", help="restore real names to generated feedback")
    u.add_argument("feedback_dir", type=Path)
    u.add_argument("--roster", type=Path, required=True)
    u.add_argument("--scores", type=Path, help="scores.xlsx to rewrite in place")
    u.set_defaults(func=unmask)

    args = ap.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
