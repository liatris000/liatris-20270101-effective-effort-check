import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import audit  # noqa: E402
import probe  # noqa: E402
from effort_log import read_requests, read_tree  # noqa: E402


def row(mid, effort="medium", sub=False, model="claude-opus-5-6", ts="2026-12-29T00:00:00.000Z", session="s1"):
    data = {"type": "assistant", "uuid": f"u-{mid}", "sessionId": session, "isSidechain": sub, "timestamp": ts,
            "message": {"id": mid, "model": model}}
    if effort:
        data["effort"] = effort
    return json.dumps(data)


def write(path, *lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_one_response_split_into_rows_counts_once(tmp_path):
    write(tmp_path / "a.jsonl", row("m1"), row("m1"), row("m2"))
    assert len(list(read_requests(tmp_path / "a.jsonl"))) == 2


def test_skips_other_rows_and_broken_lines(tmp_path):
    write(tmp_path / "a.jsonl", '{"type":"user"}', row("m0", model="<synthetic>"), row("m1"), '{"type":"assis')
    assert [r.model for r in read_requests(tmp_path / "a.jsonl")] == ["claude-opus-5-6"]


def test_missing_effort_is_visible(tmp_path):
    write(tmp_path / "a.jsonl", row("m1", effort=None))
    assert next(read_requests(tmp_path / "a.jsonl")).effort == "(なし)"


def test_describe_separates_subagent_and_shows_changes(tmp_path):
    write(tmp_path / "s1.jsonl", row("m1", "high"), row("m2", "low", ts="2026-12-29T00:00:01.000Z"))
    write(tmp_path / "s1/subagents/agent-x.jsonl", row("m3", "low", sub=True))
    assert probe.describe(tmp_path) == "high -> low / sub: low"


def test_describe_without_logs(tmp_path):
    assert probe.describe(tmp_path) == "(ログなし)"


def test_mismatch_ignores_subagents(tmp_path):
    write(tmp_path / "s1.jsonl", row("m1", "medium"), row("m2", "high"))
    write(tmp_path / "s1/subagents/agent-x.jsonl", row("m3", "low", sub=True))
    assert audit.mismatches(read_tree(tmp_path), "high") == [("s1", "claude-opus-5-6", "medium", 1)]


def test_audit_exit_codes(tmp_path):
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    write(tmp_path / "s1.jsonl", row("m1", "medium", ts=now), row("m2", "high", ts="2020-01-01T00:00:00.000Z"))
    root = ["--root", str(tmp_path)]
    assert audit.main(root) == 0
    assert audit.main([*root, "--expect", "medium"]) == 0  # 古い high は期間外
    assert audit.main([*root, "--expect", "high"]) == 1
    assert audit.main(["--root", str(tmp_path / "none")]) == 2


def test_prepare_writes_only_under_root(tmp_path):
    for i, case in enumerate(probe.build_cases()):
        root = tmp_path / str(i)
        root.mkdir()
        config, project = probe.prepare(case, root)
        assert (config / "settings.json").exists() == bool(case.user)
        assert (project / ".claude/settings.json").exists() == bool(case.project)


def test_case_names_are_unique_per_model():
    keys = [(c.name, c.model) for c in probe.build_cases()]
    assert len(keys) == len(set(keys))
