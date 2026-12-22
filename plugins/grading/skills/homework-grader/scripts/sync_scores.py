#!/usr/bin/env python3
"""Check the feedback files and build scores.xlsx from them.

    sync_scores.py <assignment_dir> [--apply] [--fix-totals]

The feedback files (feedback1.txt, feedback2.txt, ...) are what students
receive, so the numbers in them are the scores of record. This reads every
round's file, checks each student's block, and with --apply writes
scores.xlsx from scratch: one row per student, their latest round's scores,
=SUM() totals, the statistics rows and the formatting. The workbook is a view
of the feedback files and is rebuilt every time; an edit made in it is lost.
Edit the feedback file instead.

A block is checked against itself and against the rubric in
work/framework.json:
  * the Total line equals the sum of the items
  * no item gives more than its points, or loses points without an
    explanation under it
  * the items are the rubric's, in its order, out of its points
--fix-totals rewrites any wrong Total line from the items.

When a student appears in two rounds -- they resubmitted -- the later block
is the score, and the earlier one is reported as superseded.

Runs on masked or restored feedback: a masked block puts its S-XXXXXX code in
the Net ID column and leaves the names empty until unmask has run.
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from feedback_file import (check, fix_totals, fmt, norm, parse,  # noqa: E402
                           round_files, rubric_from, utf8_output)

NON_STUDENT = re.compile(r"^(max\s*points?|average|median|std|count|total)\b", re.I)

FIRST_STUDENT_ROW = 5


def num(text):
    """Parse a cell's number, or None if it isn't one."""
    try:
        v = float(str(text).strip())
    except (TypeError, ValueError):
        return None
    return int(v) if v.is_integer() else v


def load_framework(adir):
    try:
        return json.loads((adir / "work" / "framework.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def key_of(b):
    return b["code"] or (b["netid"] or "").lower() or None


def collect(adir, rubric, fix=False):
    """Read every round's file.

    Returns (rounds, latest, problems, superseded, unknown, same_round), where
    latest maps each student to (round, block, file) for their newest block.
    """
    rounds = round_files(adir)
    latest, problems, superseded, unknown, same_round = {}, [], [], [], []
    for rnd, path in rounds:
        blocks = parse(path)
        if fix:
            wrong = [b for b in blocks if b["total"] is not None
                     and b["total"] != (b["earned"], b["possible"])]
            if wrong and fix_totals(path, wrong):
                blocks = parse(path)
        seen = set()
        for b in blocks:
            key = key_of(b)
            if key is None:
                unknown.append((path.name, b["who"]))
                continue
            if key in seen:
                same_round.append((path.name, b["who"]))
                continue
            seen.add(key)
            p = check(b, rubric)
            if p:
                problems.append((path.name, b["who"], p))
            if key in latest:
                superseded.append((b["who"], latest[key][2].name, path.name))
            latest[key] = (rnd, b, path)
    return rounds, latest, problems, superseded, unknown, same_round


def short_label(label):
    """'Part 1 - Head at the well' -> 'Part 1', for a column header."""
    head = re.split(r"\s+[-\u2013\u2014]\s+", label, maxsplit=1)[0].strip()
    return head or label


def build_workbook(path, framework, rubric_labels, students):
    """Write scores.xlsx. students: [(first, last, netid_or_code, [scores], round)]."""
    import openpyxl
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter as col_letter

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Scores"
    ws.sheet_view.showGridLines = False

    arial = Font(name="Arial", size=11)
    bold = Font(name="Arial", size=11, bold=True)
    white_bold = Font(name="Arial", size=11, bold=True, color="FFFFFF")
    thin = Side(style="thin", color="999999")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)

    def fill(color):
        return PatternFill(start_color=color, end_color=color, fill_type="solid")

    labels = [label for label, _ in rubric_labels]
    maxes = [mx for _, mx in rubric_labels]
    first_item = 4
    total_col = first_item + len(labels)
    round_col = total_col + 1

    title = " -- ".join(x for x in (framework.get("course"), framework.get("assignment_name"))
                        if x) or Path(path).parent.name
    ws.cell(1, 1, title).font = Font(name="Arial", size=14, bold=True)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=round_col)

    headers = (["First Name", "Last Name", "Net ID"] + [short_label(x) for x in labels]
               + ["Total", "Round"])
    for c, h in enumerate(headers, 1):
        cell = ws.cell(3, c, h)
        cell.font, cell.fill, cell.alignment, cell.border = (
            white_bold, fill("2E4057"), center, border)

    ws.cell(4, 3, "Max Points")
    for i, mx in enumerate(maxes):
        ws.cell(4, first_item + i, mx)
    ws.cell(4, total_col, f"=SUM({col_letter(first_item)}4:{col_letter(total_col - 1)}4)")
    for c in range(1, round_col + 1):
        cell = ws.cell(4, c)
        cell.font, cell.fill, cell.border = bold, fill("FFF9C4"), border
        if c >= first_item:
            cell.alignment = center

    r = FIRST_STUDENT_ROW
    for first, last, ident, scores, rnd in students:
        for c, v in enumerate([first, last, ident] + list(scores), 1):
            ws.cell(r, c, v)
        ws.cell(r, total_col,
                f"=SUM({col_letter(first_item)}{r}:{col_letter(total_col - 1)}{r})")
        ws.cell(r, round_col, rnd)
        for c in range(1, round_col + 1):
            cell = ws.cell(r, c)
            cell.font, cell.border = arial, border
            if c >= first_item:
                cell.alignment = center
        ws.cell(r, total_col).font = bold
        r += 1
    last_row = max(FIRST_STUDENT_ROW, r - 1)

    stats = r + 1
    for label, number_format, row in (("Average (points)", "0.0", stats),
                                      ("Average (%)", '0.0"%"', stats + 1)):
        ws.cell(row, 3, label)
        for c in range(first_item, total_col + 1):
            col = col_letter(c)
            rng = f"{col}{FIRST_STUDENT_ROW}:{col}{last_row}"
            formula = f"=AVERAGE({rng})" if row == stats else f"=AVERAGE({rng})/{col}4*100"
            ws.cell(row, c, formula).number_format = number_format
        for c in range(1, round_col + 1):
            cell = ws.cell(row, c)
            cell.font, cell.fill, cell.border = bold, fill("BBDEFB"), border
            if c >= first_item:
                cell.alignment = center

    if students:
        red_font = Font(name="Arial", size=11, color="CC0000", bold=True)
        for c in range(first_item, total_col + 1):
            col = col_letter(c)
            rng = f"{col}{FIRST_STUDENT_ROW}:{col}{last_row}"
            ws.conditional_formatting.add(rng, CellIsRule(
                operator="lessThan", formula=[f"${col}$4"], fill=fill("FFCDD2"),
                font=red_font))
            ws.conditional_formatting.add(rng, CellIsRule(
                operator="greaterThanOrEqual", formula=[f"${col}$4"], fill=fill("C8E6C9")))

    for c, width in ((1, 14), (2, 16), (3, 12)):
        ws.column_dimensions[col_letter(c)].width = width
    for c in range(first_item, total_col):
        ws.column_dimensions[col_letter(c)].width = 12
    ws.column_dimensions[col_letter(total_col)].width = 10
    ws.column_dimensions[col_letter(round_col)].width = 8
    ws.row_dimensions[3].height = 32
    ws.freeze_panes = ws.cell(FIRST_STUDENT_ROW, first_item)

    # Excel computes the formulas when the file opens. Nothing in the pipeline
    # reads those computed values: it sums the rubric cells itself.
    wb.calculation.fullCalcOnLoad = True
    wb.save(path)


def load_scores(path, data_only=False):
    """Index scores.xlsx by identity. Returns (workbook, sheet, layout).

    Used by debrief_stats.py, and to say what a rebuild changed.
    """
    import openpyxl

    wb = openpyxl.load_workbook(path, data_only=data_only)
    ws = wb.active

    header_row = netid_col = total_col = None
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 10)):
        found = {}
        for cell in row:
            key = norm(cell.value)
            if key == "netid":
                found["netid"] = cell.column
            elif key == "total":
                found["total"] = cell.column
        if "netid" in found:
            header_row, netid_col = row[0].row, found["netid"]
            total_col = found.get("total")
            break
    if not header_row:
        raise ValueError(f"no 'Net ID' column in the first 10 rows of {Path(path).name}")

    rubric_cols = []
    if total_col:
        for col in range(netid_col + 1, total_col):
            label = ws.cell(header_row, col).value
            if label:
                rubric_cols.append((col, str(label).strip()))

    rows = {}
    for r in range(header_row + 1, ws.max_row + 1):
        key = ws.cell(r, netid_col).value
        if key is None or not str(key).strip():
            continue
        key = str(key).strip()
        if NON_STUDENT.match(key):
            continue
        rows[key] = r

    return wb, ws, {"header_row": header_row, "netid_col": netid_col,
                    "total_col": total_col, "rubric_cols": rubric_cols, "rows": rows}


def previous_scores(path):
    """identity -> [rubric scores] from the scores.xlsx this run replaces."""
    if not path.is_file():
        return {}
    try:
        _, ws, layout = load_scores(path)
    except Exception:
        return {}
    return {k.lower(): [num(ws.cell(r, c).value) for c, _ in layout["rubric_cols"]]
            for k, r in layout["rows"].items()}


def main():
    utf8_output()
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("assignment_dir", type=Path)
    ap.add_argument("--apply", action="store_true", help="write scores.xlsx")
    ap.add_argument("--fix-totals", action="store_true",
                    help="rewrite each wrong Total line from the items above it")
    args = ap.parse_args()

    adir = args.assignment_dir.expanduser().resolve()
    framework = load_framework(adir)
    rubric = rubric_from(framework)
    rounds, latest, problems, superseded, unknown, same_round = collect(
        adir, rubric, fix=args.fix_totals)
    if not rounds:
        sys.exit(f"error: no feedback<N>.txt under {adir}")

    print(f"\n{len(latest)} student(s) in {', '.join(p.name for _, p in rounds)}")
    if not rubric:
        print("  (no rubric in work/framework.json: items are checked against each "
              "other only)")
    print()

    if superseded:
        print(f"  SUPERSEDED ({len(superseded)}) -- graded again in a later round; the "
              f"later block is the score:")
        for who, old, new in superseded:
            print(f"      {who}: {old} -> {new}")
        print()
    if unknown:
        print(f"  UNRECOGNIZED HEADER ({len(unknown)}) -- neither '=== S-XXXXXX ===' nor "
              f"'=== Last, First (netid) ===':")
        for name, who in unknown:
            print(f"      {name}: {who}")
        print()
    if same_round:
        print(f"  TWO BLOCKS FOR ONE STUDENT ({len(same_round)}) -- only the first is "
              f"read; merge them by hand:")
        for name, who in same_round:
            print(f"      {name}: {who}")
        print()
    if problems:
        print(f"  NEEDS FIXING ({len(problems)}) -- not sent to Canvas until fixed:")
        for name, who, ps in problems:
            print(f"      {who}  ({name})")
            for p in ps:
                print(f"          {p}")
        if any("Total says" in p for _, _, ps in problems for p in ps):
            print("  --fix-totals rewrites a wrong Total line from the items above it.")
        print()
    if not (problems or unknown or same_round):
        print("  Every block is consistent.\n")

    if rubric:
        labels = rubric
    else:
        first = next(iter(latest.values()), None)
        labels = ([(it["label"], it["possible"]) for it in first[1]["items"]]
                  if first else [])
    rows = []
    for rnd, b, _ in latest.values():
        by_label = {norm(it["label"]): it["earned"] for it in b["items"]}
        scores = [by_label.get(norm(label)) for label, _ in labels]
        rows.append((b["first"], b["last"], b["code"] or b["netid"], scores, rnd))
    rows.sort(key=lambda row: str(row[2]).lower())

    out = adir / "scores.xlsx"
    before = previous_scores(out)
    moved = []
    for _, _, ident, scores, _ in rows:
        old = before.get(str(ident).lower())
        if old is not None and old != scores:
            moved.append((ident, sum(v or 0 for v in old), sum(v or 0 for v in scores)))
    if moved:
        print(f"  CHANGED SINCE THE LAST BUILD ({len(moved)}):")
        for ident, old, new in moved:
            print(f"      {ident}: {fmt(old)} -> {fmt(new)}")
        print()

    if not args.apply:
        print("  Nothing written. --apply builds scores.xlsx.\n")
    else:
        try:
            build_workbook(out, framework, labels, rows)
        except ImportError:
            sys.exit("error: openpyxl is not installed")
        print(f"  Wrote {out.name}: {len(rows)} student(s). It is rebuilt from the "
              f"feedback files each time, so edit those, not the workbook.\n")
    return 1 if (problems or unknown or same_round) else 0


if __name__ == "__main__":
    sys.exit(main())
