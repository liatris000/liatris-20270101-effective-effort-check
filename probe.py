"""effort を書ける場所ごとに claude -p を 1 回走らせ、ログに残った effort と照合する。

使い捨ての設定ディレクトリとプロジェクトを作るので、手元の ~/.claude は読み書きしない。
API を呼ぶ(1 ケースにつき短い応答 1〜3 回)。

python3 probe.py                       # 全ケース
python3 probe.py --only user --dry-run # 名前に user を含むケースの一覧だけ
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from effort_log import read_tree

OPUS = "claude-opus-5-6"
SONNET = "claude-sonnet-5-6"
OLD = {OPUS: "claude-opus-5-5", SONNET: "claude-sonnet-5-5"}

# 呼び出し元の設定が混ざると照合にならないので、子プロセスから外す
SCRUB = [
    "CLAUDE_CODE_EFFORT_LEVEL",
    "CLAUDE_CODE_SUBAGENT_EFFORT",
    "CLAUDE_EFFORT",
    "ANTHROPIC_MODEL",
    "CLAUDE_CODE_SUBAGENT_MODEL",
]

SAY_OK = "Reply with OK only."
CALL_AGENT = "Use the Agent tool once with subagent_type 'probe-agent' and prompt 'Reply with OK only.' Then reply OK."


@dataclass
class Case:
    name: str
    written: str
    expected: str  # 公式ドキュメントの記述から実行前に決めた値
    model: str = OPUS
    user: dict = field(default_factory=dict)
    project: dict = field(default_factory=dict)
    local: dict = field(default_factory=dict)
    flags: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    skill: str | None = None  # skill の frontmatter
    agent: str | None = None  # subagent の frontmatter

    @property
    def prompt(self) -> str:
        if self.skill is not None:
            return "/probe-skill"
        return CALL_AGENT if self.agent is not None else SAY_OK


def build_cases() -> list[Case]:
    high = {"effortLevel": "high"}
    cases: list[Case] = []
    for m in (OPUS, SONNET):
        cases += [
            Case("none", "なし", "medium", m),
            Case("user-top", "ユーザー設定 effortLevel: high", "medium", m, user=high),
            Case("user-old-model", f"ユーザー設定 modelSettings.{OLD[m]}: high", "medium", m,
                 user={"modelSettings": {OLD[m]: high}}),
            Case("user-model", f"ユーザー設定 modelSettings.{m}: high", "high", m,
                 user={"modelSettings": {m: high}}),
            Case("project-top", "プロジェクト設定 effortLevel: high", "high", m, project=high),
            Case("flag", "--effort high", "high", m, flags=["--effort", "high"]),
        ]
    cases += [
        Case("user-top-old", "ユーザー設定 effortLevel: low", "low", "claude-opus-4-8", user={"effortLevel": "low"}),
        Case("env-auto", "CLAUDE_CODE_EFFORT_LEVEL=auto", "(なし)", env={"CLAUDE_CODE_EFFORT_LEVEL": "auto"}),
        Case("local-top", "settings.local.json effortLevel: high", "high", local=high),
        Case("settings-flag", "--settings effortLevel: high", "high", flags=["--settings", json.dumps(high)]),
        Case("project-max", "プロジェクト設定 effortLevel: max", "medium", project={"effortLevel": "max"}),
        Case("project-vs-user-model", f"プロジェクト設定 effortLevel: high + ユーザー設定 modelSettings.{OPUS}: low",
             "high", project=high, user={"modelSettings": {OPUS: {"effortLevel": "low"}}}),
        Case("flag-vs-project", "--effort low + プロジェクト設定 effortLevel: high", "low",
             project=high, flags=["--effort", "low"]),
        Case("env-vs-flag", "CLAUDE_CODE_EFFORT_LEVEL=high + --effort low", "high",
             env={"CLAUDE_CODE_EFFORT_LEVEL": "high"}, flags=["--effort", "low"]),
        Case("cap-vs-flag", "ユーザー設定 maxEffortLevel: medium + --effort high", "medium",
             user={"maxEffortLevel": "medium"}, flags=["--effort", "high"]),
        Case("skill-vs-flag", "skill の effort: low + --effort high", "low",
             skill="effort: low", flags=["--effort", "high"]),
        Case("env-vs-skill", "CLAUDE_CODE_EFFORT_LEVEL=high + skill の effort: low", "high",
             skill="effort: low", env={"CLAUDE_CODE_EFFORT_LEVEL": "high"}),
        Case("agent-vs-flag", "subagent の effort: low + --effort high", "high / sub: low",
             agent="effort: low", flags=["--effort", "high"]),
        Case("env-vs-agent", "CLAUDE_CODE_EFFORT_LEVEL=high + subagent の effort: low", "high / sub: high",
             agent="effort: low", env={"CLAUDE_CODE_EFFORT_LEVEL": "high"}),
        Case("agent-inherit", "--effort high(subagent は指定なし)", "high / sub: high",
             agent="", flags=["--effort", "high"]),
        Case("agent-other-model", "--effort high(subagent は model: sonnet だけ)", "high / sub: medium",
             agent="model: sonnet", flags=["--effort", "high"]),
    ]
    return cases


def write_json(path: Path, data: dict) -> None:
    if data:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")


def write_markdown(path: Path, frontmatter: str, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{frontmatter.strip()}\n---\n\n{body}\n", encoding="utf-8")


def prepare(case: Case, root: Path) -> tuple[Path, Path]:
    config, project = root / "config", root / "project"
    config.mkdir()
    project.mkdir()
    write_json(config / "settings.json", case.user)
    write_json(project / ".claude" / "settings.json", case.project)
    write_json(project / ".claude" / "settings.local.json", case.local)
    if case.skill is not None:
        write_markdown(project / ".claude/skills/probe-skill/SKILL.md",
                       f"name: probe-skill\ndescription: probe\n{case.skill}", SAY_OK)
    if case.agent is not None:
        write_markdown(project / ".claude/agents/probe-agent.md",
                       f"name: probe-agent\ndescription: probe\n{case.agent}", SAY_OK)
    return config, project


def describe(root: Path) -> str:
    """ログの effort を「本体 / sub: subagent」の形にする。途中で変わったら -> でつなぐ。"""
    requests = read_tree(root)
    parts = []
    for sub in (False, True):
        levels: list[str] = []
        for r in sorted((r for r in requests if r.is_subagent == sub), key=lambda r: r.timestamp):
            if not levels or levels[-1] != r.effort:
                levels.append(r.effort)
        if levels:
            parts.append(("sub: " if sub else "") + " -> ".join(levels))
    return " / ".join(parts) or "(ログなし)"


def run(case: Case, timeout: int) -> str:
    with tempfile.TemporaryDirectory(prefix="effort-probe-") as tmp:
        config, project = prepare(case, Path(tmp))
        env = {k: v for k, v in os.environ.items() if k not in SCRUB}
        env |= {"CLAUDE_CONFIG_DIR": str(config), **case.env}
        cmd = ["claude", "-p", case.prompt, "--model", case.model, "--output-format", "json", *case.flags]
        try:
            done = subprocess.run(cmd, cwd=project, env=env, stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return f"(失敗: {timeout} 秒で打ち切り)"
        if done.returncode != 0:
            return f"(失敗: {(done.stderr or done.stdout).strip()[:200]})"
        return describe(config / "projects")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", default="", help="名前にこの文字列を含むケースだけ")
    parser.add_argument("--dry-run", action="store_true", help="API を呼ばずにケースを表示する")
    parser.add_argument("--jobs", type=int, default=5, help="同時に走らせる数")
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args(argv)

    cases = [c for c in build_cases() if args.only in c.name]
    if not args.dry_run:
        version = subprocess.run(["claude", "--version"], capture_output=True, text=True).stdout.strip()
        print(f"{version}\n", flush=True)
    print("| ケース | モデル | 書いた値 | 予想 | ログの値 | 一致 |\n|---|---|---|---|---|---|")
    failed = 0
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = pool.map(lambda c: "-" if args.dry_run else run(c, args.timeout), cases)
        for case, actual in zip(cases, results, strict=True):
            ok = args.dry_run or actual == case.expected
            failed += not ok
            mark = "-" if args.dry_run else ("○" if ok else "×")
            print(f"| {case.name} | {case.model} | {case.written} | {case.expected} | {actual} | {mark} |", flush=True)
    if failed:
        print(f"\n予想と違ったケース: {failed}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
