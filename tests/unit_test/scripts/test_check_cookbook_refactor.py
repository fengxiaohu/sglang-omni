# SPDX-License-Identifier: Apache-2.0
"""Tests for the Cookbook refactor checker shipped with the cookbook skill."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[3]
    / ".claude"
    / "skills"
    / "sglang-omni-cookbook"
    / "scripts"
    / "check_cookbook_refactor.py"
)
spec = importlib.util.spec_from_file_location("check_cookbook_refactor", SCRIPT)
checker = importlib.util.module_from_spec(spec)
assert spec.loader is not None
# The script's dataclasses resolve their module through sys.modules while the class body runs.
sys.modules[spec.name] = checker
spec.loader.exec_module(checker)

BASE_PAGE = """# Demo ASR

Intro. See [Tuning](#tuning) and [ASR usage](../basic_usage/asr.md#use-python).

## Server Configuration

```bash
sgl-omni serve \\
  --model-path demo/asr \\
  --port 8000
```

## Request Parameters

| Parameter | Default | Description |
|---|---|---|
| `file` | required | Audio file |
| `language` | `auto` | Locale or `auto` |
| `temperature` | `0` | Greedy only |

## Tuning

```bash
curl http://localhost:8000/health
```

## Known Limitations

- Transcription only.
"""

HEAD_PAGE = """# Demo ASR

Intro. See [Tuning](#tuning) and [ASR usage](../basic_usage/asr.md#use-python).

## Server Configuration

```bash
sgl-omni serve \\
  --model-path demo/asr \\
  --port 8000
```

## Request Parameters

| Parameter | Default | Description |
|---|---|---|
| `language` | `auto` | Locale or `auto` |
| `temperature` | `0` | Greedy only |

## Tuning

```bash
curl http://localhost:8000/health
```

The response shape:

```json
{"text": "..."}
```

## Known Limitations

- Transcription only.
"""

SHARED_GUIDE = """# ASR Model Usage

## Use Python

Client text.
"""


def test_slugify_matches_myst_anchors() -> None:
    assert checker.slugify("Server Configuration") == "server-configuration"
    assert (
        checker.slugify("Streaming encoder CUDA graphs")
        == "streaming-encoder-cuda-graphs"
    )
    assert checker.slugify("Use `--enable-realtime`") == "use---enable-realtime"
    assert checker.slugify("Nemotron 3.5 ASR") == "nemotron-35-asr"
    assert checker.slugify("[Link](x.md) and *emphasis*") == "link-and-emphasis"


def test_parse_page_collects_fences_rows_anchors_and_links() -> None:
    page = checker.parse_page("docs/cookbook/demo.md", BASE_PAGE)
    assert [info for info, _ in page.fences] == ["bash", "bash"]
    assert page.fences[0][1].startswith("sgl-omni serve")
    assert set(page.rows) == {"`file`", "`language`", "`temperature`"}
    assert page.rows["`file`"][0].header == ("Parameter", "Default", "Description")
    assert page.rows["`file`"][0].cells == ("`file`", "required", "Audio file")
    assert page.anchors == [
        "demo-asr",
        "server-configuration",
        "request-parameters",
        "tuning",
        "known-limitations",
    ]
    assert [link for _, link in page.links] == [
        "#tuning",
        "../basic_usage/asr.md#use-python",
    ]


def test_duplicate_headings_get_numbered_anchors() -> None:
    page = checker.parse_page(
        "x.md", '# A\n\n## Notes\n\n## Notes\n\n<span id="kept"></span>\n'
    )
    assert page.anchors == ["a", "notes", "notes-1", "kept"]


def test_headings_and_tables_inside_fences_are_ignored() -> None:
    page = checker.parse_page(
        "x.md", "# A\n\n```text\n## not a heading\n| a | b |\n```\n"
    )
    assert page.anchors == ["a"]
    assert page.rows == {}
    assert page.fences == [("text", "## not a heading\n| a | b |")]


def test_header_rows_are_not_compared_as_rows() -> None:
    base = checker.parse_page("p.md", "| Parameter | Type | Default |\n|---|---|---|\n")
    head = checker.parse_page("p.md", "| Parameter | Default |\n|---|---|\n")
    report = checker.Report()
    checker.compare_rows(base, [head], report)
    assert base.rows == {} and head.rows == {}
    assert report.failures == [] and report.warnings == [] and report.notes == []


def test_a_row_without_separator_is_kept_as_a_headerless_row() -> None:
    page = checker.parse_page("p.md", "Text\n\n| `a` | 1 |\n\nMore\n")
    assert page.rows == {"`a`": [checker.Row((), ("`a`", "1"))]}


def test_compare_fences_reports_changed_split_removed_and_added() -> None:
    base = checker.parse_page(
        "p.md", "```bash\na\nb\n```\n\n```bash\nc --x\n```\n\n```bash\ngone\n```\n"
    )
    head = checker.parse_page(
        "p.md",
        "```bash\na\n```\n\n```bash\nb\n```\n\n```bash\nc --y\n```\n\n```json\n{}\n```\n",
    )
    report = checker.Report()
    checker.compare_fences([base], [head], report)
    assert any("changed" in f and "c --x" in f for f in report.failures)
    assert len(report.failures) == 1
    assert any(
        "split into 2 blocks, every line kept in order" in w for w in report.warnings
    )
    assert any("removed" in w and "gone" in w for w in report.warnings)
    assert report.notes == ["fenced block added: {}"]


LAUNCH = "```bash\nsgl-omni serve \\\n  --model-path demo/asr \\\n  --port 8000\n```\n"


def test_compare_fences_fails_on_a_line_inserted_into_one_block() -> None:
    base = checker.parse_page("p.md", LAUNCH)
    head = checker.parse_page(
        "p.md", LAUNCH.replace("  --port", "  --tp-size 2 \\\n  --port")
    )
    report = checker.Report()
    checker.compare_fences([base], [head], report)
    assert len(report.failures) == 1
    assert "fenced block changed (bash)" in report.failures[0]
    assert "+  --tp-size 2 \\" in report.failures[0]
    assert report.warnings == [] and report.notes == []


def test_compare_fences_accepts_a_merge_that_keeps_every_line_in_order() -> None:
    base = checker.parse_page("p.md", "```bash\nhf download x\n```\n\n" + LAUNCH)
    head = checker.parse_page(
        "p.md", LAUNCH.replace("sgl-omni serve", "hf download x\n\nsgl-omni serve")
    )
    report = checker.Report()
    checker.compare_fences([base], [head], report)
    assert report.failures == [] and report.notes == []
    assert report.warnings == [
        "2 fenced blocks merged into one, every line kept in order (bash): hf download x"
    ]


def test_compare_fences_rejects_a_split_that_reorders_or_drops_lines() -> None:
    base = checker.parse_page("p.md", "```bash\na\nb\nb\n```\n")
    # Reordered pieces, and pieces that keep each distinct line but drop a copy.
    for head_source in (
        "```bash\nb\nb\n```\n\n```bash\na\n```\n",
        "```bash\na\n```\n\n```bash\nb\n```\n",
    ):
        report = checker.Report()
        checker.compare_fences([base], [checker.parse_page("p.md", head_source)], report)
        assert not any("split" in w for w in report.warnings), head_source


def test_compare_fences_notes_a_change_in_blank_lines_only() -> None:
    base = checker.parse_page("p.md", "```bash\nhf download x\n\nsgl-omni serve\n```\n")
    head = checker.parse_page("p.md", "```bash\nhf download x\nsgl-omni serve\n```\n")
    report = checker.Report()
    checker.compare_fences([base], [head], report)
    assert report.failures == [] and report.warnings == []
    assert report.notes == [
        "fenced block changed only in blank lines (bash): hf download x"
    ]


def test_compare_fences_ignores_trailing_blank_lines_and_counts_subpages() -> None:
    base = checker.parse_page("p.md", "```bash\nrun\n\n```\n\n```bash\nmoved\n```\n")
    head = checker.parse_page("p.md", "```bash\nrun\n```\n")
    subpage = checker.parse_page("p/sub.md", "```bash\nmoved\n```\n")
    report = checker.Report()
    checker.compare_fences([base], [head, subpage], report)
    assert report.failures == [] and report.warnings == [] and report.notes == []


def test_compare_rows_reports_changed_removed_and_added() -> None:
    base = checker.parse_page(
        "p.md", "| k | v |\n|---|---|\n| `a` | 1 |\n| `b` | 2 |\n"
    )
    head = checker.parse_page(
        "p.md", "| k | v |\n|---|---|\n| `a` | 9 |\n| `c` | 3 |\n"
    )
    report = checker.Report()
    checker.compare_rows(base, [head], report)
    assert len(report.failures) == 1 and "`a`" in report.failures[0]
    assert report.warnings == ["table row removed: `b` | 2"]
    assert report.notes == ["table row added: `c` | 3"]


TYPED_TABLE = """| Parameter | Type | Default | Description |
|---|---|---|---|
| `top_k` | int | `30` | Top-k sampling |
| `top_p` | float | `0.8` | Top-p sampling |
"""


def test_compare_rows_fails_on_a_changed_value_column() -> None:
    base = checker.parse_page("p.md", TYPED_TABLE)
    head = checker.parse_page("p.md", TYPED_TABLE.replace("`30`", "`20`"))
    report = checker.Report()
    checker.compare_rows(base, [head], report)
    assert len(report.failures) == 1
    assert "`top_k` (default: `30` -> `20`)" in report.failures[0]
    assert report.warnings == [] and report.notes == []


def test_compare_rows_warns_on_a_changed_description() -> None:
    base = checker.parse_page("p.md", TYPED_TABLE)
    head = checker.parse_page(
        "p.md", TYPED_TABLE.replace("Top-p sampling", "Nucleus sampling threshold")
    )
    report = checker.Report()
    checker.compare_rows(base, [head], report)
    assert report.failures == [] and report.notes == []
    assert len(report.warnings) == 1
    assert report.warnings[0].startswith("table row description changed for `top_p`")


def test_compare_rows_matches_columns_by_title_and_prose_synonyms() -> None:
    base = checker.parse_page("p.md", TYPED_TABLE)
    head = checker.parse_page(
        "p.md",
        "| Parameter | Usage | Default value |\n|---|---|---|\n"
        "| `top_k` | Top-k sampling | `30` |\n| `top_p` | Top-p sampling | `0.9` |\n",
    )
    report = checker.Report()
    checker.compare_rows(base, [head], report)
    assert len(report.failures) == 1
    assert "`top_p` (default: `0.8` -> `0.9`)" in report.failures[0]
    assert len(report.warnings) == 1
    assert report.warnings[0].startswith("table column Type dropped")


def test_compare_rows_notes_a_punctuation_only_description_change() -> None:
    base = checker.parse_page("p.md", TYPED_TABLE)
    head = checker.parse_page(
        "p.md", TYPED_TABLE.replace("Top-k sampling |", "Top-k  sampling. |")
    )
    report = checker.Report()
    checker.compare_rows(base, [head], report)
    assert report.failures == [] and report.warnings == []
    assert report.notes == [
        "table row `top_k`: only punctuation, spacing or markup changed in description"
    ]


def test_compare_rows_reports_a_dropped_column_once_per_table() -> None:
    base = checker.parse_page("p.md", TYPED_TABLE)
    head = checker.parse_page(
        "p.md",
        "| Parameter | Default | Description | Range |\n|---|---|---|---|\n"
        "| `top_k` | `30` | Top-k sampling | 1-30 |\n| `top_p` | `0.8` | Top-p sampling | 0-1 |\n",
    )
    report = checker.Report()
    checker.compare_rows(base, [head], report)
    assert report.failures == []
    assert report.warnings == [
        "table column Type dropped from the table headed Parameter | Type | Default"
        " | Description (2 matched row(s); values: int, float); confirm each value"
        " is still stated or no longer applies"
    ]
    assert report.notes == [
        "table column Range added to the table headed Parameter | Default |"
        " Description | Range (2 matched row(s))"
    ]


def test_compare_rows_fails_when_column_titles_are_swapped_above_the_same_row() -> None:
    base = checker.parse_page(
        "p.md",
        "| Parameter | Type | Default |\n|---|---|---|\n| `top_k` | int | 30 |\n",
    )
    head = checker.parse_page(
        "p.md",
        "| Parameter | Default | Type |\n|---|---|---|\n| `top_k` | int | 30 |\n",
    )
    report = checker.Report()
    checker.compare_rows(base, [head], report)
    assert len(report.failures) == 1
    assert "`top_k` (type: int -> 30; default: 30 -> int)" in report.failures[0]


def test_compare_rows_keys_rows_by_the_parameter_column_wherever_it_sits() -> None:
    base = checker.parse_page("p.md", TYPED_TABLE)
    moved = (
        "| Description | Default | Parameter | Type |\n|---|---|---|---|\n"
        "| Top-k sampling | `30` | `top_k` | int |\n"
        "| Top-p sampling | `0.8` | `top_p` | float |\n"
    )
    report = checker.Report()
    checker.compare_rows(base, [checker.parse_page("p.md", moved)], report)
    assert report.failures == [] and report.warnings == [] and report.notes == []
    report = checker.Report()
    changed = checker.parse_page("p.md", moved.replace("`30`", "`20`"))
    checker.compare_rows(base, [changed], report)
    assert len(report.failures) == 1
    assert "`top_k` (default: `30` -> `20`)" in report.failures[0]
    assert report.warnings == [] and report.notes == []


def test_compare_rows_compares_a_renamed_value_column_under_its_new_title() -> None:
    base = checker.parse_page("p.md", TYPED_TABLE)
    renamed = TYPED_TABLE.replace("| Default |", "| Value |")
    report = checker.Report()
    checker.compare_rows(base, [checker.parse_page("p.md", renamed)], report)
    assert report.failures == [] and report.notes == []
    assert report.warnings == [
        "table column Default renamed to Value in the table headed Parameter | Type"
        " | Default | Description (2 matched row(s)); its values were compared under"
        " the new title; confirm the new title means the same"
    ]
    report = checker.Report()
    changed = checker.parse_page("p.md", renamed.replace("`30`", "`20`"))
    checker.compare_rows(base, [changed], report)
    assert len(report.failures) == 1
    assert "`top_k` (default (now value): `30` -> `20`)" in report.failures[0]
    # Markup and a trailing colon in a title are formatting, not a rename.
    report = checker.Report()
    retitled = TYPED_TABLE.replace("| Default |", "| **Default value:** |")
    checker.compare_rows(base, [checker.parse_page("p.md", retitled)], report)
    assert report.failures == [] and report.warnings == [] and report.notes == []


def test_compare_rows_ignores_markup_in_keys_and_values() -> None:
    base = checker.parse_page("p.md", TYPED_TABLE)
    for head_source, failed in (
        (TYPED_TABLE.replace("`top_k`", "top_k").replace("`30`", "`20`"), True),
        (TYPED_TABLE.replace("`top_k`", "**`top_k`**").replace("`30`", "`20`"), True),
        (TYPED_TABLE.replace("`top_k`", "[`top_k`](#top-k)"), False),
        (TYPED_TABLE.replace("`30`", "30"), False),
    ):
        report = checker.Report()
        checker.compare_rows(base, [checker.parse_page("p.md", head_source)], report)
        assert report.warnings == [], head_source
        if failed:
            assert len(report.failures) == 1, head_source
            assert "`top_k` (default: `30` -> `20`)" in report.failures[0]
        else:
            assert report.failures == [], head_source
            assert len(report.notes) == 1
            assert "only punctuation, spacing or markup changed" in report.notes[0]


def test_a_grouped_row_with_an_empty_key_cell_is_compared() -> None:
    table = (
        "| Audio | Concurrency | req/s |\n|---|---:|---:|\n"
        "| Fresh | 1 | 8.76 |\n| | 8 | 35.66 |\n"
        "| Repeated | 1 | 9.10 |\n| | 8 | 40.00 |\n"
    )
    base = checker.parse_page("p.md", table)
    assert [len(rows) for rows in base.rows.values()] == [2, 2]
    report = checker.Report()
    checker.compare_rows(base, [checker.parse_page("p.md", table)], report)
    assert report.failures == [] and report.warnings == [] and report.notes == []
    head = checker.parse_page("p.md", table.replace("35.66", "36.00"))
    checker.compare_rows(base, [head], report)
    assert len(report.failures) == 1
    assert "Fresh (req/s: 35.66 -> 36.00)" in report.failures[0]


SPLIT_BASE = "```bash\nhf download x\nsgl-omni serve x\n```\n"


def test_compare_fences_accepts_a_split_whose_first_half_moved_to_a_subpage() -> None:
    base = checker.parse_page("p.md", SPLIT_BASE)
    page = checker.parse_page("p.md", "```bash\nsgl-omni serve x\n```\n")
    subpage = checker.parse_page("p/setup.md", "```bash\nhf download x\n```\n")
    report = checker.Report()
    checker.compare_fences([base], [page, subpage], report)
    assert report.failures == [] and report.notes == []
    assert report.warnings == [
        "fenced block split into 2 blocks, across p/setup.md, p.md, every line kept"
        " in order on each page (bash): hf download x"
    ]
    # Pieces on one page still have to keep their order there.
    base = checker.parse_page("p.md", "```bash\na\nb\nc\n```\n")
    page = checker.parse_page("p.md", "```bash\nb\n```\n")
    subpage = checker.parse_page("p/s.md", "```bash\nc\n```\n\n```bash\na\n```\n")
    report = checker.Report()
    checker.compare_fences([base], [page, subpage], report)
    assert not any("split" in warning for warning in report.warnings)
    assert len(report.failures) == 1


SHORT_COMMANDS = (
    "```bash\nsgl-omni serve x\n```\n\nCheck it:\n\n```bash\n{}\n```\n\n"
    "Then:\n\n```bash\ncurl -s localhost:8000/v1/models\n```\n"
)


def test_compare_fences_fails_on_a_short_command_rewritten_in_place() -> None:
    base = checker.parse_page(
        "p.md", SHORT_COMMANDS.format("curl http://localhost:8000/health")
    )
    rewritten = SHORT_COMMANDS.format("wget -qO- 127.0.0.1:9000/ready")
    report = checker.Report()
    checker.compare_fences([base], [checker.parse_page("p.md", rewritten)], report)
    assert report.warnings == [] and report.notes == []
    assert len(report.failures) == 1
    assert report.failures[0].startswith(
        "fenced block replaced in place (bash): curl http://localhost:8000/health"
    )
    assert "+wget -qO- 127.0.0.1:9000/ready" in report.failures[0]
    # A block deleted with nothing in its place is still a removal to confirm.
    deleted = SHORT_COMMANDS.replace("Check it:\n\n```bash\n{}\n```\n\n", "")
    report = checker.Report()
    checker.compare_fences([base], [checker.parse_page("p.md", deleted)], report)
    assert report.failures == []
    assert report.warnings == [
        "fenced block removed (bash): curl http://localhost:8000/health"
    ]


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "test@example.com")
    git(tmp_path, "config", "user.name", "Test")
    (tmp_path / "docs" / "cookbook").mkdir(parents=True)
    (tmp_path / "docs" / "basic_usage").mkdir()
    (tmp_path / "docs" / "cookbook" / "demo.md").write_text(BASE_PAGE, encoding="utf-8")
    (tmp_path / "docs" / "basic_usage" / "asr.md").write_text(
        SHARED_GUIDE, encoding="utf-8"
    )
    (tmp_path / "docs" / "index.md").write_text(
        "See [tuning](cookbook/demo.md#tuning) and [params](cookbook/demo.md#request-parameters).\n",
        encoding="utf-8",
    )
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "tag", "base")
    return tmp_path


def test_end_to_end_accepts_a_clean_refactor(repo: Path) -> None:
    (repo / "docs" / "cookbook" / "demo.md").write_text(HEAD_PAGE, encoding="utf-8")
    report = checker.run(
        repo, "base", checker.WORKTREE, "docs/cookbook/demo.md", [], "docs"
    )
    assert report.failures == []
    assert report.warnings == ["table row removed: `file` | required | Audio file"]
    assert report.notes == ['fenced block added: {"text": "..."}']


def test_end_to_end_fails_on_lost_linked_anchor_and_broken_link(repo: Path) -> None:
    broken = HEAD_PAGE.replace("## Tuning", "## Performance").replace(
        "../basic_usage/asr.md#use-python", "../basic_usage/asr.md#python"
    )
    (repo / "docs" / "cookbook" / "demo.md").write_text(broken, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "head")
    report = checker.run(repo, "base", "HEAD", "docs/cookbook/demo.md", [], "docs")
    messages = "\n".join(report.failures)
    assert "anchor #tuning removed but linked from docs/index.md" in messages
    assert "docs/basic_usage/asr.md has no anchor #python" in messages
    assert "link #tuning has no target on the page" in messages


def test_end_to_end_reports_changed_command(repo: Path) -> None:
    changed = BASE_PAGE.replace("--port 8000", "--port 8001")
    (repo / "docs" / "cookbook" / "demo.md").write_text(changed, encoding="utf-8")
    report = checker.run(
        repo, "base", checker.WORKTREE, "docs/cookbook/demo.md", [], "docs"
    )
    assert len(report.failures) == 1
    assert "fenced block changed (bash)" in report.failures[0]
    assert (
        "-  --port 8000" in report.failures[0]
        and "+  --port 8001" in report.failures[0]
    )


def test_main_exit_status(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (repo / "docs" / "cookbook" / "demo.md").write_text(HEAD_PAGE, encoding="utf-8")
    assert (
        checker.main(
            ["base", checker.WORKTREE, "docs/cookbook/demo.md", "--repo", str(repo)]
        )
        == 0
    )
    (repo / "docs" / "cookbook" / "demo.md").write_text(
        BASE_PAGE.replace("8000", "9000"), encoding="utf-8"
    )
    assert (
        checker.main(
            ["base", checker.WORKTREE, "docs/cookbook/demo.md", "--repo", str(repo)]
        )
        == 1
    )
    out = capsys.readouterr().out
    assert "FAIL: fenced block changed" in out


def test_an_unknown_base_stops_the_check(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(checker.GitError, match="nonexistent-base is not a commit"):
        checker.run(
            repo,
            "nonexistent-base",
            checker.WORKTREE,
            "docs/cookbook/demo.md",
            [],
            "docs",
        )
    argv = ["nonexistent-base", checker.WORKTREE, "docs/cookbook/demo.md"]
    assert checker.main([*argv, "--repo", str(repo)]) == 2
    captured = capsys.readouterr()
    assert "ERROR: nonexistent-base is not a commit" in captured.err
    assert "nothing was compared" in captured.err
    assert captured.out == ""


def test_a_page_absent_at_a_valid_base_is_checked_as_new(repo: Path) -> None:
    (repo / "docs" / "cookbook" / "fresh.md").write_text(
        "# Fresh\n\n```bash\nrun\n```\n", encoding="utf-8"
    )
    report = checker.run(
        repo, "base", checker.WORKTREE, "docs/cookbook/fresh.md", [], "docs"
    )
    assert report.failures == [] and report.warnings == []
    assert report.notes == [
        "docs/cookbook/fresh.md does not exist at base; it is checked as a new page,"
        " so only the link and duplicate anchor checks apply"
    ]


def test_every_head_page_gets_link_and_duplicate_anchor_checks(repo: Path) -> None:
    subpage = repo / "docs" / "cookbook" / "demo" / "tuning.md"
    subpage.parent.mkdir()
    subpage.write_text(
        '# Tuning\n\nSee [missing](missing.md).\n\n## Setup\n\n<span id="setup"></span>\n',
        encoding="utf-8",
    )
    (repo / "docs" / "cookbook" / "fresh.md").write_text(
        '# Fresh\n\n## Notes\n\n<span id="notes"></span>\n[x](#nowhere)\n',
        encoding="utf-8",
    )
    sub = "docs/cookbook/demo/tuning.md"
    report = checker.run(
        repo, "base", checker.WORKTREE, "docs/cookbook/demo.md", [sub], "docs"
    )
    assert report.failures == [
        "anchor #setup is defined more than once in docs/cookbook/demo/tuning.md",
        "docs/cookbook/demo/tuning.md line 3: link target"
        " docs/cookbook/demo/missing.md does not exist",
    ]
    report = checker.run(
        repo, "base", checker.WORKTREE, "docs/cookbook/fresh.md", [], "docs"
    )
    assert report.failures == [
        "anchor #notes is defined more than once in docs/cookbook/fresh.md",
        "docs/cookbook/fresh.md line 6: link #nowhere has no target on the page",
    ]


def test_another_spelling_of_the_page_path_is_still_compared(repo: Path) -> None:
    changed = BASE_PAGE.replace("--port 8000", "--port 8001")
    (repo / "docs" / "cookbook" / "demo.md").write_text(changed, encoding="utf-8")
    for spelling in ("./docs/cookbook/demo.md", "docs\\cookbook\\demo.md"):
        report = checker.run(repo, "base", checker.WORKTREE, spelling, [], "docs")
        assert len(report.failures) == 1, spelling
        assert "fenced block changed (bash)" in report.failures[0]
    report = checker.run(
        repo, "base", checker.WORKTREE, "docs/cookbook/Demo.md", [], "docs"
    )
    assert report.failures == ["docs/cookbook/Demo.md does not exist at WORKTREE"]


def test_an_existing_subpage_does_not_hide_a_changed_command_or_row(
    repo: Path,
) -> None:
    subpage = repo / "docs" / "cookbook" / "demo" / "ref.md"
    subpage.parent.mkdir()
    subpage.write_text(
        "# Ref\n\n```bash\nserve --port 8000\n```\n\n"
        "| Parameter | Default |\n|---|---|\n| `top_k` | `30` |\n",
        encoding="utf-8",
    )
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "subpage")
    subpage.write_text(
        "# Ref\n\n```bash\nserve --port 9000\n```\n\n"
        "| Parameter | Default |\n|---|---|\n| `top_k` | `20` |\n",
        encoding="utf-8",
    )
    sub = "docs/cookbook/demo/ref.md"
    report = checker.run(
        repo, "HEAD", checker.WORKTREE, "docs/cookbook/demo.md", [sub], "docs"
    )
    assert len(report.failures) == 2
    assert "fenced block changed (bash): serve --port 8000" in report.failures[0]
    assert "`top_k` (default: `30` -> `20`)" in report.failures[1]
    assert report.warnings == [] and report.notes == []


def test_blocks_from_the_page_and_an_existing_subpage_merge_in_any_page_order(
    repo: Path,
) -> None:
    page = repo / "docs" / "cookbook" / "demo.md"
    subpage = repo / "docs" / "cookbook" / "demo" / "setup.md"
    subpage.parent.mkdir()
    headings = "# Demo\n\n## Request Parameters\n\n## Tuning\n\n"
    page.write_text(headings + "```bash\nsgl-omni serve x\n```\n", encoding="utf-8")
    subpage.write_text("# Setup\n\n```bash\nhf download x\n```\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "split")
    page.write_text(
        headings + "```bash\nhf download x\nsgl-omni serve x\n```\n", encoding="utf-8"
    )
    subpage.write_text("# Setup\n", encoding="utf-8")
    sub = "docs/cookbook/demo/setup.md"
    report = checker.run(
        repo, "HEAD", checker.WORKTREE, "docs/cookbook/demo.md", [sub], "docs"
    )
    assert report.failures == [] and report.notes == []
    assert report.warnings == [
        "2 fenced blocks merged into one, across docs/cookbook/demo/setup.md,"
        " docs/cookbook/demo.md, every line kept in order on each page (bash):"
        " hf download x"
    ]


def test_compare_rows_keys_rows_by_a_name_column() -> None:
    base = checker.parse_page(
        "p.md", "| Name | Type | Default |\n|---|---|---|\n| top_k | int | 30 |\n"
    )
    head = checker.parse_page(
        "p.md", "| Type | Default | Name |\n|---|---|---|\n| int | 20 | top_k |\n"
    )
    report = checker.Report()
    checker.compare_rows(base, [head], report)
    assert len(report.failures) == 1 and "default: 30 -> 20" in report.failures[0]


def test_tiling_stays_fast_on_many_identical_blocks() -> None:
    target = ["echo ok"] * 18 + ["done"]
    pieces = [["echo ok"]] * 26
    started = time.perf_counter()
    assert checker.tiling(target, pieces) is None
    # Without memoization this search visits millions of states.
    assert time.perf_counter() - started < 2
    assert checker.tiling(["a", "b"], [["a"], ["b"]]) == [0, 1]
    pages = [f"p{index % 3}.md" for index in range(27)]
    started = time.perf_counter()
    assert checker.tiling(target, [["echo ok"]] * 27, pages) is None
    assert time.perf_counter() - started < 2


def test_a_file_that_is_not_utf8_does_not_crash(repo: Path) -> None:
    subpage = repo / "docs" / "cookbook" / "latin1.md"
    subpage.write_bytes("# Caf\xe9\n".encode("latin-1"))
    report = checker.run(
        repo,
        "base",
        checker.WORKTREE,
        "docs/cookbook/demo.md",
        ["docs/cookbook/latin1.md"],
        "docs",
    )
    assert report.failures == []
