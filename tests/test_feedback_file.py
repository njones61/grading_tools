"""The plain-text feedback file: rendering, parsing hand edits, checks, unmask."""

import json
import sys
from argparse import Namespace

import pytest

import anonymize
import write_feedback
from feedback_file import check, parse, rubric_from

FRAMEWORK = {
    "course": "CE 544", "assignment_name": "Head",
    "rubric": [{"key": "p1", "label": "Part 1 - Head", "max": 15},
               {"key": "p2", "label": "Part 2 - Gradient", "max": 15}],
}


def setup(tmp_path, results):
    adir = tmp_path / "01_head"
    (adir / "work").mkdir(parents=True)
    (adir / "work" / "framework.json").write_text(json.dumps(FRAMEWORK))
    (adir / "work" / "grading_results1.json").write_text(json.dumps(results))
    return adir


def run_write(monkeypatch, adir, *argv):
    monkeypatch.setattr(sys, "argv", ["write_feedback.py", str(adir), *argv])
    return write_feedback.main()


RESULTS = [
    {"filename": "S-7F3A2B_hw1.xlsx", "scores": {"p1": 12, "p2": 15},
     "feedback": {"p1": ["You measured from the screen. Use the datum in B4."]},
     "suggestions": {"p2": ["Use =AVERAGE(C8:C10); a range picks up inserted rows."]},
     "notes": ["I graded your second attempt on Part 1."]},
    {"filename": "Brooks_Ben_bbb22_hw1.xlsx", "scores": {"p1": 15, "p2": 14.5},
     "feedback": {"p2": ["Gradient sign is reversed."]}},
]


def test_written_file_reads_back_and_passes_its_checks(tmp_path, monkeypatch):
    adir = setup(tmp_path, RESULTS)
    assert run_write(monkeypatch, adir, "--round", "1") == 0
    blocks = parse(adir / "feedback1.txt")
    rubric = rubric_from(FRAMEWORK)
    assert [b["who"] for b in blocks] == ["Brooks, Ben (bbb22)", "S-7F3A2B"]
    assert all(check(b, rubric) == [] for b in blocks)

    ben, masked = blocks
    assert (ben["netid"], ben["earned"], ben["possible"]) == ("bbb22", 29.5, 30)
    assert masked["code"] == "S-7F3A2B" and masked["earned"] == 27
    # The comment: no header, no preamble; suggestions and notes under Other
    # feedback, and the suggestion's "Part 2:" is not read as a score.
    text = masked["comment"]
    assert text.splitlines()[0] == "Total: 27 / 30"
    assert "Part 1 - Head: 12 / 15\n  You measured from the screen." in text
    assert "Other feedback\n  Part 2 - Gradient: Use =AVERAGE" in text
    assert "  I graded your second attempt on Part 1." in text
    assert "#" not in text and len(masked["items"]) == 2


def test_an_existing_file_is_never_overwritten_by_default(tmp_path, monkeypatch):
    adir = setup(tmp_path, RESULTS)
    run_write(monkeypatch, adir, "--round", "1")
    (adir / "feedback1.txt").write_text("reviewed")
    with pytest.raises(SystemExit, match="may hold review edits"):
        run_write(monkeypatch, adir, "--round", "1")
    assert (adir / "feedback1.txt").read_text() == "reviewed"
    assert run_write(monkeypatch, adir, "--round", "1", "--force") == 0


def test_scores_that_miss_the_rubric_write_nothing(tmp_path, monkeypatch):
    adir = setup(tmp_path, [{"filename": "S-7F3A2B_hw1.xlsx", "scores": {"p1": 12}}])
    with pytest.raises(SystemExit, match="missing \\['p2'\\]"):
        run_write(monkeypatch, adir, "--round", "1")
    assert not (adir / "feedback1.txt").exists()


def test_hand_edits_are_read_the_way_a_reviewer_means_them(tmp_path):
    f = tmp_path / "feedback1.txt"
    f.write_text("\n".join([
        "# preamble",
        "=== Avery, Ann (aaa11) ===",
        "Total: 25 / 30",
        "# reviewer: accepted her datum",
        "Part 1: Head at 3:00 pm: 10 / 15",
        "  Wrong datum.",
        "Part 2 - Gradient: 15 / 15",
        "",
        "Other feedback",
        "Bonus: 5 / 5",
        "",
        "Good work.",
    ]))
    [b] = parse(f)
    assert [it["label"] for it in b["items"]] == ["Part 1: Head at 3:00 pm", "Part 2 - Gradient"]
    assert b["earned"] == 25 and b["total"] == (25, 30)
    assert "reviewer" not in b["comment"] and "Bonus: 5 / 5" in b["comment"]
    assert check(b) == []


@pytest.mark.parametrize("edit, problem", [
    ("Part 2 - Gradient: 16 / 15", "gives 16 of 15"),
    ("Part 2 - Gradient: 14 / 15", "loses points with no explanation"),
    ("Part 2 - Slope: 15 / 15", "not the rubric's"),
    ("Part 2 - Gradient: 15 / 20", "Total is out of 30, the items out of 35"),
])
def test_checks_catch_what_a_hand_edit_breaks(tmp_path, edit, problem):
    f = tmp_path / "feedback1.txt"
    f.write_text("\n".join(["=== Avery, Ann (aaa11) ===", "Total: 27 / 30",
                            "Part 1 - Head: 12 / 15", "  Wrong datum.", edit]))
    [b] = parse(f)
    assert any(problem in p for p in check(b, rubric_from(FRAMEWORK)))


def test_unmask_restores_names_in_the_file(tmp_path):
    adir = tmp_path / "01_head"
    sub = adir / "submissions1"
    sub.mkdir(parents=True)
    (sub / "Avery_Ann_aaa11_hw1.py").write_text("x = 1")
    args = Namespace(submissions_dir=sub, out=None, roster=None, ledger=None, fresh=False,
                     domain=None, band=6.0, no_redact=False, real_names=False)
    assert anonymize.mask(args) == 0
    code = json.loads((adir / "roster.json").read_text())["students"][0]["code"]

    f = adir / "feedback1.txt"
    f.write_text(f"=== {code} ===\nTotal: 30 / 30\n\nPart 1 - Head: 15 / 15\n\n"
                 f"Nice work, {code}.\n\n=== S-000000 ===\nTotal: 0 / 30\n")
    assert anonymize.unmask(Namespace(feedback_file=f, roster=adir / "roster.json")) == 1
    text = f.read_text()
    assert "=== Avery, Ann (aaa11) ===" in text and "Nice work, Ann Avery." in text
    assert code not in text and "=== S-000000 ===" in text      # unknown: left, reported
    assert "Avery, Ann (aaa11)" in (adir / "round1_summary.txt").read_text()
