"""The plugin ships to Codex and Claude Code from one tree; keep the two in step."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "grading"
SKILL = PLUGIN / "skills" / "homework-grader" / "SKILL.md"


def load(path):
    return json.loads(path.read_text())


def test_both_manifests_carry_the_same_version():
    # An unchanged version means nobody gets the release, and a bump made in
    # one manifest only reaches one agent's users.
    claude = load(PLUGIN / ".claude-plugin" / "plugin.json")
    codex = load(PLUGIN / ".codex-plugin" / "plugin.json")
    assert claude["name"] == codex["name"] == "grading"
    assert claude["version"] == codex["version"]


def test_both_marketplaces_list_the_plugin_under_one_name():
    # README tells both sets of users to install grading@grading_tools.
    claude = load(ROOT / ".claude-plugin" / "marketplace.json")
    codex = load(ROOT / ".agents" / "plugins" / "marketplace.json")
    assert claude["name"] == codex["name"] == "grading_tools"
    [c] = [p for p in claude["plugins"] if p["name"] == "grading"]
    [x] = [p for p in codex["plugins"] if p["name"] == "grading"]
    assert (ROOT / c["source"]).resolve() == PLUGIN
    assert (ROOT / x["source"]["path"]).resolve() == PLUGIN


def test_skill_is_agent_neutral():
    text = SKILL.read_text()
    # ${CLAUDE_PLUGIN_ROOT} means nothing to Codex; commands use $GT instead.
    assert "CLAUDE_PLUGIN_ROOT" not in text
    front = text.split("---")[1]
    assert re.search(r"^name: homework-grader$", front, re.M)
    desc = front.split("description: |", 1)[1].strip()
    assert len(desc) <= 1024, "the Agent Skills format caps a description at 1024"


def test_every_script_the_skill_names_exists():
    text = SKILL.read_text()
    scripts = PLUGIN / "skills" / "homework-grader" / "scripts"
    named = set(re.findall(r"\$GT/([a-z_]+\.py)", text))
    assert named, "SKILL.md names no scripts"
    assert sorted(n for n in named if not (scripts / n).is_file()) == []
