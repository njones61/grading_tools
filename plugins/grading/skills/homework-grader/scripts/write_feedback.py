#!/usr/bin/env python3
"""Write a round's feedback file from the grader's results.

    write_feedback.py <assignment_dir> --round N [--results FILE] [--force]

Reads work/framework.json for the rubric (each item's key, label and points)
and work/grading_results<N>.json for the round's scores and wording, and writes
feedback<N>.txt at the assignment root: one block per student, in the format
feedback_file.py describes. The file is what the instructor reviews and edits,
and what finalize sends to Canvas.

Each result's `filename` names the student: a masked copy (S-XXXXXX_...)
gives a masked block, and a real-names copy (last_first_netid_...) gives a
block headed with the student's name.

An existing feedback<N>.txt holds the instructor's review edits, so it is
never overwritten without --force.
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from feedback_file import (check, header_for, parse, render_block,  # noqa: E402
                           utf8_output)

MASKED_RE = re.compile(r"^(S-[0-9A-F]{6})_")
REAL_RE = re.compile(r"^(?P<last>[^_]+)_(?P<first>[^_]+)_(?P<netid>[^_]+)_")

PREAMBLE = """\
# {name} -- round {rnd} feedback.
#
# Edit scores and wording in place. Each block, from the line after its ===
# header to the next header, is the comment that student receives in Canvas.
# Lines starting with # are notes for you and are never sent. Keep each Total
# equal to the sum of its items; finalize checks.
"""


def header_of(filename):
    m = MASKED_RE.match(filename)
    if m:
        return f"=== {m.group(1)} ==="
    m = REAL_RE.match(filename)
    if m:
        return header_for(m["last"], m["first"], m["netid"])
    return None


def main():
    utf8_output()
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("assignment_dir", type=Path)
    ap.add_argument("--round", type=int, required=True,
                    help="the round mask reported; writes feedback<N>.txt")
    ap.add_argument("--results", type=Path,
                    help="grading results (default: <dir>/work/grading_results<N>.json)")
    ap.add_argument("--force", action="store_true",
                    help="replace an existing feedback<N>.txt, review edits and all")
    args = ap.parse_args()

    adir = args.assignment_dir.expanduser().resolve()
    out = adir / f"feedback{args.round}.txt"
    if out.exists() and not args.force:
        sys.exit(f"error: {out.name} exists and may hold review edits. Pass --force to "
                 f"replace it.")
    try:
        framework = json.loads((adir / "work" / "framework.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        sys.exit(f"error: cannot read work/framework.json: {exc}")
    rubric = [(r["key"], r.get("label") or r["key"], r["max"])
              for r in framework.get("rubric") or []]
    if not rubric:
        sys.exit("error: work/framework.json has no rubric")
    results_path = (args.results or
                    adir / "work" / f"grading_results{args.round}.json").expanduser()
    try:
        results = json.loads(results_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        sys.exit(f"error: cannot read {results_path}: {exc}")

    blocks, errors, seen = {}, [], {}
    for r in results:
        name = str(r.get("filename") or "")
        header = header_of(name)
        if header is None:
            errors.append(f"{name or '(no filename)'}: not S-XXXXXX_... or "
                          f"last_first_netid_...")
            continue
        if header in seen:
            errors.append(f"{name}: a second result for the student in {seen[header]}")
            continue
        seen[header] = name
        try:
            blocks[header] = render_block(header, rubric, r)
        except ValueError as exc:
            errors.append(f"{name}: {exc}")
    if errors:
        sys.exit("error: nothing written.\n  " + "\n  ".join(errors))

    name = framework.get("assignment_name") or adir.name
    text = PREAMBLE.format(name=name, rnd=args.round)
    text += "\n" + "\n\n\n".join(blocks[h] for h in sorted(blocks)) + "\n"
    out.write_text(text, encoding="utf-8")

    labels = [(label, mx) for _, label, mx in rubric]
    flagged = [(b["who"], p) for b in parse(out) for p in [check(b, labels)] if p]
    print(f"Wrote {out.name}: {len(blocks)} student(s).")
    for who, problems in flagged:
        print(f"  {who}: " + "; ".join(problems))
    return 1 if flagged else 0


if __name__ == "__main__":
    sys.exit(main())
