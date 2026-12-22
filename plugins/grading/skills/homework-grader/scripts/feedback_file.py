#!/usr/bin/env python3
"""Read, check and write the feedback file: one plain-text file per round.

Each round's feedback lives in one file at the assignment root,
feedback<N>.txt, holding one block per student:

    === Avery, Ann (aaa11) ===
    Total: 27 / 30

    Part 1 - Head at the well: 12 / 15
      You measured head from the well screen. Measure it from the datum in B4,
      which gives 41.2 ft.
    Part 2 - Gradient: 15 / 15

    Other feedback
      Part 2: =AVERAGE(C8:C10) picks up a row inserted later; C8,C9,C10 does not.

    Good work overall.

The `===` line says whose block it is: a masked code (`=== S-7F3A2B ===`)
until unmask restores it, or `Last, First (netid)`. Everything after it is the
comment the student receives, except lines beginning with `#`, which are notes
for the reviewer and are never sent. Lines before the first block are a
preamble for the reviewer and are never sent either.

Each score appears once, on its item line, with the explanation indented
beneath it. The only number that can disagree after a hand edit is the Total
line, which must equal the sum of the items.

Item lines start at the left margin and end in `earned / possible`; indented
lines belong to the item above them. A line reading `Other feedback` ends the
scored items: nothing after it is read as a score.
"""

import re
import sys
from pathlib import Path

HEADER_RE = re.compile(r"^===\s*(?P<who>.+?)\s*===\s*$")
CODE_RE = re.compile(r"^S-[0-9A-F]{6}$")
NAMED_RE = re.compile(r"^(?P<last>[^,]+?)\s*,\s*(?P<first>.+?)\s*\((?P<netid>[^()\s]+)\)$")
NUM = r"-?\d+(?:\.\d+)?"
TOTAL_RE = re.compile(rf"^Total:\s*(?P<earned>{NUM})\s*/\s*(?P<possible>{NUM})\s*$", re.I)
ITEM_RE = re.compile(rf"^(?P<label>\S.*?):\s*(?P<earned>{NUM})\s*/\s*(?P<possible>{NUM})\s*$")
OTHER_RE = re.compile(r"^other feedback\s*:?\s*$", re.I)

# feedback1.txt, feedback2.txt, ... A bare feedback.txt is round 1.
ROUND_FILE = re.compile(r"^feedback[_-]?(\d+)?\.txt$")


def utf8_output():
    """Print in UTF-8 even where the console is set to something else.

    Windows gives a piped stdout -- which is what Codex reads -- its legacy
    code page, and printing a name like Nguyễn there raises an error partway
    through a report. Elsewhere the streams are UTF-8 already and this does
    nothing.
    """
    for stream in (sys.stdout, sys.stderr):
        enc = (getattr(stream, "encoding", None) or "utf-8").lower().replace("-", "")
        if enc != "utf8" and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def num(text):
    v = float(text)
    return int(v) if v.is_integer() else v


def fmt(v):
    """A score as written in the file: 12, 12.5, never 12.0."""
    if v is None:
        return "?"
    v = float(v)
    return str(int(v)) if v.is_integer() else f"{v:g}"


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def round_files(root):
    """Every feedback file for this assignment, oldest round first."""
    out = []
    for f in sorted(Path(root).iterdir()):
        m = ROUND_FILE.match(f.name)
        if m and f.is_file():
            out.append((int(m.group(1) or 1), f))
    return sorted(out)


def round_of(path):
    m = ROUND_FILE.match(Path(path).name)
    return int(m.group(1) or 1) if m else 1


def identity(who):
    """(code, last, first, netid) from a block header's text."""
    if CODE_RE.match(who):
        return who, None, None, None
    m = NAMED_RE.match(who)
    if m:
        return None, m["last"], m["first"], m["netid"]
    return None, None, None, None


def header_for(last, first, netid):
    return f"=== {last}, {first} ({netid}) ==="


def parse(path):
    """Every block in a feedback file, in order. Never raises on content."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    blocks, cur = [], None
    for i, line in enumerate(lines):
        m = HEADER_RE.match(line)
        if m:
            cur = {"who": m["who"], "line": i, "body": []}
            cur["code"], cur["last"], cur["first"], cur["netid"] = identity(m["who"])
            blocks.append(cur)
            continue
        if cur is not None:
            cur["body"].append((i, line))
    for b in blocks:
        _read_block(b)
    return blocks


def _read_block(b):
    b["total"], b["total_line"], b["items"] = None, None, []
    scoring, item = True, None
    for i, line in b["body"]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if line[:1].isspace():
            if item is not None:
                item["explained"] = True
            continue
        item = None
        if OTHER_RE.match(stripped):
            scoring = False
            continue
        m = TOTAL_RE.match(stripped)
        if m and b["total"] is None:
            b["total"] = (num(m["earned"]), num(m["possible"]))
            b["total_line"] = i
            continue
        m = ITEM_RE.match(line.rstrip())
        if scoring and m:
            item = {"label": m["label"].strip(), "earned": num(m["earned"]),
                    "possible": num(m["possible"]), "explained": False, "line": i}
            b["items"].append(item)
    b["earned"] = sum(it["earned"] for it in b["items"])
    b["possible"] = sum(it["possible"] for it in b["items"])
    b["comment"] = comment_text(b)


def comment_text(b):
    """What the student receives: the block without its header or # notes."""
    kept = [line.rstrip() for _, line in b["body"] if not line.strip().startswith("#")]
    while kept and not kept[0].strip():
        kept.pop(0)
    while kept and not kept[-1].strip():
        kept.pop()
    return "\n".join(kept)


def rubric_from(framework):
    """[(label, max)] from framework.json's rubric, or None without one."""
    items = (framework or {}).get("rubric") or []
    out = [(str(r.get("label") or r.get("key")), r.get("max")) for r in items]
    return out or None


def check(b, rubric=None):
    """Ways a block can be wrong, as plain sentences. Empty when it is sound."""
    problems = []
    if not b["items"]:
        return ["no scored items (lines like 'Part 1 - Label: 12 / 15')"]
    for it in b["items"]:
        if it["earned"] > it["possible"]:
            problems.append(f"'{it['label']}' gives {fmt(it['earned'])} of "
                            f"{fmt(it['possible'])}")
        elif it["earned"] < 0:
            problems.append(f"'{it['label']}' is negative")
        elif it["earned"] < it["possible"] and not it["explained"]:
            problems.append(f"'{it['label']}' loses points with no explanation under it")
    if b["total"] is None:
        problems.append("no 'Total: X / Y' line")
    else:
        earned, possible = b["total"]
        if earned != b["earned"]:
            problems.append(f"Total says {fmt(earned)}, the items add up to "
                            f"{fmt(b['earned'])}")
        if possible != b["possible"]:
            problems.append(f"Total is out of {fmt(possible)}, the items out of "
                            f"{fmt(b['possible'])}")
    if rubric:
        have = [(norm(it["label"]), it["possible"]) for it in b["items"]]
        want = [(norm(label), mx) for label, mx in rubric]
        if [h for h, _ in have] != [w for w, _ in want]:
            problems.append("the items are not the rubric's: expected "
                            + "; ".join(label for label, _ in rubric))
        else:
            for it, (label, mx) in zip(b["items"], rubric):
                if mx is not None and float(it["possible"]) != float(mx):
                    problems.append(f"'{it['label']}' is out of {fmt(it['possible'])}, "
                                    f"the rubric says {fmt(mx)}")
    return problems


def fix_totals(path, blocks):
    """Rewrite each given block's Total line from its items. Returns how many."""
    lines = Path(path).read_text(encoding="utf-8").split("\n")
    changed = 0
    for b in blocks:
        i = b.get("total_line")
        if i is None:
            continue
        want = f"Total: {fmt(b['earned'])} / {fmt(b['possible'])}"
        if lines[i].strip() != want:
            lines[i] = want
            changed += 1
    if changed:
        Path(path).write_text("\n".join(lines), encoding="utf-8")
    return changed


def encouragement(earned, possible):
    pct = earned / possible if possible else 0
    if pct >= 0.9:
        return "Excellent work."
    if pct >= 0.8:
        return "Good work overall. Look over the points missed above."
    if pct >= 0.7:
        return ("You made a good effort. Read the points missed above, and come to "
                "office hours if any of it is unclear.")
    return ("Please review the assignment instructions and the reading for the parts "
            "above, and come to office hours for help.")


def render_block(header, rubric_items, result):
    """One student's block from a grading result.

    rubric_items is [(key, label, max)]; result is one entry of
    grading_results.json: scores, feedback, suggestions, notes keyed by rubric
    key. Raises ValueError if the scores do not cover the rubric.
    """
    scores = result.get("scores") or {}
    keys = [k for k, _, _ in rubric_items]
    missing = [k for k in keys if k not in scores]
    extra = [k for k in scores if k not in keys]
    if missing or extra:
        raise ValueError(f"scores do not match the rubric (missing {missing}, "
                         f"unknown {extra})")
    earned = sum(float(scores[k]) for k in keys)
    possible = sum(float(mx) for _, _, mx in rubric_items)
    out = [header, f"Total: {fmt(earned)} / {fmt(possible)}", ""]
    feedback = result.get("feedback") or {}
    for key, label, mx in rubric_items:
        out.append(f"{label}: {fmt(scores[key])} / {fmt(mx)}")
        if float(scores[key]) < float(mx):
            out += [f"  {line}" for line in feedback.get(key) or []]
    suggestions = result.get("suggestions") or {}
    notes = result.get("notes") or []
    other = [f"  {label}: {s}" for key, label, mx in rubric_items
             for s in (suggestions.get(key) or []) if float(scores[key]) >= float(mx)]
    other += [f"  {n}" for n in notes]
    if other:
        out += ["", "Other feedback"] + other
    out += ["", result.get("encouragement") or encouragement(earned, possible)]
    return "\n".join(out)
